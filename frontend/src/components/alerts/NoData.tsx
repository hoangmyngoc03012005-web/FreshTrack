import { formatTime } from "../../lib/format";
import type { NoDataInfo, TemperatureStatus } from "../../lib/types";
import StatusBadge, { STATUS_STYLE } from "../telemetry/StatusBadge";

export const CONNECTION_LOST = "Mất kết nối";

/** Alert kind: the level for temperature alerts, a "Mất kết nối" label (FR12) otherwise. Never colour alone (NFR05). */
export function AlertKindBadge({ type, level }: { type: string; level: "Warning" | "Critical" | null }) {
  if (level) return <StatusBadge status={level} />;
  const style = STATUS_STYLE["No Data"];
  return (
    <span title="Không nhận được bản ghi nhiệt độ hợp lệ trong ít nhất 3 phút (BRULE06)"
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold ring-1 ring-inset ${style.badge}`}>
      <span aria-hidden="true" style={{ color: style.mark }}>{style.icon}</span>
      {type === CONNECTION_LOST ? CONNECTION_LOST : type}
    </span>
  );
}

/**
 * One No Data period (FR12): when it started, and the two recovery points kept apart
 * (data received again vs. current data again).
 */
export function NoDataNote({ period, compact = false }: { period: NoDataInfo; compact?: boolean }) {
  const lines: string[] = [];
  if (period.ended_at) {
    lines.push(`Có dữ liệu mới trở lại lúc ${formatTime(period.ended_at)} (bản ghi đo lúc ${formatTime(period.recovered_reading_at!)})`);
  } else if (period.transport_resumed_at) {
    lines.push(`Đã nhận lại dữ liệu gửi bù từ ${formatTime(period.transport_resumed_at)}, nhưng chưa có bản ghi mới (đo trong vòng 3 phút)`);
  }
  if (period.gap_filled) lines.push("Khoảng trống đã được gửi bù đủ dữ liệu");
  return (
    <div className={compact ? "text-xs text-slate-600" : "rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-700"}>
      <p>
        No Data từ {formatTime(period.started_at)} · bản ghi cuối đo lúc {formatTime(period.last_reading_at)}
      </p>
      {lines.map((line) => <p key={line}>{line}</p>)}
    </div>
  );
}

/** Current status of a trip: "No Data" while a No Data period is open, else its latest reading's status. */
export function currentStatus(current: TemperatureStatus | null | undefined, latest: TemperatureStatus | null | undefined) {
  return current ?? latest ?? null;
}
