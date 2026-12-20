import {$, chart, colors, dateAtSite, element, format, get, legend, showError, stat, timestamp} from "./shared.js";

const systemChart = chart($("system-chart"));
const energyChart = chart($("energy-chart"));
const panelChart = chart($("panel-chart"));
let timezone = "UTC";
let currentSystem;
let lastRange;
let requestNumber = 0;
let panelRequest = 0;
const selected = () => [...$("panels").querySelectorAll("input:checked")].map(node => node.value);
const values = {"1h": 3600000, "24h": 86400000, "7d": 7 * 86400000, "30d": 30 * 86400000};

function range() {
  const type = $("range").value;
  const now = Date.now();
  if (type === "today") return {day: dateAtSite(now, timezone)};
  if (type === "day" && $("date").value) return {day: $("date").value};
  if (type === "custom") {
    if (!$("start").value || !$("end").value) throw new Error("Choose a custom start and end time");
    return {start: $("start").value, end: $("end").value};
  }
  if (!values[type]) throw new Error("Choose a site calendar day");
  return {start: new Date(now - values[type]).toISOString(), end: new Date(now).toISOString()};
}

function updateControls() {
  $("calendar").hidden = $("range").value !== "day";
  document.querySelectorAll(".custom").forEach(control => { control.hidden = $("range").value !== "custom"; });
}

function energyChoice(energy) {
  if (energy.counter.kwh != null) return [energy.counter, "Production meter counter"];
  if (energy.integrated.kwh != null && !energy.array) return [energy.integrated, "Integrated AC power"];
  if (energy.array?.kwh != null) return [energy.array, "Full-array integrated AC power"];
  return [energy.integrated, "Integrated production meter power"];
}

function coverage(seconds, duration) {
  return format(100 * (seconds || 0) / Math.max(1, duration), 1) + "%";
}

function dateGroup(day, grouping) {
  if (grouping === "month") return day.slice(0, 7);
  if (grouping !== "week") return day;
  const date = new Date(day + "T00:00:00Z");
  date.setUTCDate(date.getUTCDate() - (date.getUTCDay() + 6) % 7);
  return date.toISOString().slice(0, 10);
}

function renderEnergy() {
  if (!currentSystem) return;
  const period = $("period").value;
  const series = [
    {label: "Meter counter", color: colors[1], key: "counter"},
    {label: "Meter power", color: colors[2], key: "integrated"},
    {label: "Full array", color: colors[0], key: "array"},
  ];
  const groups = new Map();
  const start = dateAtSite(Date.parse(currentSystem.start), timezone);
  const end = dateAtSite(Date.parse(currentSystem.end) - 1, timezone);
  for (let day = start; day <= end;) {
    const group = dateGroup(day, period);
    if (!groups.has(group)) groups.set(group, {});
    const item = groups.get(group);
    for (const {key} of series) {
      const reading = currentSystem.energy[key].daily[day];
      if (!reading) continue;
      const value = item[key] || {kwh: 0, covered_seconds: 0};
      value.kwh += reading.kwh;
      value.covered_seconds += reading.covered_seconds;
      item[key] = value;
    }
    day = new Date(Date.parse(day + "T00:00:00Z") + 86400000).toISOString().slice(0, 10);
  }
  const entries = [...groups.entries()];
  for (const line of series) {
    line.points = entries.map(([, item], t) => {
      const value = item[line.key]?.kwh;
      return {t, avg: value, min: value, max: value};
    });
  }
  const labels = entries.map(([key]) => period === "month" ? key : key.slice(5));
  $("energy-title").textContent = {day: "Daily", week: "Weekly", month: "Monthly"}[period] + " production energy";
  $("energy-note").textContent = "Totals include covered measurement intervals only.";
  energyChart({series, unit: "kWh", labels, start: -.5, end: labels.length - .5, zone: timezone});
  legend($("energy-legend"), series);
  $("energy-rows").replaceChildren(...entries.map(([key, item]) => {
    const row = element("tr");
    const seconds = item.counter?.covered_seconds;
    for (const value of [key, ...series.map(line => format(item[line.key]?.kwh, 3)),
      seconds == null ? "—" : format(seconds / 3600, 2) + " h"]) row.append(element("td", value));
    return row;
  }));
}

