"""Checks for comparisons with gaps in station coverage."""

import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from weathercloud.dashboard_charts import hourly_history, rainfall_by_day
from weathercloud.temperature import load_temperatures, monthly_profiles, recent_coverage


class DashboardTests(unittest.TestCase):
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
        self.assertEqual(recent_coverage(samples, date(2026, 10, 26)), (2, 1014))
        self.assertEqual(recent_coverage(samples, date(2026, 3, 30)), (0, 1002))
