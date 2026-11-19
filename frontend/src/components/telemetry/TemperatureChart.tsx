import { useMemo, useRef, useState, type PointerEvent } from "react";

import { formatTemperature, formatTime } from "../../lib/format";
import type { Reading, Thresholds } from "../../lib/types";
import { STATUS_STYLE } from "./StatusBadge";

/** Single series, so no legend box: the section title names it. Teal passed the palette validator. */
const LINE_COLOR = "#0d9488";
const WIDTH = 720;
const HEIGHT = 260;
const PAD = { top: 16, right: 16, bottom: 28, left: 44 };
const GAP_MS = 3 * 60_000;

function niceTicks(min: number, max: number, count: number): number[] {
  const step = Math.max(0.5, Math.ceil(((max - min) / count) * 2) / 2);
  const start = Math.floor(min / step) * step;
  const ticks = [];
  for (let value = start; value <= max + 1e-9; value += step) ticks.push(Number(value.toFixed(2)));
  return ticks;
}

export default function TemperatureChart({ readings, thresholds }: { readings: Reading[]; thresholds?: Thresholds }) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [hover, setHover] = useState<number | null>(null);

  const chart = useMemo(() => {
    const times = readings.map((r) => new Date(r.recorded_at).getTime());
    const values = readings.map((r) => r.temperature_c);
    // The Normal band (D9) is always kept in view, so readings are seen against the thresholds.
    const lo = Math.min(...values, ...(thresholds ? [thresholds.normal_min_c] : [])) - 1;
    const hi = Math.max(...values, ...(thresholds ? [thresholds.normal_max_c] : [])) + 1;
    const t0 = times[0];
    const t1 = times[times.length - 1] === t0 ? t0 + 60_000 : times[times.length - 1];
    const x = (t: number) => PAD.left + ((t - t0) / (t1 - t0)) * (WIDTH - PAD.left - PAD.right);
    const y = (v: number) => PAD.top + ((hi - v) / (hi - lo)) * (HEIGHT - PAD.top - PAD.bottom);
    const points = readings.map((r, i) => ({ x: x(times[i]), y: y(r.temperature_c), reading: r }));
    // Ticks evenly spaced in time (not by reading index), with seconds when the span is short.
    const withSeconds = t1 - t0 < 10 * 60_000;
    const label = new Intl.DateTimeFormat("vi-VN", { hour: "2-digit", minute: "2-digit", ...(withSeconds ? { second: "2-digit" } : {}) });
    const xTicks = Array.from({ length: 5 }, (_, i) => {
      const t = t0 + ((t1 - t0) * i) / 4;
      const anchor: "start" | "middle" | "end" = i === 0 ? "start" : i === 4 ? "end" : "middle";
      return { x: x(t), text: label.format(new Date(t)), anchor };
    });
    const limits = thresholds && {
      band: { top: y(thresholds.normal_max_c), bottom: y(thresholds.normal_min_c) },
      critical: [
        { value: thresholds.warning_max_c, text: `Critical > ${thresholds.warning_max_c.toLocaleString("vi-VN")}°`, above: true },
        { value: thresholds.warning_min_c, text: `Critical < ${thresholds.warning_min_c.toLocaleString("vi-VN")}°`, above: false },
      ].filter((line) => line.value >= lo && line.value <= hi).map((line) => ({ ...line, y: y(line.value) })),
      normalText: `Normal ${thresholds.normal_min_c.toLocaleString("vi-VN")}–${thresholds.normal_max_c.toLocaleString("vi-VN")}°`,
    };
    return { points, yTicks: niceTicks(lo, hi, 4).filter((v) => v >= lo && v <= hi), y, xTicks, limits };
  }, [readings, thresholds]);

  if (readings.length === 0) return null;

  function onMove(event: PointerEvent<SVGSVGElement>) {
    const box = svgRef.current!.getBoundingClientRect();
    const px = ((event.clientX - box.left) / box.width) * WIDTH;
    let nearest = 0;
    chart.points.forEach((p, i) => { if (Math.abs(p.x - px) < Math.abs(chart.points[nearest].x - px)) nearest = i; });
    setHover(nearest);
  }

  const active = hover === null ? null : chart.points[hover];
  // Break the line across gaps longer than 3 minutes (BRULE06 "No Data"), so missing data is not drawn as continuous.
  const gapBefore = (i: number) =>
    i === 0 || new Date(chart.points[i].reading.recorded_at).getTime() - new Date(chart.points[i - 1].reading.recorded_at).getTime() > GAP_MS;
  const path = chart.points.map((p, i) => `${gapBefore(i) ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
  const last = chart.points[chart.points.length - 1];
  // A reading with no segment on either side (isolated by gaps) would draw nothing: give it a small dot,
  // so every received reading is visible on the chart.
  const isolated = chart.points.filter((p, i) => gapBefore(i) && (i === chart.points.length - 1 || gapBefore(i + 1)));

  return (
    <div className="relative">
      <svg
        ref={svgRef}
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        className="h-auto w-full touch-none select-none"
        role="img"
        aria-label={`Biểu đồ nhiệt độ ${readings.length} bản ghi, mới nhất ${formatTemperature(last.reading.temperature_c)}`}
        onPointerMove={onMove}
        onPointerLeave={() => setHover(null)}
      >
        {chart.yTicks.map((value) => (
          <g key={value}>
            <line x1={PAD.left} x2={WIDTH - PAD.right} y1={chart.y(value)} y2={chart.y(value)} stroke="#e2e8f0" strokeWidth="1" />
            <text x={PAD.left - 8} y={chart.y(value) + 4} textAnchor="end" className="fill-slate-500 text-[11px]">{value.toLocaleString("vi-VN")}°</text>
          </g>
        ))}
        {chart.limits && (
          <g>
            <rect x={PAD.left} width={WIDTH - PAD.left - PAD.right} y={chart.limits.band.top}
              height={chart.limits.band.bottom - chart.limits.band.top} fill={STATUS_STYLE.Normal.mark} opacity="0.08" />
            <text x={PAD.left + 6} y={chart.limits.band.top + 13} className="fill-slate-500 text-[11px]">{chart.limits.normalText}</text>
            {chart.limits.critical.map((line) => (
              <g key={line.value}>
                <line x1={PAD.left} x2={WIDTH - PAD.right} y1={line.y} y2={line.y} stroke={STATUS_STYLE.Critical.mark} strokeWidth="1" strokeDasharray="4 4" />
                <text x={WIDTH - PAD.right - 4} y={line.above ? line.y - 5 : line.y + 13} textAnchor="end" className="fill-slate-500 text-[11px]">{line.text}</text>
              </g>
            ))}
          </g>
        )}
        {chart.xTicks.map((tick) => (
          <text key={tick.x} x={tick.x} y={HEIGHT - 8} textAnchor={tick.anchor} className="fill-slate-500 text-[11px]">
            {tick.text}
          </text>
        ))}
        <path d={path} fill="none" stroke={LINE_COLOR} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
        {isolated.map((p) => (
          <circle key={`iso-${p.reading.recorded_at}`} data-isolated="true" cx={p.x} cy={p.y} r="2.5" fill={LINE_COLOR} />
        ))}
        {/* Readings outside Normal get a status-coloured dot; the tooltip and the table name the status. */}
        {chart.points.filter((p) => p.reading.status && p.reading.status !== "Normal").map((p) => (
          <circle key={p.reading.recorded_at} cx={p.x} cy={p.y} r="3.5" fill={STATUS_STYLE[p.reading.status!].mark} stroke="#fff" strokeWidth="1.5" />
        ))}
        <circle cx={last.x} cy={last.y} r="4" fill={LINE_COLOR} stroke="#fff" strokeWidth="2" />
        {active && (
          <g>
            <line x1={active.x} x2={active.x} y1={PAD.top} y2={HEIGHT - PAD.bottom} stroke="#94a3b8" strokeWidth="1" strokeDasharray="3 3" />
            <circle cx={active.x} cy={active.y} r="5" fill={LINE_COLOR} stroke="#fff" strokeWidth="2" />
          </g>
        )}
      </svg>
      {active && (
        <div
          className="pointer-events-none absolute -translate-x-1/2 rounded-lg bg-navy-900 px-3 py-2 text-xs text-white shadow-lg"
          style={{ left: `${(active.x / WIDTH) * 100}%`, top: 0 }}
        >
          <p className="font-semibold">{formatTemperature(active.reading.temperature_c)}</p>
          <p className="text-slate-300">{formatTime(active.reading.recorded_at)}</p>
          {active.reading.status && (
            <p className="mt-0.5 font-medium">
              <span aria-hidden="true" style={{ color: STATUS_STYLE[active.reading.status].mark }}>{STATUS_STYLE[active.reading.status].icon} </span>
              {active.reading.status}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
