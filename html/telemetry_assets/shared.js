export const $ = id => document.getElementById(id);
export const colors = ["#087d77", "#cc770d", "#375a9f", "#98588c", "#b14b46", "#5e7739", "#597e92", "#72628a"];
export const format = (value, digits = 1) => value == null ? "—" : new Intl.NumberFormat(undefined, {
  maximumFractionDigits: digits,
}).format(value);

export function element(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

export function stat(label, value, detail, highlight = false) {
  const node = element("article", "", "stat card");
  node.append(element("p", label), element("strong", value, highlight ? "accent" : ""), element("p", detail));
  return node;
}

export function showError(error) {
  $("error").hidden = !error;
  $("error").textContent = error?.message || "";
}

export async function get(path, params) {
  const reply = await fetch(path + (params ? "?" + new URLSearchParams(params) : ""), {cache: "no-store"});
  const result = await reply.json();
  if (!reply.ok) throw new Error(result.error || "Unable to load telemetry");
  return result;
}

export function legend(node, series) {
  node.replaceChildren(...series.map(line => {
    const item = element("span");
    const key = element("i");
    key.style.background = line.color;
    item.append(key, document.createTextNode(line.label));
    return item;
  }));
}

function localTime(stamp, zone, long) {
  return new Intl.DateTimeFormat(undefined, {
    timeZone: zone, ...(long ? {month: "short", day: "numeric"} : {}),
    hour: "2-digit", minute: "2-digit",
  }).format(stamp);
}

export function dateAtSite(stamp, zone) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(stamp);
  const values = Object.fromEntries(parts.map(part => [part.type, part.value]));
  return [values.year, values.month, values.day].join("-");
}

export function timestamp(stamp, zone) {
  return stamp == null ? "—" : localTime(new Date(stamp), zone, true);
}

