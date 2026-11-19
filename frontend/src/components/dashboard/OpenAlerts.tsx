import { Link } from "react-router-dom";

import { formatTemperature, formatTime, formatTimestamp } from "../../lib/format";
import type { AlertStatus, DashboardAlert } from "../../lib/types";
import { AlertKindBadge, NoDataNote } from "../alerts/NoData";
import { IconTile } from "../Icon";

/** Handling status shown apart from the temperature colours (same look as the alerts page). */
const HANDLING: Record<AlertStatus, { icon: string; style: string }> = {
  "Mới": { icon: "●", style: "bg-sky-100 text-sky-900 ring-sky-600/30" },
  "Đã xác nhận": { icon: "◐", style: "bg-indigo-50 text-indigo-900 ring-indigo-500/30" },
  "Đã xử lý": { icon: "✓", style: "bg-slate-100 text-slate-700 ring-slate-400/40" },
};

function AlertItem({ alert }: { alert: DashboardAlert }) {
  const handling = HANDLING[alert.status];
  return (
    <li className="space-y-1 border-t border-slate-200 px-4 py-3 first:border-t-0">
      <div className="flex flex-wrap items-center gap-2">
        <AlertKindBadge type={alert.alert_type} level={alert.level} />
        <span className="font-semibold text-slate-900">{alert.alert_code}</span>
        <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold ring-1 ring-inset ${handling.style}`}>
          <span aria-hidden="true">{handling.icon}</span>{alert.status}
        </span>
        <span className="text-sm text-slate-600">{alert.vehicle_code} · {alert.trip_code}</span>
        {alert.related_alert_code && <span className="text-xs text-slate-500">Nâng mức từ {alert.related_alert_code}</span>}
      </div>
      <p className="text-sm text-slate-700">
        {alert.temperature_c !== null && <>Nhiệt độ <strong className="font-semibold tabular-nums">{formatTemperature(alert.temperature_c)}</strong></>}
        {alert.reading_recorded_at && <>{alert.no_data ? "Bản ghi cuối" : ""} lúc {formatTime(alert.reading_recorded_at)}</>} · phát sinh {formatTimestamp(alert.raised_at)}
      </p>
      {alert.no_data && <NoDataNote period={alert.no_data} compact />}
      {alert.overdue && (
        <p className="text-sm font-medium text-red-800">■ Critical quá hạn xác nhận 10 phút{alert.escalated_at ? ` · đã báo Quản lý vận hành lúc ${formatTime(alert.escalated_at)}` : ""}</p>
      )}
      {!alert.overdue && alert.level === "Critical" && alert.status === "Mới" && alert.acknowledge_deadline && (
        <p className="text-sm text-slate-700">Hạn xác nhận {formatTime(alert.acknowledge_deadline)}</p>
      )}
      {alert.recomputed_at && !alert.event_matches && (
        <p className="rounded-lg bg-amber-50 px-3 py-1.5 text-xs text-amber-900">
          ▲ Căn cứ đã thay đổi do lịch sử nhiệt độ được tính lại lúc {formatTime(alert.recomputed_at)} (bản ghi đến trễ).
        </p>
      )}
    </li>
  );
}

export default function OpenAlerts({ alerts, tripCode, otherShifts, onClear }: {
  alerts: DashboardAlert[]; tripCode: string | null; otherShifts: number; onClear: () => void;
}) {
  const shown = tripCode ? alerts.filter((a) => a.trip_code === tripCode) : alerts;
  return (
    <section aria-labelledby="open-alerts-title" className="overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-slate-200">
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
        <h2 id="open-alerts-title" className="flex items-center gap-3 text-base font-semibold text-slate-900"><IconTile name="bell" size="sm" />
          Cảnh báo đang mở {tripCode ? `của chuyến ${tripCode}` : "của ca"} ({shown.length})
        </h2>
        <span className="flex items-center gap-3 text-sm">
          {tripCode && <button type="button" onClick={onClear} className="font-medium text-teal-700 hover:underline">Xem tất cả chuyến</button>}
          <Link to="/canh-bao-nhiet-do" className="font-medium text-teal-700 hover:underline">Mở trang Cảnh báo nhiệt độ</Link>
        </span>
      </div>
      {shown.length === 0 ? (
        <p className="border-t border-slate-200 px-4 py-4 text-sm text-slate-500">
          {tripCode ? "Chuyến này không có cảnh báo đang mở." : "Không có cảnh báo đang mở trong ca này."}
        </p>
      ) : (
        <ul className="border-t border-slate-200">{shown.map((alert) => <AlertItem key={alert.alert_code} alert={alert} />)}</ul>
      )}
      {otherShifts > 0 && (
        <p className="border-t border-slate-200 bg-slate-50 px-4 py-2.5 text-xs text-slate-600">
          Có {otherShifts} cảnh báo đang mở thuộc ca khác (không tính trong số liệu của ca này) –{" "}
          <Link to="/canh-bao-nhiet-do" className="font-medium text-teal-700 hover:underline">xem tại trang Cảnh báo nhiệt độ</Link>.
        </p>
      )}
    </section>
  );
}
