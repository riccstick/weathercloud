# Weathercloud

Plot monthly rainfall from Weathercloud CSV exports in `data/`.

## Setup

Install [uv](https://docs.astral.sh/uv/), then create the project environment and install its locked dependencies:

```sh
uv sync
```

## Generate the plot

```sh
uv run plot-rainfall
```

This writes `plots/monthly-rainfall.png`, `plots/yearly-rainfall.png`, `plots/monthly-rainfall-overlay.png`, `plots/daily-rainfall-overlay.png`, and `plots/monthly-rainfall-heatmap.png`. The annual plot sums the available monthly totals. Hatched annual bars are partial because one or more months or days are missing; the x-axis shows how many months have data. The monthly overlay puts Jan–Dec on one axis and draws a separate line for each year. The daily overlay aligns days of the year and draws one line per year. The heatmap puts months across and years down, with cell color and labels showing monthly totals. Gaps mark dates or months without data.

Choose another input directory or output paths with:

```sh
uv run plot-rainfall --data-dir data --output plots/monthly.png --yearly-output plots/yearly.png --overlay-output plots/monthly-overlay.png --daily-output plots/daily-overlay.png --heatmap-output plots/heatmap.png
```

The plot compares calendar-month rainfall across years. For each date, the script takes the maximum `Regen (mm)` reading, then sums those daily values. Hatched bars indicate at least one day without rain readings; months with no CSV data have no bar.

## Update from Weathercloud

The unofficial [weathercloud-js](https://github.com/maxime-mrl/weathercloud-js) project reads the current station values. This project records Langau 124 (`7978634673`) as monthly JSON Lines files under `data/weathercloud-observations/7978634673/`. Each record contains its station ID, local timestamp, temperature, daily rainfall total, and rain rate. The existing CSV exports provide historical rainfall for Langau 124. The station uses the `Europe/Vienna` timezone.

Fetch the latest update manually with your station ID (9–10 digits, optionally prefixed with `d`):

```sh
uv run update-rainfall --station-id d7978634673
uv run plot-rainfall
```

The GitHub Actions workflow in `.github/workflows/collect-weathercloud.yml` collects Langau 124 every 10 minutes and commits new readings to the default branch. The station ID is a public identifier; no API password or GitHub secret is needed. Repository Actions settings must allow workflows to write contents.

Weathercloud can omit individual sensor readings. The collector stores those measurements as JSON `null`, logs a warning, and keeps any values that are available. The dashboard shows unavailable readings and excludes missing rain values from totals rather than treating them as zero. Network failures, invalid responses, and invalid numeric readings still fail collection. Check **Collect Langau 124 observation** for the underlying error.

If a later response provides missing measurements for an already stored update time, the collector fills those fields in the existing record. Known readings, including zero, remain unchanged; repeated responses add no duplicates. Updates replace the JSONL file atomically so a failed write preserves the original archive.

This uses Weathercloud's unofficial, reverse-engineered API, which may change. Its historical graph endpoint is listed as experimental, so the collector adds readings going forward and does not backfill missing months. GitHub scheduled workflows can start late during periods of high load and only run from the default branch. The API's rain field is the cumulative total for the station's local day in `Europe/Vienna`.

## GitHub Pages dashboard

The Langau dashboard combines outdoor temperature from the CSV column `Temperatur (°C)` with the station's JSONL readings. Choose a month to compare hourly profiles across years, or a year to view daily ranges and the temperature calendar. Each daily mean weights the 24 local clock hours equally. Monthly averages and hourly profiles require at least 20 days with a reading in every clock hour. Frost days (below 0 °C) and hot days (at least 30 °C) also require all 24 hours. Observed extremes include sparse days.

When clocks go back, both occurrences of 02:00 contribute readings to the same clock-hour mean. API readings override CSV values only at matching instants.

The dashboard counts ten-minute API intervals separately for temperature and rain during the previous seven complete days in Vienna. Each sensor gets its own warning below 90% coverage.

Monthly and yearly rain coverage counts dates through today. Cumulative rainfall includes only observed daily maxima. A gap breaks the line and the sum resumes with the next observed day. Dry streaks require consecutive completed days with a maximum of 0 mm and a cumulative reading in the final ten-minute slot (23:50 or later). A missing or unconfirmed day breaks the streak.

Generate the page locally with:

```sh
uv run build-rainfall-dashboard --data-dir data --output-dir site
```

Open `site/index.html` locally. Keep `site/plotly.min.js` alongside it for interactive charts.

The `Build and publish weather dashboard` workflow deploys once a day at 01:17 UTC. New Weathercloud readings continue to be collected every 10 minutes, then appear in the dashboard after its daily rebuild. Dashboard code and dependency changes deploy on push, and the workflow can be run manually from the Actions page. To enable Pages, open **Settings → Pages → Build and deployment** and set **Source** to **GitHub Actions**. The deployed URL is shown on the workflow's deployment environment in GitHub.
