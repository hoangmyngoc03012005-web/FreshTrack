import type { Kpi } from "../../lib/types";

/** Validated categorical pair (dataviz validator, light surface): orange = baseline, teal = CVRP. */
export const BASELINE_COLOR = "#eb6834";
export const CVRP_COLOR = "#0d9488";

const pct = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

function StatusBadge({ met }: { met: boolean }) {
  return met ? (
    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-1 text-xs font-semibold text-emerald-800">
      <span aria-hidden="true">✓</span> Đạt
    </span>
  ) : (
    <span className="inline-flex items-center gap-1 rounded-full bg-red-100 px-2.5 py-1 text-xs font-semibold text-red-800">
      <span aria-hidden="true">✕</span> Không đạt
    </span>
  );
}

function Bar({ label, value, max, color, text }: { label: string; value: number; max: number; color: string; text: string }) {
  const width = max > 0 ? (value / max) * 100 : 0;
  return (
    <div className="grid grid-cols-[8.5rem_minmax(0,1fr)] items-center gap-3">
      <span className="text-sm text-slate-600">{label}</span>
      <div className="flex min-w-0 items-center gap-2" title={`${label}: ${text}`}>
        <div className="h-5 min-w-0 flex-1">
          <div className="h-full rounded-r-[4px]" style={{ width: `${width}%`, background: color }} />
        </div>
        <span className="w-24 shrink-0 text-right text-sm font-semibold tabular-nums text-slate-900">{text}</span>
      </div>
    </div>
  );
}

type Props = { title: string; kpi: Kpi; format: (value: number) => string; meaning: string };

export default function KpiCompare({ title, kpi, format, meaning }: Props) {
  const max = Math.max(kpi.baseline, kpi.optimised);
  const better = kpi.reduction_pct >= 0;
  return (
    <section className="rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold text-slate-900">{title}</h3>
          <p className="mt-0.5 text-xs text-slate-500">{meaning}</p>
        </div>
        <StatusBadge met={kpi.met} />
      </div>
      <p className="mt-4 text-3xl font-semibold tabular-nums text-slate-900">
        {better ? "Giảm" : "Tăng"} {pct.format(Math.abs(kpi.reduction_pct))}%
      </p>
      <p className="text-sm text-slate-500">Mục tiêu giảm ≥ {kpi.target_pct}% so với baseline</p>
      <div className="mt-5 space-y-2" role="img" aria-label={`${title}: baseline ${format(kpi.baseline)}, phương án tối ưu ${format(kpi.optimised)}`}>
        <Bar label="Baseline" value={kpi.baseline} max={max} color={BASELINE_COLOR} text={format(kpi.baseline)} />
        <Bar label="Phương án tối ưu" value={kpi.optimised} max={max} color={CVRP_COLOR} text={format(kpi.optimised)} />
      </div>
    </section>
  );
}
