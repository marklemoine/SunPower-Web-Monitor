import {$, element, format, get, showError, stat, timestamp} from "./shared.js";

let loading = false;
const watts = value => value == null ? "—" : format(value / 1000, 3) + " kW";
const volts = value => value == null ? "—" : format(value) + " V";

function attributes(node, pairs) {
  for (const [label, value] of pairs) node.append(element("dt", label), element("dd", value ?? "—"));
}

function render(data) {
  const {production, status, panels, meters} = data;
  const zone = status.timezone || "UTC";
  const meter = meters.find(m => m.device.id === production.meter_device_id);
  const ct = meters.find(m => m.device.device_type === "PVS5-METER-C");
  const last = status.last_success?.collected_at_utc;
  const health = {collecting: "Collector active", overdue: "Collector overdue", waiting: "Waiting for first poll",
    "latest poll failed": "Latest poll failed"}[data.collector_health];
  $("collection").textContent = (last ? "Last successful collection " + timestamp(last, zone) : "Waiting for telemetry") +
    " · " + health +
    (status.last_poll?.error_category ? " (" + status.last_poll.error_category + ")" : "");
  const source = {production_meter: "Production meter", inverter_sum_fallback: "Full inverter sum fallback"}[production.source];
  $("power").replaceChildren(
    stat("Solar output", watts(production.watts), source || "No eligible complete source", true),
    stat("Lifetime solar", meter?.raw.lifetime_energy_kwh == null ? "—" : format(meter.raw.lifetime_energy_kwh, 2) + " kWh",
      meter?.freshness || "Production counter unavailable"),
    stat("Consumption CT", watts(ct?.raw.power_kw == null ? null : ct.raw.power_kw * 1000), ct?.device.subtype || "Unavailable"),
    stat("Net power", "—", "CT flow direction unverified"),
  );
  $("validation").replaceChildren(
    stat("Production meter", watts(production.meter_w), meter?.freshness || "Unavailable"),
    stat("Inverter sum", watts(production.inverter_w),
      production.valid_inverters + " of " + (production.expected_inverters ?? "unknown") + " eligible inverters"),
    stat("Reported inverter sum", watts(production.snapshot_inverter_w),
      production.snapshot_reporting_inverters + " in latest poll, including repeats"),
    stat("Meter − inverter sum", watts(production.difference_w), "Comparable complete readings"),
  );
  $("volts").replaceChildren(
    stat("Line to line", volts(ct?.raw.voltage_v ?? meter?.raw.voltage_v), "Reported meter voltage"),
    stat("L1", volts(ct?.raw.l1_voltage_v), "Consumption CT meter"),
    stat("L2", volts(ct?.raw.l2_voltage_v), "Consumption CT meter"),
  );
  $("factors").replaceChildren(...[[meter, "Production"], [ct, "Consumption CT"]].map(([source, label]) =>
    stat(label, source?.raw.power_factor == null ? "—" : format(source.raw.power_factor * 100) + "%", "Signed meter ratio")));
  const openPanels = new Set([...$("inverters").querySelectorAll("details[open]")].map(details => details.dataset.device));
  $("inverters").replaceChildren(...panels.map(panel => {
    const {raw, device} = panel;
    const node = element("article", "", "card inverter");
    const heading = element("h3");
    const link = element("a", device.name || "Panel " + device.display_index);
    link.href = "/solar_historical.html?panel=" + device.id;
    heading.append(link);
    const details = element("details");
    details.dataset.device = device.id;
    details.open = openPanels.has(String(device.id));
    const values = element("dl");
    attributes(values, [
      ["Serial", device.serial], ["Model", device.model], ["Raw AC", format(raw.ac_power_w) + " W"],
      ["Roof group", device.roof_group], ["Orientation", device.orientation],
      ["Rated power", device.rated_watts == null ? null : format(device.rated_watts) + " W"],
      ["Gateway AC value (kW)", panel.latest_payload_ac_kw],
      ["Device time", raw.source_timestamp_raw], ["Age", format(panel.measurement_age_seconds) + " s"],
      ["Accepted readings", String(panel.accepted_observations)], ["Suspected anomalies", String(panel.rejected_candidates)],
      ["Quality", Object.keys(panel.flags).join(", ") || "No flags"],
    ]);
    details.append(element("summary", "Raw reading and device details"), values);
    const state = raw.state_description || raw.device_state;
    node.append(heading);
    if (device.roof_group) node.append(element("p", device.roof_group));
    node.append(element("strong", format(panel.processed_w) + " W"),
      element("p", panel.freshness, panel.eligible ? "" : "fault"),
      element("p", "AC " + volts(raw.ac_voltage_v) + " · DC " + volts(raw.dc_voltage_v) + " / " + format(raw.dc_current_a) + " A"),
      element("p", "Heat sink " + format(raw.heatsink_temp_c) + " °C"),
      element("p", state || "State unavailable", state && /fault|error|offline/i.test(state) ? "fault" : ""), details);
    return node;
  }));
  $("details").replaceChildren();
  attributes($("details"), [
    ["Site timezone", zone],
    ["Gateway model", data.gateway.model], ["Firmware", data.gateway.firmware],
    ["Hardware", data.gateway.HWVER], ["Gateway state", data.gateway.STATEDESCR || data.gateway.STATE],
    ["Gateway memory", data.gateway.dl_mem_used], ["Panel network ID", data.gateway.panid],
    ["Reporting devices", status.last_success ? String(status.last_success.device_count) : null],
    ["Freshness policy", data.freshness_seconds == null ? "New observation in the latest poll" : data.freshness_seconds + " s device age limit"],
    ["Smoothing", data.smoothing.samples === 1 ? "Latest normalized reading" : "Up to " + data.smoothing.samples + " observations"],
    ["Outlier filter", data.smoothing.outlier_w == null ? "Disabled" : data.smoothing.outlier_w + " W configured threshold"],
  ]);
}

async function refresh() {
  if (loading) return;
  loading = true;
  try { render(await get("/api/v1/realtime")); showError(); }
  catch (error) { showError(error); }
  finally { loading = false; }
}

$("refresh").addEventListener("click", refresh);
refresh();
setInterval(() => { if (document.visibilityState === "visible") refresh(); }, 20000);
