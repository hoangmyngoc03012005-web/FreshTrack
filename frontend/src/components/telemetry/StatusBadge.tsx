import type { TemperatureStatus } from "../../lib/types";

/**
 * FR10 status shown with colour, a shape and the status name together (NFR05: never colour alone).
 * Status colours are reserved for status and not reused for chart series.
 */
export const STATUS_STYLE: Record<TemperatureStatus, { icon: string; badge: string; mark: string; hint: string }> = {
  Normal: { icon: "●", badge: "bg-emerald-50 text-emerald-800 ring-emerald-600/30", mark: "#0ca30c", hint: "Trong ngưỡng bảo quản" },
  Warning: { icon: "▲", badge: "bg-amber-50 text-amber-900 ring-amber-500/40", mark: "#fab219", hint: "Lệch ngưỡng bảo quản" },
  Critical: { icon: "■", badge: "bg-red-50 text-red-800 ring-red-600/30", mark: "#d03b3b", hint: "Vượt ngưỡng nghiêm trọng hoặc Warning kéo dài" },
  "No Data": { icon: "○", badge: "bg-slate-100 text-slate-700 ring-slate-400/40", mark: "#64748b", hint: "Không có dữ liệu" },
};

export default function StatusBadge({ status, size = "sm" }: { status: TemperatureStatus | null; size?: "sm" | "lg" }) {
  const sizing = size === "lg" ? "px-3 py-1 text-sm" : "px-2 py-0.5 text-xs";
  if (!status) {
    return <span className={`inline-flex items-center rounded-full bg-slate-100 font-medium text-slate-600 ring-1 ring-inset ring-slate-300 ${sizing}`}>Chưa có dữ liệu</span>;
  }
  const style = STATUS_STYLE[status];
  return (
    <span title={style.hint} className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full font-semibold ring-1 ring-inset ${style.badge} ${sizing}`}>
      <span aria-hidden="true" style={{ color: style.mark }}>{style.icon}</span>
      {status}
    </span>
  );
}
