import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { AlertKindBadge, NoDataNote } from "../components/alerts/NoData";
import ResolveDialog from "../components/alerts/ResolveDialog";
import StatusBadge from "../components/telemetry/StatusBadge";
import { api, ApiError } from "../lib/api";
import { canProcessAlerts, receivesEscalations } from "../lib/alerts";
import { formatTemperature, formatTime, formatTimestamp, personName } from "../lib/format";
import { useSession } from "../lib/session";
import type { Alert, AlertStatus } from "../lib/types";
import Icon, { IconTile, PageHeading } from "../components/Icon";

const REFRESH_MS = 5000;

/** Handling status (Mới -> Đã xác nhận -> Đã xử lý), styled apart from the temperature colours. */
const HANDLING: Record<AlertStatus, { icon: string; style: string }> = {
  "Mới": { icon: "●", style: "bg-sky-100 text-sky-900 ring-sky-600/30" },
  "Đã xác nhận": { icon: "◐", style: "bg-indigo-50 text-indigo-900 ring-indigo-500/30" },
  "Đã xử lý": { icon: "✓", style: "bg-slate-100 text-slate-700 ring-slate-400/40" },
};

function HandlingBadge({ status }: { status: AlertStatus }) {
  const s = HANDLING[status];
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold ring-1 ring-inset ${s.style}`}>
      <span aria-hidden="true">{s.icon}</span>{status}
    </span>
  );
}

function remaining(deadline: string, now: number): string {
  const ms = Math.max(0, new Date(deadline).getTime() - now);
  const minutes = Math.floor(ms / 60000);
  const seconds = Math.floor((ms % 60000) / 1000);
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

/** Alerts of one abnormal period: a Critical alert is grouped with the Warning alert it escalated from. */
function groupByPeriod(alerts: Alert[]): Alert[][] {
  const byCode = new Map(alerts.map((a) => [a.alert_code, a]));
  const root = (a: Alert): string => {
    let current = a;
    while (current.related_alert_code && byCode.has(current.related_alert_code)) current = byCode.get(current.related_alert_code)!;
    return current.alert_code;
  };
  const groups = new Map<string, Alert[]>();
  for (const alert of alerts) groups.set(root(alert), [...(groups.get(root(alert)) ?? []), alert]);
  return [...groups.values()].map((g) => g.sort((a, b) => (a.reading_recorded_at ?? "").localeCompare(b.reading_recorded_at ?? "")));
}

function Deadline({ alert, now }: { alert: Alert; now: number }) {
  if (alert.level !== "Critical") return null;
  if (alert.status === "Mới" && alert.overdue) {
    return (
      <p className="text-sm font-medium text-red-800">
        ■ Quá hạn xác nhận 10 phút{alert.escalated_at ? ` · đã báo Quản lý vận hành lúc ${formatTime(alert.escalated_at)}` : " · đang báo Quản lý vận hành"}
      </p>
    );
  }
  if (alert.status === "Mới" && alert.acknowledge_deadline) {
    return <p className="text-sm text-slate-700">Hạn xác nhận {formatTime(alert.acknowledge_deadline)} (còn {remaining(alert.acknowledge_deadline, now)})</p>;
  }
  return alert.escalated_at ? <p className="text-sm text-slate-600">Đã báo quá hạn lúc {formatTime(alert.escalated_at)}</p> : null;
}

function AlertRow({ alert, now, canProcess, onAcknowledge, onResolve, busy }: {
  alert: Alert; now: number; canProcess: boolean; busy: boolean; onAcknowledge: () => void; onResolve: () => void;
}) {
  return (
    <li className="space-y-2 border-t border-slate-200 p-4 first:border-t-0">
      <div className="flex flex-wrap items-center gap-2">
        <AlertKindBadge type={alert.alert_type} level={alert.level} />
        <span className="font-semibold text-slate-900">{alert.alert_code}</span>
        <HandlingBadge status={alert.status} />
        {alert.related_alert_code && <span className="text-xs text-slate-500">Nâng mức từ {alert.related_alert_code}</span>}
        <span className="ml-auto flex gap-2">
          {canProcess && alert.status === "Mới" && (
            <button type="button" disabled={busy} onClick={onAcknowledge} className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-3 py-1.5 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60">
              <Icon name="check" className="size-4" />
              Xác nhận
            </button>
          )}
          {canProcess && alert.status === "Đã xác nhận" && (
            <button type="button" onClick={onResolve} className="inline-flex items-center gap-1.5 rounded-lg border border-teal-700 px-3 py-1.5 text-sm font-semibold text-teal-800 hover:bg-teal-50">
              <Icon name="pencil" className="size-4" />
              Ghi kết quả xử lý
            </button>
          )}
        </span>
      </div>
      <p className="text-sm text-slate-700">
        {alert.temperature_c !== null && <>Nhiệt độ <strong className="font-semibold tabular-nums">{formatTemperature(alert.temperature_c)}</strong></>}
        {alert.reading_recorded_at && <>{alert.no_data ? "Bản ghi cuối" : ""} lúc {formatTime(alert.reading_recorded_at)}</>} · phát sinh {formatTimestamp(alert.raised_at)}
      </p>
      {alert.no_data && <NoDataNote period={alert.no_data} />}
      <Deadline alert={alert} now={now} />
      {alert.recomputed_at && (alert.event_matches ? (
        <p className="text-xs text-slate-500">Lịch sử nhiệt độ đã được tính lại lúc {formatTime(alert.recomputed_at)}; căn cứ của cảnh báo vẫn khớp.</p>
      ) : (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
          ▲ Căn cứ đã thay đổi: lúc {formatTime(alert.recomputed_at)} lịch sử nhiệt độ được tính lại do bản ghi đến trễ, và lần chuyển
          sang {alert.level} này không còn trong chuỗi trạng thái. Cảnh báo vẫn được giữ và xử lý như bình thường.
        </p>
      ))}
      {alert.level === "Critical" && (
        <p className="text-xs text-slate-500">
          {alert.driver_ack_at ? `Tài xế đã nhận thông báo: ${personName(alert.driver_ack_by_name)} lúc ${formatTimestamp(alert.driver_ack_at)}` : "Tài xế chưa xác nhận đã nhận thông báo (hoặc chuyến chưa có tài xế)"}
        </p>
      )}
      {alert.acknowledged_at && (
        <p className="text-xs text-slate-500">Xác nhận: {personName(alert.acknowledged_by_name)} lúc {formatTimestamp(alert.acknowledged_at)}</p>
      )}
      {alert.handled_at && (
        <div className="rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-700">
          <p className="text-xs text-slate-500">Xử lý: {personName(alert.handled_by_name)} lúc {formatTimestamp(alert.handled_at)}</p>
          <p><span className="font-medium">Hành động:</span> {alert.action_taken}</p>
          {alert.handling_note && <p><span className="font-medium">Nội dung:</span> {alert.handling_note}</p>}
        </div>
      )}
    </li>
  );
}

function PeriodCard(props: { group: Alert[]; now: number; canProcess: boolean; busy: string | null; onAcknowledge: (a: Alert) => void; onResolve: (a: Alert) => void }) {
  const { group } = props;
  const first = group[0];
  const critical = group.some((a) => a.level === "Critical");
  return (
    <section className={`overflow-hidden rounded-xl bg-white shadow-sm ring-1 ${critical ? "ring-red-200" : "ring-slate-200"}`}>
      <header className="flex flex-wrap items-center justify-between gap-2 bg-slate-50 px-4 py-2.5">
        <h3 className="text-sm font-semibold text-slate-900">
          {first.vehicle_code} · {first.trip_code}
          {group.length > 1 && <span className="font-normal text-slate-500"> · đợt bất thường gồm {group.length} cảnh báo ({group.map((a) => a.level ?? a.alert_type).join(" → ")})</span>}
        </h3>
        <span className="flex items-center gap-2 text-xs text-slate-600">Nhiệt độ chuyến hiện tại <StatusBadge status={first.trip_current_status} /></span>
      </header>
      <ul>
        {group.map((alert) => (
          <AlertRow key={alert.alert_code} alert={alert} now={props.now} canProcess={props.canProcess} busy={props.busy === alert.alert_code}
            onAcknowledge={() => props.onAcknowledge(alert)} onResolve={() => props.onResolve(alert)} />
        ))}
      </ul>
    </section>
  );
}

export default function AlertsPage() {
  const { data: session } = useSession();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<"open" | "resolved">("open");
  const [resolving, setResolving] = useState<Alert | null>(null);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const id = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(id); }, []);

  const canProcess = session ? canProcessAlerts(session) : false;
  const manager = session ? receivesEscalations(session) : false;
  const all = useQuery({ queryKey: ["alerts", "all"], queryFn: () => api<Alert[]>("/alerts?state=all"), refetchInterval: REFRESH_MS });
  const escalations = useQuery({ queryKey: ["alerts", "escalations"], queryFn: () => api<Alert[]>("/alerts/escalations"), enabled: manager, refetchInterval: REFRESH_MS });

  const refresh = () => queryClient.invalidateQueries({ queryKey: ["alerts"] });
  const acknowledge = useMutation({
    mutationFn: (alert: Alert) => api<Alert>(`/alerts/${alert.alert_code}/acknowledge`, "POST"),
    onSuccess: (alert) => { setMessage({ ok: true, text: `Đã xác nhận tiếp nhận ${alert.alert_code}.` }); refresh(); },
    onError: (e) => { setMessage({ ok: false, text: e instanceof ApiError ? e.message : "Không xác nhận được cảnh báo." }); refresh(); },
  });

  const groups = groupByPeriod(all.data ?? []);
  const isOpen = (g: Alert[]) => g.some((a) => a.status !== "Đã xử lý");
  const openGroups = groups.filter(isOpen).sort((a, b) => Number(b.some((x) => x.level === "Critical")) - Number(a.some((x) => x.level === "Critical")) || b[b.length - 1].raised_at.localeCompare(a[a.length - 1].raised_at));
  const resolvedGroups = groups.filter((g) => !isOpen(g)).sort((a, b) => b[b.length - 1].raised_at.localeCompare(a[a.length - 1].raised_at));
  const openCount = (all.data ?? []).filter((a) => a.status !== "Đã xử lý").length;
  const pendingEscalations = (escalations.data ?? []).filter((a) => a.status !== "Đã xử lý");
  const shown = tab === "open" ? openGroups : resolvedGroups;
  const cardProps = { now, canProcess, busy: acknowledge.isPending ? acknowledge.variables?.alert_code ?? null : null, onAcknowledge: (a: Alert) => acknowledge.mutate(a), onResolve: (a: Alert) => setResolving(a) };

  return (
    <div className="mx-auto max-w-360 space-y-5">
      <PageHeading icon="bell" title={<>Cảnh báo nhiệt độ</>}>
        Cảnh báo được tạo khi trạng thái nhiệt độ của chuyến chuyển sang Warning hoặc Critical. Trạng thái xử lý đi theo thứ tự
          Mới → Đã xác nhận → Đã xử lý; cảnh báo Critical phải được xác nhận trong 10 phút. Tự cập nhật mỗi 5 giây.
      </PageHeading>

      {message && (
        <p role={message.ok ? "status" : "alert"} className={`rounded-lg px-4 py-3 text-sm ${message.ok ? "bg-emerald-50 text-emerald-900" : "bg-red-50 text-red-800"}`}>{message.text}</p>
      )}
      {all.isError && <p role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">{all.error.message}</p>}

      {manager && (
        <section aria-labelledby="escalations-title" className="space-y-3">
          <h2 id="escalations-title" className="flex items-center gap-3 text-base font-semibold text-slate-900"><IconTile name="alert" size="sm" />Critical quá hạn xác nhận ({pendingEscalations.length})</h2>
          {pendingEscalations.length === 0 ? (
            <p className="rounded-xl bg-white px-4 py-3 text-sm text-slate-500 shadow-sm ring-1 ring-slate-200">Không có cảnh báo Critical nào đang quá hạn xác nhận.</p>
          ) : (
            <ul className="overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-red-200">
              {pendingEscalations.map((alert) => (
                <AlertRow key={alert.alert_code} alert={alert} now={now} canProcess={false} busy={false} onAcknowledge={() => {}} onResolve={() => {}} />
              ))}
            </ul>
          )}
        </section>
      )}

      <div role="tablist" aria-label="Danh sách cảnh báo" className="flex gap-2 border-b border-slate-200">
        {([["open", `Đang mở (${openCount})`], ["resolved", "Đã xử lý"]] as const).map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${tab === key ? "border-teal-700 text-teal-800" : "border-transparent text-slate-500 hover:text-slate-800"}`}>
            {label}
          </button>
        ))}
      </div>

      {all.isSuccess && shown.length === 0 && (
        <p className="rounded-xl bg-white p-8 text-center text-sm text-slate-500 shadow-sm ring-1 ring-slate-200">
          {tab === "open" ? "Không có cảnh báo nào đang mở." : "Chưa có cảnh báo nào được xử lý."}
        </p>
      )}
      <div className="space-y-4">
        {shown.map((group) => <PeriodCard key={group[0].alert_code} group={group} {...cardProps} />)}
      </div>

      {resolving && (
        <ResolveDialog alert={resolving} onClose={() => setResolving(null)}
          onDone={() => { setMessage({ ok: true, text: `Đã ghi kết quả xử lý và đóng ${resolving.alert_code}.` }); refresh(); }} />
      )}
    </div>
  );
}
