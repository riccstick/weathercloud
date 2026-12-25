"""Regression checks for missing Weathercloud sensor readings."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from weathercloud.build_dashboard import (
    build_html, latest_summary, make_daily_overlay, make_monthly_overlay, make_temperature_chart,
)
from weathercloud.plot_rainfall import PRIMARY_STATION_ID, load_daily_rainfall, summarize_monthly_rainfall
from weathercloud.update_rainfall import fetch_current_observation, main


class CollectionTests(unittest.TestCase):
    def collect(self, data_dir: Path, station_id: str, payload: dict) -> tuple[str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        argv = [
            "update-rainfall", "--station-id", f"d{station_id}",
            "--output-dir", str(data_dir / "weathercloud-observations"),
        ]
        with (
            patch("sys.argv", argv),
            patch("weathercloud.update_rainfall.urlopen", return_value=io.BytesIO(json.dumps(payload).encode())),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            main()
        return stdout.getvalue(), stderr.getvalue()

    def test_partial_reading_keeps_temperature_without_inventing_rain(self):
        payload = {"epoch": 1796633472, "temp": -4.5}
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary)
            stdout, stderr = self.collect(data_dir, "7978634673", payload)
            path = data_dir / "weathercloud-observations/7978634673/2026-12.jsonl"
            record = json.loads(path.read_text())
            self.assertEqual(record["temperature_c"], -4.5)
            self.assertIsNone(record["rain_today_mm"])
            self.assertIsNone(record["rain_rate_mm_h"])
            self.assertEqual(datetime.fromisoformat(record["timestamp"]).utcoffset().total_seconds(), 3600)
            self.assertEqual(load_daily_rainfall(data_dir, "7978634673"), {})
            self.assertIn("rain unavailable", stdout)
            self.assertIn("d7978634673", stderr)
            self.assertIn("daily rainfall", stderr)

    def test_real_zero_rain_stays_zero_and_duplicate_updates_are_skipped(self):
        payload = {"epoch": 1796633655, "temp": -2.9, "rain": 0, "rainrate": 0}
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary)
            self.collect(data_dir, "7978634673", payload)
            stdout, stderr = self.collect(data_dir, "7978634673", payload)
            path = data_dir / "weathercloud-observations/7978634673/2026-12.jsonl"
            rows = path.read_text().splitlines()
            self.assertEqual(len(rows), 1)
            self.assertEqual(json.loads(rows[0])["rain_today_mm"], 0.0)
            self.assertEqual(list(load_daily_rainfall(data_dir).values()), [0.0])
            self.assertIn("No new reading", stdout)
            self.assertEqual(stderr, "")

    def test_recovered_values_replace_nulls_without_duplicate_epochs_or_changing_other_rows(self):
        epoch = 1796633472
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary)
            self.collect(data_dir, "7978634673", {"epoch": epoch})
            self.collect(data_dir, "7978634673", {"epoch": epoch + 600, "temp": -3.0, "rain": 4.0})
            path = data_dir / "weathercloud-observations/7978634673/2026-12.jsonl"
            other_row = path.read_text().splitlines(keepends=True)[1]

            stdout, stderr = self.collect(
                data_dir, "7978634673", {"epoch": epoch, "temp": -4.5, "rain": 3.0, "rainrate": 0},
            )

            rows = path.read_text().splitlines(keepends=True)
            self.assertEqual(len(rows), 2)
            recovered = json.loads(rows[0])
            self.assertEqual(recovered["epoch"], epoch)
            self.assertEqual(recovered["temperature_c"], -4.5)
            self.assertEqual(recovered["rain_today_mm"], 3.0)
            self.assertEqual(recovered["rain_rate_mm_h"], 0.0)
            self.assertEqual(rows[1], other_row)
            self.assertNotIn("No new reading", stdout)
            self.assertEqual(stderr, "")

    def test_recovery_keeps_known_zero_values_and_later_missing_readings_do_not_erase_them(self):
        epoch = 1796633472
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary)
            self.collect(data_dir, "7978634673", {"epoch": epoch, "temp": 0, "rain": 0})
            self.collect(data_dir, "7978634673", {"epoch": epoch, "temp": 9, "rain": 5, "rainrate": 0})
            path = data_dir / "weathercloud-observations/7978634673/2026-12.jsonl"
            record = json.loads(path.read_text())
            self.assertEqual(record["temperature_c"], 0.0)
            self.assertEqual(record["rain_today_mm"], 0.0)
            self.assertEqual(record["rain_rate_mm_h"], 0.0)

            saved = path.read_bytes()
            stdout, _stderr = self.collect(data_dir, "7978634673", {"epoch": epoch})
            self.assertEqual(path.read_bytes(), saved)
            self.assertIn("No new reading", stdout)

    def test_failed_recovery_preserves_original_archive_and_removes_temporary_file(self):
        epoch = 1796633472
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary)
            self.collect(data_dir, "7978634673", {"epoch": epoch})
            path = data_dir / "weathercloud-observations/7978634673/2026-12.jsonl"
            original = path.read_bytes()

            with patch("weathercloud.update_rainfall.os.replace", side_effect=OSError("Replacement failed")):
                with self.assertRaises(SystemExit) as failure:
                    self.collect(data_dir, "7978634673", {"epoch": epoch, "temp": -4.5, "rain": 3.0})

            self.assertEqual(failure.exception.code, 1)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_response_without_rain_or_temperature_builds_dashboard(self):
        # Weathercloud's observed response contains only pressure and wind direction.
        payload = {"epoch": 1796633472, "bar": 1031.4, "wdir": 268, "wdiravg": 268}
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary) / "data"
            stdout, stderr = self.collect(data_dir, "7978634673", payload)
            page = build_html(data_dir, Path(temporary) / "site").read_text()
            self.assertIn("Langau 124", page)
            self.assertIn("temperature unavailable", page)
            self.assertIn("rain unavailable", page)
            self.assertIn("rain unavailable", stdout)
            self.assertIn("temperature, daily rainfall, rain rate", stderr)

    def test_dashboard_uses_only_langau_when_archived_station_files_exist(self):
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary) / "data"
            self.collect(data_dir, "7978634673", {"epoch": 1796633655, "temp": -2.9, "rain": 1.5})
            archive = data_dir / "weathercloud-observations/1234567890/2026-12.jsonl"
            archive.parent.mkdir(parents=True)
            archive.write_text("Archived station input must not be loaded.\n")

            page = build_html(data_dir, Path(temporary) / "site").read_text()

            self.assertIn("Langau 124", page)
            self.assertIn("-2.9 °C", page)
            self.assertIn("1.5 mm rain that day", page)
            self.assertEqual(page.count('<p class="latest">'), 1)
            self.assertNotIn("1234567890", page)

    def test_monthly_and_daily_legends_allow_each_year_to_be_toggled(self):
        daily = {date(2025, 1, 1): 1.0, date(2026, 1, 1): 2.0}
        figures = [
            make_monthly_overlay({PRIMARY_STATION_ID: summarize_monthly_rainfall(daily)}),
            make_daily_overlay({PRIMARY_STATION_ID: daily}),
        ]
        for figure in figures:
            with self.subTest(chart=figure.layout.title.text):
                self.assertEqual([trace.name for trace in figure.data], ["2025", "2026"])
                self.assertEqual({trace.legendgroup for trace in figure.data}, {"2025", "2026"})
                self.assertTrue(all(trace.showlegend is not False for trace in figure.data))
                self.assertEqual(figure.layout.legend.title.text, "Year")

    def test_invalid_rain_values_still_fail(self):
        for rain in [-1, "invalid", float("nan"), float("inf")]:
            with self.subTest(rain=rain):
                payload = json.dumps({"epoch": 1796633472, "rain": rain}).encode()
                with patch("weathercloud.update_rainfall.urlopen", return_value=io.BytesIO(payload)):
                    with self.assertRaises(RuntimeError):
                        fetch_current_observation("7978634673")

    def test_http_failure_still_exits_with_station_error(self):
        error = HTTPError("https://app.weathercloud.net/device/values", 503, "Unavailable", {}, None)
        stderr = io.StringIO()
        with (
            patch("sys.argv", ["update-rainfall", "--station-id", "d7978634673"]),
            patch("weathercloud.update_rainfall.urlopen", side_effect=error),
            redirect_stderr(stderr),
        ):
            with self.assertRaises(SystemExit) as failure:
                main()
        self.assertEqual(failure.exception.code, 1)
        self.assertIn("Station d7978634673", stderr.getvalue())
        self.assertIn("503", stderr.getvalue())

    def test_invalid_response_and_missing_update_time_still_fail(self):
        for payload in [b"<html>Unavailable</html>", b"[]", b"{}"]:
            with self.subTest(payload=payload):
                with patch("weathercloud.update_rainfall.urlopen", return_value=io.BytesIO(payload)):
                    with self.assertRaises(RuntimeError):
                        fetch_current_observation("7978634673")

    def test_missing_temperature_hour_breaks_line_instead_of_joining_values(self):
        observations = [
            {"timestamp": "2026-12-07T08:00:00+01:00", "temperature_c": 2.0},
            {"timestamp": "2026-12-07T09:00:00+01:00", "temperature_c": None},
            {"timestamp": "2026-12-07T10:00:00+01:00", "temperature_c": 4.0},
        ]
        figure = make_temperature_chart({"7978634673": observations})
        self.assertEqual(list(figure.data[0].y), [2.0, None, 4.0])
        self.assertFalse(figure.data[0].connectgaps)

    def test_summary_displays_missing_rain_without_losing_available_temperature(self):
        record = {
            "timestamp": "2026-12-07T09:00:00+01:00",
            "temperature_c": -4.5,
            "rain_today_mm": None,
        }
        summary = latest_summary("Langau 124", [record])
        self.assertIn("-4.5 °C", summary)
        self.assertIn("rain unavailable", summary)
        self.assertNotIn("0.0 mm", summary)


if __name__ == "__main__":
    unittest.main()
