const charts = JSON.parse(document.getElementById("chart-data").textContent);
const config = {responsive: true, displaylogo: false, displayModeBar: false, scrollZoom: false};
for (const [id, choices] of Object.entries(charts)) {
  const target = document.getElementById(id);
  const selector = document.getElementById(id + "-choice");
  function draw() {
    const figure = choices[selector ? selector.value : "default"];
    const hasReadings = figure.data.some(trace => trace.type === "heatmap"
      ? trace.z?.some(row => row?.some(Number.isFinite))
      : trace.y?.some(Number.isFinite));
    if (!hasReadings) {
      if (target.data) Plotly.purge(target);
      target.textContent = "No readings available for this period.";
      return;
    }
    if (!target.data) target.textContent = "";
    Plotly.react(target, figure.data, figure.layout, config);
  }
  selector?.addEventListener("change", draw);
  draw();
}