function renderSystem(system) {
  currentSystem = system;
  const msStart = Date.parse(system.start);
  const msEnd = Date.parse(system.end);
  const [energy, method] = energyChoice(system.energy);
  const polls = system.counts;
  $("range-label").textContent = timestamp(system.start, timezone) + " to " + timestamp(system.end, timezone) + " · " + timezone;
  $("summary").replaceChildren(
    stat("Production energy", format(energy.kwh, 3) + " kWh", method, true),
    stat("Energy interval coverage", coverage(energy.covered_seconds, (msEnd - msStart) / 1000), "Share of selected time"),
    stat("Complete inverter polls", format(polls.complete_polls, 0), format(polls.partial_polls, 0) + " partial or unconfirmed"),
    stat("Collection failures", format(polls.failed_polls, 0), format(polls.successful_polls, 0) + " successful polls"),
  );
  const series = [
    {label: "Inverter sum", color: colors[0], points: system.series.inverters},
    {label: "Production meter", color: colors[1], points: system.series.meter},
    {label: "Partial inverter sum", color: colors[2], points: system.series.partial, dashed: true},
  ];
  const differences = system.series.difference;
  const n = differences.reduce((total, point) => total + point.n, 0);
  const difference = n ? differences.reduce((total, item) => total + item.avg * item.n, 0) / n : null;
  $("system-note").textContent = format(system.resolution_seconds, 0) + " s buckets · Average meter − array " +
    format(difference) + " W · Red ticks mark gaps";
  systemChart({series, start: msStart, end: msEnd, zone: timezone, unit: "W", gapSeconds: system.energy_gap_seconds});
  legend($("system-legend"), series);
  renderEnergy();
}

async function loadPanels() {
  if (!lastRange) return;
  const seq = ++panelRequest;
  const ids = selected();
  const metric = $("metric").value;
  const result = await get("/api/v1/history/inverters", {...lastRange, ids: ids.join(","), metric});
  if (seq !== panelRequest) return;
  const series = result.series.map((line, index) => ({...line, color: colors[index]}));
  panelChart({series, start: Date.parse(result.start), end: Date.parse(result.end), zone: timezone,
    unit: result.unit, gapSeconds: result.energy_gap_seconds});
  legend($("panel-legend"), series);
  $("panel-rows").replaceChildren(...result.panels.map(panel => {
    const [energy] = energyChoice(panel.energy);
    const row = element("tr");
    for (const value of ["Panel " + panel.display_index, format(panel.mean_w), format(panel.peak_w),
      format(energy.kwh, 3), coverage(energy.covered_seconds, (Date.parse(result.end) - Date.parse(result.start)) / 1000),
      format(panel.observations, 0)]) row.append(element("td", value));
    return row;
  }));
  $("panel-csv").hidden = !ids.length;
  $("panel-csv").href = "/api/v1/history/export?" + new URLSearchParams({...lastRange, ids: ids.join(",")});
}

async function load() {
  const seq = ++requestNumber;
  const period = range();
  $("refresh-status").textContent = "Reading SQLite…";
  const system = await get("/api/v1/history/system", period);
  if (seq !== requestNumber) return;
  showError();
  lastRange = period;
  $("system-csv").href = "/api/v1/history/export?" + new URLSearchParams(period);
  renderSystem(system);
  await loadPanels();
  if (seq === requestNumber) $("refresh-status").textContent = "Updated " + timestamp(Date.now(), timezone);
}

function fail(error) {
  showError(error);
  $("refresh-status").textContent = "";
}

async function main() {
  const inventory = await get("/api/v1/devices");
  timezone = inventory.timezone;
  const requested = new URLSearchParams(location.search).get("panel");
  $("date").value = dateAtSite(Date.now(), timezone);
  $("panels").replaceChildren(...inventory.devices.filter(item => item.kind === "inverter").map((device, index) => {
    const label = element("label");
    const input = element("input");
    input.type = "checkbox";
    input.value = device.id;
    input.checked = requested ? requested === String(device.id) : index < 2;
    label.append(input, document.createTextNode("Panel " + device.display_index));
    return label;
  }));
  $("range").addEventListener("change", updateControls);
  $("period").addEventListener("change", renderEnergy);
  $("metric").addEventListener("change", () => loadPanels().catch(fail));
  $("panels").addEventListener("change", event => {
    if (selected().length > 8) {
      event.target.checked = false;
      fail(new Error("Choose up to eight panels"));
      return;
    }
    showError();
    loadPanels().catch(fail);
  });
  $("range-form").addEventListener("submit", event => { event.preventDefault(); load().catch(fail); });
  await load();
  setInterval(() => {
    if (document.visibilityState === "visible" && values[$("range").value]) load().catch(fail);
  }, Math.max(60, inventory.poll_interval_seconds) * 1000);
}

main().catch(fail);
