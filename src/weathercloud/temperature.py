"""Outdoor temperature statistics in station-local time."""

from __future__ import annotations

import csv
import io
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from statistics import mean

from weathercloud.plot_rainfall import STATION_ZONE, decode_csv, parse_timestamp

MIN_PROFILE_DAYS = 20


@dataclass(frozen=True)
class TemperatureDay:
    low: float
    high: float
    hours: dict[int, float]

    @property
    def average(self) -> float | None:
        return mean(self.hours.values()) if len(self.hours) == 24 else None


def load_temperatures(data_dir: Path, observations: list[dict]) -> dict[date, TemperatureDay]:
    """Combine outdoor CSV and API readings. Prefer API values at matching instants."""
    samples: dict[datetime, float] = {}
    for path in sorted(data_dir.glob("*.csv")):
        reader = csv.DictReader(io.StringIO(decode_csv(path)), delimiter=";")
        if not reader.fieldnames or "Temperatur (°C)" not in reader.fieldnames:
            continue
        seen = set()
        for row in reader:
            raw_stamp = row[reader.fieldnames[0]]
            raw = (row.get("Temperatur (°C)") or "").strip()
            if not raw and not raw_stamp.strip():
                continue
            stamp = parse_timestamp(raw_stamp)
            if stamp.tzinfo is None:
                # The chronological CSV repeats local timestamps when clocks go back.
                local = stamp.replace(tzinfo=STATION_ZONE, fold=int(stamp in seen))
                seen.add(stamp)
                stamp = local
            if raw:
                samples[stamp.astimezone(UTC)] = float(raw.replace(",", "."))

    for record in observations:
        if record.get("temperature_c") is not None:
            stamp = datetime.fromisoformat(record["timestamp"])
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=STATION_ZONE)
            samples[stamp.astimezone(UTC)] = float(record["temperature_c"])

    grouped = defaultdict(lambda: defaultdict(list))
    for stamp, value in samples.items():
        if math.isfinite(value):
            local = stamp.astimezone(STATION_ZONE)
            grouped[local.date()][local.hour].append(value)

    result = {}
    for day, buckets in grouped.items():
        values = [v for bucket in buckets.values() for v in bucket]
        result[day] = TemperatureDay(
            min(values), max(values), {hour: mean(bucket) for hour, bucket in buckets.items()}
        )
    return result


def monthly_profiles(days: dict[date, TemperatureDay]) -> dict[tuple[int, int], list[TemperatureDay]]:
    """Compare only days with samples in every local clock hour."""
    groups = defaultdict(list)
    for day, readings in days.items():
        if len(readings.hours) == 24:
            groups[day.year, day.month].append(readings)
    return {key: group for key, group in groups.items() if len(group) >= MIN_PROFILE_DAYS}


def recent_coverage(observations: list[dict], end: date, field: str) -> tuple[int, int]:
    """Count one sensor's ten-minute slots over seven closed local days, including DST changes."""
    start = end - timedelta(days=7)
    first, last = (int(datetime.combine(d, datetime.min.time(), STATION_ZONE).timestamp()) for d in (start, end))
    slots = {
        int(r["epoch"]) // 600 for r in observations
        if first <= int(r["epoch"]) < last
        and r.get(field) is not None
    }
    return len(slots), (last - first) // 600