export function chart(canvas) {
  let settings;
  let hovered = null;
  const ctx = canvas.getContext("2d");
  const draw = () => {
    if (!settings) return;
    const {series, start, end, unit, zone, gapSeconds, labels, gaps = []} = settings;
    const {width, height} = canvas.getBoundingClientRect();
    if (!width || !height) return;
    const pixel = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * pixel);
    canvas.height = Math.round(height * pixel);
    ctx.setTransform(pixel, 0, 0, pixel, 0, 0);
    const left = 48, right = width - 10, top = 20, bottom = height - 28;
    const points = series.flatMap(({points}) => points.filter(p => p.avg != null));
    const low = points.length ? Math.min(0, ...points.map(p => p.min)) : 0;
    const high = points.length ? Math.max(0, ...points.map(p => p.max)) : 1;
    const step = Math.pow(10, Math.floor(Math.log10((high - low || 1) / 4)));
    const increment = Math.ceil((high - low || 1) / 4 / step) * step;
    const yMin = Math.floor(low / increment) * increment;
    const yMax = Math.max(yMin + increment, Math.ceil(high / increment) * increment);
    const x = stamp => left + (Number(stamp) - start) / Math.max(1, end - start) * (right - left);
    const y = value => bottom - (value - yMin) / (yMax - yMin) * (bottom - top);
    const bands = gaps.map(gap => [Date.parse(gap.start), Date.parse(gap.end)]);
    ctx.fillStyle = "#f9ece6";
    for (const [from, to] of bands) {
      const begin = Math.max(start, from), finish = Math.min(end, to);
      if (finish > begin) ctx.fillRect(x(begin), top, x(finish) - x(begin), bottom - top);
    }
    ctx.font = "11px Segoe UI, sans-serif";
    ctx.fillStyle = "#536474";
    ctx.fillText(unit, 7, 12);
    ctx.textAlign = "right";
    for (let value = yMin; value <= yMax + increment / 10; value += increment) {
      const at = y(value);
      ctx.strokeStyle = "#e0e7e9";
      ctx.beginPath(); ctx.moveTo(left, at); ctx.lineTo(right, at); ctx.stroke();
      ctx.fillText(format(value, 2), left - 6, at + 4);
    }
    const ticks = width > 460 ? 5 : 3;
    ctx.textAlign = "center";
    if (labels) {
      const stride = Math.ceil(labels.length / ticks);
      for (let i = 0; i < labels.length; i += stride) ctx.fillText(labels[i], x(i), height - 8);
    } else {
      for (let i = 0; i < ticks; i++) {
        const fraction = (i + .5) / ticks;
        const stamp = start + fraction * (end - start);
        ctx.fillText(localTime(stamp, zone, end - start > 86400000), x(stamp), height - 8);
      }
    }
    if (!points.length) {
      ctx.fillText("No covered measurements in this range", (left + right) / 2, (top + bottom) / 2);
      return;
    }
    const barred = Array.isArray(labels);
    for (const [index, line] of series.entries()) {
      ctx.strokeStyle = ctx.fillStyle = line.color;
      ctx.lineWidth = 1.8;
      let previous = null;
      for (const point of line.points) {
        if (!barred && (point.flags?.collection_failure || point.flags?.missing)) {
          ctx.fillStyle = "#ac5036";
          ctx.fillRect(x(Date.parse(point.t)), top, 2, 5);
          ctx.fillStyle = line.color;
        }
        if (point.avg == null) {
          if (point.flags?.missing || point.flags?.collection_failure) previous = null;
          continue;
        }
        if (barred) {
          const group = Math.min(45, (right - left) / Math.max(1, labels.length) * .75);
          const bar = group / series.length;
          const value = y(point.avg);
          ctx.fillRect(x(point.t) - group / 2 + bar * index, Math.min(value, y(0)), Math.max(1, bar - 1),
            Math.max(1, Math.abs(y(0) - value)));
          continue;
        }
        const head = Date.parse(point.first || point.t);
        const tail = Date.parse(point.last || point.t);
        const location = (head + tail) / 2;
        const at = x(location);
        ctx.globalAlpha = .35;
        if (point.min !== point.max) {
          ctx.beginPath(); ctx.moveTo(at, y(point.min)); ctx.lineTo(at, y(point.max)); ctx.stroke();
        }
        ctx.globalAlpha = 1;
        const crossedGap = previous && bands.some(([from, to]) => from < head && to > previous.tail);
        if (previous && !crossedGap && head - previous.tail <= gapSeconds * 1000) {
          ctx.setLineDash(line.dashed ? [4, 4] : []);
          ctx.beginPath(); ctx.moveTo(x(previous.location), y(previous.value)); ctx.lineTo(at, y(point.avg)); ctx.stroke();
          ctx.setLineDash([]);
        } else {
          ctx.beginPath(); ctx.arc(at, y(point.avg), 2.3, 0, Math.PI * 2); ctx.fill();
        }
        previous = {tail, location, value: point.avg};
      }
    }
    if (hovered != null && hovered >= left && hovered <= right) {
      const sought = start + (hovered - left) / (right - left) * (end - start);
      const values = series.map(line => {
        const theirPoints = line.points.filter(point => point.avg != null);
        const stamp = point => barred ? point.t : Date.parse(point.first || point.t);
        const closest = theirPoints.reduce((best, point) =>
          best == null || Math.abs(stamp(point) - sought) < Math.abs(stamp(best) - sought) ? point : best, null);
        if (!closest || Math.abs(stamp(closest) - sought) > (barred ? .5 : gapSeconds * 1000)) return null;
        return line.label + "  " + format(closest.avg) + " " + unit;
      }).filter(Boolean);
      if (values.length) {
        ctx.textAlign = "left";
        const box = Math.max(...values.map(item => ctx.measureText(item).width)) + 16;
        const position = Math.min(hovered + 8, width - box - 3);
        ctx.fillStyle = "#142637";
        ctx.fillRect(position, top, box, values.length * 15 + 10);
        ctx.fillStyle = "#fff";
        values.forEach((value, i) => ctx.fillText(value, position + 8, top + 15 + i * 15));
      }
    }
  };
  new ResizeObserver(draw).observe(canvas);
  canvas.addEventListener("pointermove", event => { hovered = event.offsetX; draw(); });
  canvas.addEventListener("pointerleave", () => { hovered = null; draw(); });
  return value => { settings = value; draw(); };
}
