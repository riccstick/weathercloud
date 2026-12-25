"""Checks for comparisons with gaps in station coverage."""

import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from weathercloud.build_dashboard import build_html, longest_dry_streak
from weathercloud.dashboard_charts import hourly_history, rainfall_by_day
from weathercloud.plot_rainfall import load_rainfall_with_coverage
from weathercloud.temperature import load_temperatures, monthly_profiles, recent_coverage


class DashboardTests(unittest.TestCase):
    def test_repeated_clock_hour_retains_both_offsets_and_api_overrides_one_instant(self):
        day = date(2025, 10, 26)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "data.csv").write_text(
                "Datum;Temperatur (°C)\n26/10/2025 02:10:00;-5\n26/10/2025 02:10:00;9\n"
            )
            samples = load_temperatures(root, [])
            self.assertEqual(samples[day].hours[2], 2)
            records = [{"timestamp": "2025-10-26T02:10:00+01:00", "temperature_c": 7}]
            samples = load_temperatures(root, records)
            self.assertEqual((samples[day].low, samples[day].high), (-5, 7))
            self.assertEqual(samples[day].hours[2], 1)
            records.append({"timestamp": "2025-10-26T02:10:00+02:00", "temperature_c": -1})
            self.assertEqual(load_temperatures(root, records)[day].hours[2], 3)

    def test_rain_coverage_stops_at_today_in_charts_and_table(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "data.csv").write_text(
                "Datum;Regen (mm)\n2024-12-01;0\n2025-02-01;2\n2025-02-02;0\n2025-02-03;9\n"
            )
            page = build_html(root, root / "site", today=date(2025, 2, 2)).read_text()
            charts = json.loads(page.split('id="chart-data">')[1].split("</script>")[0])
            annual = charts["annual-rainfall"]["default"]["data"][0]
            self.assertEqual(annual["customdata"], [[1, 365, 12], [1, 31, 2]])
            self.assertEqual(annual["y"], [0, 2])
            month = charts["monthly-overlay"]["default"]["data"][1]
            self.assertEqual(month["customdata"][1], [2025, 0])
            self.assertEqual(month["marker"]["symbol"][1], "circle")
            self.assertIn("<td>2 / 33</td>", page)
            self.assertIn("<td>1 / 366</td>", page)

    def test_dry_streak_requires_a_final_slot_and_a_closed_day(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "data.csv").write_text(
                "Datum;Regen (mm)\n2025-01-01T23:50;0\n2025-01-02T00:00;0\n"
                "2025-01-03T23:49;0\n2025-01-04T23:50;0\n2025-01-06T23:50;0\n"
            )
            folder = root / "weathercloud-observations"
            folder.mkdir()
            (folder / "data.jsonl").write_text('{"timestamp":"2025-01-05T22:56:00Z","rain_today_mm":0}\n')
            daily, end_of_day = load_rainfall_with_coverage(root)
            self.assertEqual(end_of_day, {date(2025, 1, n) for n in (1, 4, 5, 6)})
            self.assertEqual(longest_dry_streak(daily, end_of_day, date(2025, 1, 6)), 2)
            self.assertIsNone(longest_dry_streak(daily, set(), date(2025, 1, 6)))
            daily[date(2025, 1, 5)] = 0.1
            self.assertEqual(longest_dry_streak(daily, end_of_day, date(2025, 1, 7)), 1)

    def test_outdoor_comparison_weights_hours_equally_and_omits_sparse_days(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            rows = ["Datum;Temperatur Innen (°C);Temperatur (°C);Regen (mm)"]
            for day in range(1, 21):
                for hour in range(24):
                    rows.append(f"{day:02}/08/2026 {hour:02}:00:00;21;0;0")
            rows += ["01/08/2026 00:10:00;22;2,4;0", "21/08/2026 00:10:00;22;33;0"]
            (root / "data.csv").write_text("\n".join(rows), encoding="utf-16")
            samples = load_temperatures(root, [{"timestamp": "2026-08-01T00:00:00+02:00", "temperature_c": 2.4}])
            self.assertAlmostEqual(samples[date(2026, 8, 1)].average, 0.1)
            self.assertIsNone(samples[date(2026, 8, 21)].average)
            self.assertEqual(len(monthly_profiles(samples)[2026, 8]), 20)
            del samples[date(2026, 8, 1)]
            self.assertFalse(monthly_profiles(samples))

    def test_daily_totals_break_at_gaps_and_align_after_february(self):
        values = {date(2024, 2, 28): 1, date(2024, 3, 1): 3, date(2025, 3, 1): 0}
        leap, regular = rainfall_by_day(values, cumulative=True).data
        self.assertEqual(list(leap.y[58:61]), [1, None, 4])
        self.assertEqual(leap.x[60], regular.x[59])
        self.assertEqual(regular.y[59], 0)
        self.assertEqual(leap.customdata[60], 2)

    def test_missing_hour_without_any_observation_breaks_temperature_line(self):
        rows = [{"timestamp": f"2026-12-01T{hour}:15:00+01:00", "temperature_c": 1.0}
                for hour in ("03", "10")]
        self.assertEqual(list(hourly_history(rows).data[0].y), [1, None, 1])

    def test_sampling_counts_slots_once_across_clock_changes(self):
        epoch = int(datetime(2026, 10, 25, 2, tzinfo=ZoneInfo("Europe/Vienna")).timestamp())
        samples = [{"epoch": epoch + offset, "temperature_c": 0} for offset in (0, 60, 3600)]
        samples.append({"epoch": epoch + 600, "temperature_c": None})
        samples.append({"epoch": epoch + 600, "rain_today_mm": 0})
        self.assertEqual(recent_coverage(samples, date(2026, 10, 26), "temperature_c"), (2, 1014))
        self.assertEqual(recent_coverage(samples, date(2026, 10, 26), "rain_today_mm"), (1, 1014))
        self.assertEqual(recent_coverage(samples, date(2026, 3, 30), "temperature_c"), (0, 1002))

    def test_full_temperature_coverage_does_not_hide_rain_outage(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            start = datetime(2026, 1, 1, tzinfo=ZoneInfo("Europe/Vienna"))
            observations = root / "weathercloud-observations"
            observations.mkdir()
            with (observations / "data.jsonl").open("w") as stream:
                for slot in range(1008):
                    stamp = start + timedelta(minutes=10 * slot)
                    print(json.dumps({"epoch": stamp.timestamp(), "timestamp": stamp.isoformat(),
                                      "temperature_c": 0, "rain_today_mm": None}), file=stream)
            page = build_html(root, root / "site", today=date(2026, 1, 8)).read_text()
            self.assertIn("<dt>Temperature coverage</dt><dd>100.0%</dd>", page)
            self.assertIn('<dt>Rain coverage</dt><dd class="low">0.0%</dd>', page)
            self.assertIn("Sparse rain readings", page)
            self.assertNotIn("Sparse temperature readings", page)
