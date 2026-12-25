const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {test} = require("node:test");
const {runInNewContext} = require("node:vm");
const {resolve} = require("node:path");

test("calendar switches between zero, unavailable and populated periods", () => {
  const heatmap = value => ({data: [{type: "heatmap", y: ["Jan"], z: [[null, value]]}]});
  const charts = {calendar: {zero: heatmap(0), empty: heatmap(null), valid: heatmap(-1)}};
  const calendar = {};
  const selector = {
    value: "zero",
    addEventListener(event, callback) { this[event] = callback; },
  };
  const elements = {
    "chart-data": {textContent: JSON.stringify(charts)},
    calendar,
    "calendar-choice": selector,
  };
  const script = readFileSync(resolve(__dirname, "../src/weathercloud/dashboard.js"), "utf8");
  runInNewContext(script, {
    document: {getElementById: id => elements[id]},
    Plotly: {
      react(target, data) { target.data = data; },
      purge(target) { delete target.data; },
    },
  });
  assert.equal(calendar.data[0].z[0][1], 0);
  selector.value = "empty";
  selector.change();
  assert.equal(calendar.data, undefined);
  assert.match(calendar.textContent, /No readings/);
  selector.value = "valid";
  selector.change();
  assert.equal(calendar.textContent, "");
  assert.equal(calendar.data[0].z[0][1], -1);
});
