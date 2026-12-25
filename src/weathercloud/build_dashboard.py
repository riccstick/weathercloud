"""Build a static HTML dashboard of rainfall and temperature."""

from __future__ import annotations

import argparse
import calendar
import json
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path

import plotly.graph_objects as go
from plotly.offline import get_plotlyjs

from weathercloud.dashboard_charts import (
    COLORS, chart, hourly_history, monthly_temperature, rainfall_by_day,
    seasonal_range, temperature_calendar, typical_day,
)
from weathercloud.temperature import MIN_PROFILE_DAYS, load_temperatures, monthly_profiles, recent_coverage

from weathercloud.plot_rainfall import (
    PRIMARY_STATION_ID,
    STATION_ZONE,
    load_rainfall_with_coverage,
    summarize_monthly_rainfall,
    summarize_yearly_rainfall,
)


ASSETS = Path(__file__).parent
OBSERVATIONS_DIR = "weathercloud-observations"
STATIONS = {
    PRIMARY_STATION_ID: "Langau 124",
}


def load_observations(data_dir: Path, station_id: str) -> list[dict[str, object]]:
    observations: list[dict[str, object]] = []
    observations_dir = data_dir / OBSERVATIONS_DIR
    paths = sorted((observations_dir / station_id).glob("*.jsonl"))
    if station_id == PRIMARY_STATION_ID:
        # Older readings were stored directly under weathercloud-observations.
        paths += sorted(observations_dir.glob("*.jsonl"))
    for path in paths:
        with path.open("r", encoding="utf-8") as jsonl_file:
            for line_number, line in enumerate(jsonl_file, start=1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSON in {path} at line {line_number}") from exc
                if not isinstance(record, dict):
                    raise ValueError(f"Expected an observation object in {path} at line {line_number}")
                if not isinstance(record.get("timestamp"), str):
                    raise ValueError(f"Missing timestamp in {path} at line {line_number}")
                observations.append(record)
    observations.sort(key=lambda record: int(record["epoch"]))
    return observations


def year_end(year: int, today: date) -> date:
    return min(today, date(year, 12, 31))


def make_yearly_chart(monthly_by_station: dict[str, dict], today: date | None = None) -> go.Figure:
    today = today or datetime.now(STATION_ZONE).date()
    figure = chart()
    for station_id, monthly in monthly_by_station.items():
        yearly = summarize_yearly_rainfall(monthly)
        years = sorted(yearly)
        if not years:
            continue
        figure.add_bar(
            x=[str(year) for year in years],
            y=[yearly[year].total_mm for year in years],
            name=STATIONS[station_id],
            legendgroup=station_id,
            marker_color="#2379a1",
            text=[f"{yearly[year].total_mm:.1f}" for year in years],
            textposition="outside", cliponaxis=False,
            customdata=[
                [yearly[year].months_with_readings, year_end(year, today).timetuple().tm_yday
                 - sum(m.days_with_readings for (y, _), m in monthly.items() if y == year),
                 year_end(year, today).month]
                for year in years
            ],
            hovertemplate=(
                "Year %{x}<br>%{y:.1f} mm"
                "<br>Months with readings: %{customdata[0]}/%{customdata[2]}"
                "<br>Days without readings: %{customdata[1]}"
                "<extra>%{fullData.name}</extra>"
            ),
        )
    figure.update_layout(showlegend=False, hovermode="closest")
    figure.update_yaxes(title_text="Rainfall (mm)", rangemode="tozero")
    figure.update_xaxes(type="category")
    return figure


def make_monthly_overlay(monthly_by_station: dict[str, dict], today: date | None = None) -> go.Figure:
    today = today or datetime.now(STATION_ZONE).date()
    years = sorted({year for monthly in monthly_by_station.values() for year, _month in monthly})
    month_numbers = list(range(1, 13))
    figure = chart()
    for monthly in monthly_by_station.values():
        for year_index, year in enumerate(years):
            values = [monthly[(year, month)].total_mm if (year, month) in monthly else None for month in month_numbers]
            customdata = []
            for month in month_numbers:
                total = monthly.get((year, month))
                missing = total.missing_days if total else None
                if total and (year, month) == (today.year, today.month):
                    missing = today.day - total.days_with_readings
                customdata.append([year, missing])
            point_symbols = ["circle-open" if missing else "circle" for _, missing in customdata]
            figure.add_trace(
                go.Scatter(
                    x=[calendar.month_abbr[month] for month in month_numbers],
                    y=values,
                    customdata=customdata,
                    mode="lines+markers",
                    name=str(year),
                    legendgroup=str(year),
                    line={
                        "width": 2,
                        "color": COLORS[year_index % len(COLORS)],
                    },
                    marker={"size": 7, "symbol": point_symbols},
                    connectgaps=False,
                    hovertemplate=(
                        "%{x}: %{y:.1f} mm"
                        "<br>Days without readings: %{customdata[1]}"
                        "<extra>%{fullData.name}</extra>"
                    ),
                )
            )
    figure.update_layout(hovermode="x unified")
    figure.update_yaxes(title_text="Rainfall (mm)", rangemode="tozero")
    figure.update_xaxes(type="category")
    return figure


def make_daily_overlay(daily_by_station: dict[str, dict]) -> go.Figure:
    return rainfall_by_day(daily_by_station.get(PRIMARY_STATION_ID, {}))


def make_heatmap(monthly_by_station: dict[str, dict]) -> go.Figure:
    months = list(range(1, 13))
    row_names: list[str] = []
    values: list[list[float | None]] = []
    totals = []
    for monthly in monthly_by_station.values():
        years = sorted({year for year, _month in monthly})
        for year in years:
            row_names.append(str(year))
            values.append([
                monthly[(year, month)].total_mm if (year, month) in monthly else None
                for month in months
            ])
        totals.extend(monthly.values())
    maximum = max((total.total_mm for total in totals), default=1.0) or 1.0
    figure = chart()
    figure.add_trace(
        go.Heatmap(
            x=[calendar.month_abbr[month] for month in months],
            y=row_names,
            z=values,
            zmin=0,
            zmax=maximum,
            colorscale="Blues",
            colorbar=dict(orientation="h", thickness=9, len=.6, y=-.12, ticksuffix=" mm"),
            xgap=2, ygap=2,
            hoverongaps=False,
            hovertemplate="%{y} · %{x}: %{z:.1f} mm<extra></extra>",
        )
    )
    figure.update_layout(hovermode="closest")
    figure.update_xaxes(side="top", type="category")
    figure.update_yaxes(autorange="reversed", type="category", showgrid=False)
    return figure


def make_temperature_chart(observations_by_station: dict[str, list[dict[str, object]]]) -> go.Figure:
    return hourly_history(observations_by_station.get(PRIMARY_STATION_ID, []))


def latest_summary(station_name: str, observations: list[dict[str, object]]) -> str:
    if not observations:
        return f"{station_name}: no API observations have been recorded yet."
    latest = observations[-1]
    timestamp = datetime.fromisoformat(str(latest["timestamp"]))
    temperature = latest.get("temperature_c")
    temperature_text = "temperature unavailable" if temperature is None else f"{float(temperature):.1f} °C"
    rain = latest.get("rain_today_mm")
    rain_text = "rain unavailable" if rain is None else f"{float(rain):.1f} mm rain that day"
    return (
        f"{station_name} · latest update {timestamp:%d %b %Y, %H:%M %Z} · "
        f"{temperature_text} · {rain_text}"
    )


def longest_dry_streak(rain: dict[date, float], end_of_day: set[date], today: date) -> int | None:
    longest = None
    streak = 0
    previous = None
    for day in sorted(rain):
        if day >= today or (rain[day] == 0 and day not in end_of_day):
            continue
        if previous is None or day - previous != timedelta(days=1):
            streak = 0
        streak = streak + 1 if rain[day] == 0 else 0
        longest = max(longest or 0, streak)
        previous = day
    return longest


def records_table(days, daily, years, end_of_day, today):
    rows = []
    for year in reversed(years):
        temps = {day: item for day, item in days.items() if day.year == year}
        rain = {day: value for day, value in daily.items() if day.year == year}
        full = [d for d in temps.values() if len(d.hours) == 24]
        hot = sum(d.high >= 30 for d in full)
        frost = sum(d.low < 0 for d in full)
        high = max(temps, key=lambda d: temps[d].high, default=None)
        low = min(temps, key=lambda d: temps[d].low, default=None)
        wet = max(rain, key=rain.get, default=None)
        longest = longest_dry_streak(rain, end_of_day, today)
        cells = [
            f"{temps[high].high:.1f}° · {high:%d %b}" if high else "—",
            f"{temps[low].low:.1f}° · {low:%d %b}" if low else "—",
            str(frost) if full else "—", str(hot) if full else "—", str(len(full)),
            f"{rain[wet]:.1f} mm · {wet:%d %b}" if wet else "—",
            str(longest) if longest is not None else "—",
            f"{len(rain)} / {year_end(year, today).timetuple().tm_yday}",
        ]
        rows.append(f'<tr><th scope="row">{year}</th>' + ''.join(f"<td>{c}</td>" for c in cells) + "</tr>")
    return "".join(rows)


def metric(label, value, note, warning=False):
    style = ' class="low"' if warning else ''
    return f'<div><dt>{label}</dt><dd{style}>{value}</dd><small>{note}</small></div>'


def build_html(data_dir: Path, output_dir: Path, *, today: date | None = None) -> Path:
    today = today or datetime.now(STATION_ZONE).date()
    station = PRIMARY_STATION_ID
    cutoff = datetime.combine(today + timedelta(days=1), datetime.min.time(), STATION_ZONE).timestamp()
    observations = [
        row for row in load_observations(data_dir, station) if int(row["epoch"]) < cutoff
    ]
    try:
        daily, end_of_day = load_rainfall_with_coverage(data_dir, station)
    except FileNotFoundError:
        daily, end_of_day = {}, set()
    daily = {day: total for day, total in daily.items() if day <= today}
    monthly = summarize_monthly_rainfall(daily)
    days = {day: temp for day, temp in load_temperatures(data_dir, observations).items() if day <= today}
    profiles = monthly_profiles(days)
    years = sorted({d.year for d in days} | {d.year for d in daily})
    recent_end = today - timedelta(days=1)
    recent_start = today - timedelta(days=7)
    last = observations[-1] if observations else {}
    last_date = datetime.fromisoformat(last["timestamp"]).date() if last else None
    latest = latest_summary(STATIONS[station], observations)
    month = monthly.get((today.year, today.month))
    recent = [item for day, item in days.items() if recent_start <= day < today]
    cards = [
        metric("Lowest observed", f"{min(d.low for d in recent):.1f} °C" if recent else "—",
               f"{recent_start:%d %b} – {recent_end:%d %b}"),
        metric("Highest observed", f"{max(d.high for d in recent):.1f} °C" if recent else "—",
               f"{recent_start:%d %b} – {recent_end:%d %b}"),
        metric(f"{today:%B} rainfall", f"{month.total_mm:.1f} mm" if month else "—",
               f"{month.days_with_readings if month else 0} of {today.day} days sampled"),
    ]
    notices = []
    if last_date and last_date < recent_end:
        notices.append(f"Last station reading on {last_date:%d %b %Y}.")
    for field, label, warning in (
        ("temperature_c", "Temperature", "Sparse temperature readings can miss extremes."),
        ("rain_today_mm", "Rain", "Sparse rain readings can miss late rainfall."),
    ):
        sampled, expected = recent_coverage(observations, today, field)
        coverage = sampled / expected
        cards.append(metric(f"{label} coverage", f"{coverage:.1%}",
                            f"{sampled:,} of {expected:,} slots in 7 days", coverage < .9))
        if coverage < .9:
            notices.append(warning)
    charts = {}

    def panel(key, title, note, figures, wide=False, default=None):
        selector = ""
        if isinstance(figures, dict):
            options = "".join(
                f'<option{" selected" if name == default else ""}>{escape(name)}</option>'
                for name in figures
            )
            selector = f'<select aria-label="{title} period" id="{key}-choice">{options}</select>'
        else:
            figures = {"default": figures}
        charts[key] = {name: json.loads(figure.to_json()) for name, figure in figures.items()}
        return f"""<article class="{'wide' if wide else ''}">
        <div class="row"><h3 id="{key}-title">{title}</h3>{selector}</div>
        <p class="note">{note}</p><div class="plot" id="{key}" aria-labelledby="{key}-title"></div></article>"""

    available = sorted({m for _, m in profiles})
    preferred = max(available, key=lambda m: (m == today.month, sum(k == m for _, k in profiles)),
                    default=None)
    temp_panels = []
    if available:
        temp_panels.append(panel(
            "typical-day", "A typical day by hour",
            f"Mean outdoor temperature in °C. Each year needs {MIN_PROFILE_DAYS} days with readings in all 24 hours.",
            {calendar.month_name[m]: typical_day(profiles, years, m) for m in available},
            wide=True, default=calendar.month_name[preferred],
        ))
        temp_panels.append(panel(
            "monthly-temperature", "Monthly mean temperature",
            "Each qualifying day has equal weight. Gaps indicate too few qualifying days.",
            monthly_temperature(profiles, years),
        ))
    temp_years = sorted({d.year for d in days}, reverse=True)
    if temp_years:
        temp_panels.extend([
            panel("temperature-calendar", "Daily mean temperature",
                  "Rows show months, columns show days. Blank cells lack a full day of hourly readings.",
                  {str(y): temperature_calendar(days, y) for y in temp_years}, wide=not available),
            panel("daily-range", "Observed daily range",
                  "Bars span the lowest and highest samples. The mean line needs all 24 hours. Dots mark single values.",
                  {str(y): seasonal_range(days, y) for y in temp_years}, wide=True),
        ])
    if any(item.get("temperature_c") is not None for item in observations):
        temp_panels.append(panel(
            "temperature-history", "Hourly station readings",
            "Hourly means in °C from automatic collection. Missing hours break the line. Drag to zoom and double-click to reset.",
            make_temperature_chart({station: observations}), wide=True,
        ))
    rain_panels = []
    if daily:
        rain_panels = [
            panel("rain-progress", "Rainfall through the year",
                  "Running sum of observed daily totals in mm. Lines resume after gaps without estimating missing rain. Hover for days sampled.",
                  rainfall_by_day(daily, cumulative=True), wide=True),
            panel("annual-rainfall", "Annual rainfall",
                  "Observed totals in mm. See the table below for days covered in each year.",
                  make_yearly_chart({station: monthly}, today)),
            panel("monthly-overlay", "Monthly rainfall",
                  "Open circles indicate months with missing days. Click a year to hide or show it.",
                  make_monthly_overlay({station: monthly}, today)),
            panel("daily-overlay", "Daily rainfall",
                  "Daily maximum reported totals in mm, aligned by calendar date across leap years.",
                  make_daily_overlay({station: daily}), wide=True),
            panel("monthly-heatmap", "Monthly rainfall map",
                  "Darker blue means more recorded rain. Blank months have no readings.",
                  make_heatmap({station: monthly}), wide=True),
        ]
    payload = json.dumps(charts, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    page = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="Compare outdoor temperatures, rainfall and weather records at Langau 124.">
  <title>Langau 124 · Weather history</title>
  <style>{(ASSETS / "dashboard.css").read_text(encoding="utf-8")}</style>
</head>
<body>
  <header><div>
    <p class="eyebrow">Langau 124 &nbsp; / &nbsp; Weather station</p>
    <h1>Rainfall and temperature</h1>
    <p class="latest">{escape(latest)}</p>
  </div></header>
  <nav aria-label="Dashboard sections"><div>
    <a href="#temperature">Temperature</a><a href="#rain">Rainfall</a>
    <a href="#records">Records</a><a href="#coverage">Coverage</a>
  </div></nav>
  <main>
    <dl class="metrics">{''.join(cards)}</dl>
    <p class="note low">{' '.join(notices)}</p>
    <section id="temperature"><p class="eyebrow">Outdoor readings · °C</p><h2>Temperature</h2>
      <div class="grid">{''.join(temp_panels) or '<p>No temperature readings available.</p>'}</div>
    </section>
    <section id="rain"><p class="eyebrow">Recorded totals · mm</p><h2>Rainfall</h2>
      <div class="grid">{''.join(rain_panels) or '<p>No rainfall readings available.</p>'}</div>
    </section>
    <section id="records"><p class="eyebrow">Annual overview</p><h2>Records and extremes</h2>
      <article><p class="note">Frost days fall below 0 °C. Hot days reach 30 °C. Both counts use days sampled in all 24 hours.
      Highs and lows use all available readings.</p>
      <div class="table" tabindex="0" role="region" aria-label="Weather records by year">
      <table><thead><tr><th>Year</th><th>High °C</th><th>Low °C</th><th>Frost days</th><th>Hot days</th><th>Days with 24 h</th>
      <th>Wettest day</th><th>Longest dry streak</th><th>Days with rain data</th></tr></thead>
      <tbody>{records_table(days, daily, years, end_of_day, today)}</tbody></table></div>
      <p class="note">Dry streaks require consecutive completed days with a maximum of 0 mm and a reading at or after 23:50.
      Gaps break the streak. Rain coverage counts dates through today.</p></article>
    </section>
    <footer id="coverage">
      <strong>Data coverage · Updated {today:%d %b %Y} · Europe/Vienna</strong>
      <p>Coverage counts ten-minute intervals with API readings for each sensor over the previous seven calendar days.</p>
      <details><summary>How the charts work</summary>
      <p>Outdoor temperatures combine historical exports with automatic station readings. Daily means average the 24 local clock hours.
      Both occurrences of 02:00 contribute to the same clock hour when clocks go back.
      Monthly and hourly comparisons need at least {MIN_PROFILE_DAYS} qualifying days per month.</p>
      <p>Rainfall totals sum the highest reported cumulative rain per local day. A sampled date can contain just one reading.
      Years with unequal coverage may appear drier because of missing observations.</p></details>
    </footer>
  </main>
  <noscript>Enable JavaScript for interactive charts.</noscript>
  <script src="plotly.min.js"></script>
  <script type="application/json" id="chart-data">{payload}</script>
  <script>{(ASSETS / "dashboard.js").read_text(encoding="utf-8")}</script>
</body></html>"""
    output_dir.mkdir(parents=True, exist_ok=True)
    output_file = output_dir / "index.html"
    output_file.write_text(page, encoding="utf-8")
    (output_dir / "plotly.min.js").write_text(get_plotlyjs(), encoding="utf-8")
    (output_dir / ".nojekyll").touch()
    return output_file


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate an interactive static weather dashboard.")
    parser.add_argument("--data-dir", type=Path, default=Path("data"), help="directory containing rainfall files")
    parser.add_argument("--output-dir", type=Path, default=Path("site"), help="directory for the Pages site")
    args = parser.parse_args()
    output_file = build_html(args.data_dir, args.output_dir)
    print(f"Generated dashboard at {output_file}")


if __name__ == "__main__":
    main()
