"""Temperature and rainfall comparisons for the static dashboard."""

import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import mean

import plotly.graph_objects as go

from weathercloud.temperature import TemperatureDay

COLORS = ["#6b7595", "#078677", "#9864bd", "#3467bd", "#cf531c", "#b93461"]
MONTHS = list(calendar.month_abbr)[1:]


def chart() -> go.Figure:
    fig = go.Figure()
    fig.update_layout(
        template="plotly_white", margin=dict(l=48, r=18, t=16, b=38),
        font=dict(family="system-ui, sans-serif", size=12, color="#405668"),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        hovermode="x unified", colorway=COLORS,
        legend=dict(orientation="h", y=-0.16, title_text="Year"),
        dragmode="zoom",
    )
    fig.update_xaxes(showgrid=False, automargin=True)
    fig.update_yaxes(gridcolor="#e2e9ed", zerolinecolor="#9fadb9", automargin=True)
    return fig


def typical_day(profiles, years, month):
    fig = chart()
    for i, year in enumerate(years):
        group = profiles.get((year, month))
        if not group:
            continue
        fig.add_scatter(
            x=list(range(24)), y=[round(mean(d.hours[h] for d in group), 2) for h in range(24)],
            name=f"{year} · {len(group)} days", mode="lines+markers",
            line=dict(width=2.6, color=COLORS[i % len(COLORS)]), marker_size=5,
            hovertemplate="%{y:.1f} °C<extra>%{fullData.name}</extra>",
        )
    fig.update_xaxes(tickvals=list(range(0, 24, 4)), ticktext=[f"{h:02}:00" for h in range(0, 24, 4)])
    fig.update_yaxes(ticksuffix="°")
    return fig


def monthly_temperature(profiles, years):
    fig = chart()
    for i, year in enumerate(years):
        groups = [profiles.get((year, m), []) for m in range(1, 13)]
        if not any(groups):
            continue
        fig.add_scatter(
            x=MONTHS, y=[mean(d.average for d in g) if g else None for g in groups],
            name=str(year), mode="lines+markers", line_color=COLORS[i % len(COLORS)],
            customdata=list(map(len, groups)), connectgaps=False,
            hovertemplate="%{y:.1f} °C · %{customdata} days<extra>%{fullData.name}</extra>",
        )
    fig.update_yaxes(ticksuffix="°")
    return fig


def seasonal_range(days: dict[date, TemperatureDay], year: int):
    fig = chart()
    dates = [date(year, 1, 1) + timedelta(days=i) for i in range(365 + calendar.isleap(year))]
    values = [days.get(day) for day in dates]
    # Draw each observed range separately so a gap never gets a shaded bridge.
    fig.add_bar(
        x=dates, base=[d.low if d else None for d in values],
        y=[d.high - d.low if d else None for d in values], marker_color="#b7dfd9",
        name="Observed low to high", customdata=[[d.low, d.high, len(d.hours)] if d else None for d in values],
        hovertemplate="%{customdata[0]:.1f} to %{customdata[1]:.1f} °C · %{customdata[2]} h sampled<extra></extra>",
    )
    fig.add_scatter(
        x=dates, y=[d.average if d else None for d in values], name="Daily mean",
        mode="lines+markers", marker_size=3, line_color="#006d64", connectgaps=False,
        hovertemplate="Mean %{y:.1f} °C<extra></extra>",
    )
    fig.add_scatter(
        x=dates, y=[d.low if d and d.low == d.high else None for d in values],
        mode="markers", marker=dict(color="#627487", size=4), name="Single value", hoverinfo="skip",
    )
    fig.update_layout(bargap=0, legend_title_text="")
    fig.update_xaxes(tickformat="%b", hoverformat="%d %b %Y", nticks=8)
    fig.update_yaxes(ticksuffix="°")
    return fig


def temperature_calendar(days, year):
    fig = chart()
    rows = []
    for m in range(1, 13):
        row = []
        for n in range(1, 32):
            d = days.get(date(year, m, n)) if n <= calendar.monthrange(year, m)[1] else None
            row.append(d.average if d else None)
        rows.append(row)
    fig.add_heatmap(
        x=list(range(1, 32)), y=MONTHS, z=rows, zmin=-10, zmax=30, xgap=1, ygap=2,
        colorscale=["#315f9e", "#8cc9df", "#e7f2ef", "#ffc270", "#ca421e"],
        colorbar=dict(orientation="h", thickness=9, len=.65, y=-.12, ticksuffix="°"),
        hoverongaps=False, hovertemplate="%{x} %{y} · %{z:.1f} °C<extra></extra>",
    )
    fig.update_yaxes(autorange="reversed", showgrid=False, dtick=1)
    fig.update_xaxes(dtick=3, tick0=1)
    fig.update_layout(hovermode="closest")
    return fig


def rainfall_by_day(daily, cumulative=False):
    fig = chart()
    grouped = defaultdict(dict)
    for day, value in daily.items():
        grouped[day.year][day.replace(year=2000)] = value
    dates = [date(2000, 1, 1) + timedelta(days=i) for i in range(366)]
    for i, (year, readings) in enumerate(sorted(grouped.items())):
        total = 0
        values, labels, counts = [], [], []
        count = 0
        for day in dates:
            if day.month == 2 and day.day == 29 and not calendar.isleap(year):
                continue
            labels.append(day)
            rain = readings.get(day)
            if rain is not None:
                total += rain
                count += 1
            counts.append(count)
            values.append(total if cumulative and rain is not None else rain)
        fig.add_scatter(
            x=labels, y=values, name=str(year), legendgroup=str(year), connectgaps=False,
            customdata=counts, mode="lines+markers", marker_size=3 if cumulative else 2,
            line=dict(width=2 if cumulative else 1.3, color=COLORS[i % len(COLORS)]),
            hovertemplate="%{y:.1f} mm" + (" · %{customdata} days observed" if cumulative else "")
            + "<extra>%{fullData.name}</extra>",
        )
    fig.update_xaxes(type="date", tickformat="%b", hoverformat="%d %b", nticks=8)
    fig.update_yaxes(rangemode="tozero")
    return fig


def hourly_history(observations):
    hourly = defaultdict(list)
    for record in observations:
        stamp = datetime.fromisoformat(record["timestamp"]).replace(minute=0, second=0, microsecond=0)
        if record.get("temperature_c") is not None:
            hourly[stamp].append(float(record["temperature_c"]))
        else:
            hourly.setdefault(stamp, [])
    stamps, values = [], []
    previous = None
    for stamp, readings in sorted(hourly.items()):
        if previous and stamp - previous > timedelta(hours=1):
            stamps.append((previous + timedelta(hours=1)).isoformat())
            values.append(None)
        stamps.append(stamp.isoformat())
        values.append(mean(readings) if readings else None)
        previous = stamp
    fig = chart()
    fig.add_scatter(x=stamps, y=values, mode="lines+markers", connectgaps=False, marker_size=4,
                    line_color="#027c71", hovertemplate="%{y:.1f} °C<extra></extra>")
    fig.update_layout(showlegend=False)
    fig.update_yaxes(ticksuffix="°")
    fig.update_xaxes(type="date", hoverformat="%d %b %Y, %H:%M")
    return fig
