const charts = JSON.parse(document.getElementById("chart-data").textContent);
const config = {responsive: true, displaylogo: false, displayModeBar: false, scrollZoom: false};
for (const [id, choices] of Object.entries(charts)) {
  const target = document.getElementById(id);
  const selector = document.getElementById(id + "-choice");
  function draw() {
    const figure = choices[selector ? selector.value : "default"];
    if (!figure.data.length || figure.data.every(trace => !trace.y?.length)) {
      target.textContent = "No readings available for this period.";
      return;
    }
    Plotly.react(target, figure.data, figure.layout, config);
  }
  selector?.addEventListener("change", draw);
  draw();
}
