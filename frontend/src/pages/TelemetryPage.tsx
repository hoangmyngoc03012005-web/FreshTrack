import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { NoDataNote } from "../components/alerts/NoData";
import StatusBadge from "../components/telemetry/StatusBadge";
import TemperatureChart from "../components/telemetry/TemperatureChart";
import { api } from "../lib/api";
import { formatDate, formatTemperature, formatTime, formatTimestamp, todayInVietnam } from "../lib/format";
import type { IntakeStatus, Reading, Rejection, SystemError, Thresholds, TripTelemetry } from "../lib/types";

const REFRESH_MS = 5000;

function ConnectionBadge({ status }: { status: IntakeStatus | undefined }) {
  if (!status) return null;
  const mqtt = status.mqtt;
  const [text, style] = !mqtt.enabled
    ? ["MQTT chưa bật", "bg-slate-100 text-slate-700"]
    : mqtt.connected
      ? ["MQTT đã kết nối", "bg-emerald-100 text-emerald-800"]
      : ["MQTT mất kết nối", "bg-red-100 text-red-800"];
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs">
      <span className={`rounded-full px-2.5 py-1 font-semibold ${style}`} title={mqtt.last_error ?? undefined}>
        <span aria-hidden="true">{mqtt.connected ? "● " : "○ "}</span>{text}
      </span>
      <span className="rounded-full bg-emerald-100 px-2.5 py-1 font-semibold text-emerald-800">HTTP sẵn sàng</span>
      {Boolean(mqtt.errors) && (
        <span className="rounded-full bg-red-100 px-2.5 py-1 font-semibold text-red-800" title={mqtt.last_system_error ?? undefined}>
          {mqtt.errors} lỗi hệ thống (MQTT)
        </span>
      )}
      <span className="text-slate-500">Tự cập nhật mỗi 5 giây</span>
    </div>
  );
}

function TripButton({ trip, active, onSelect }: { trip: TripTelemetry; active: boolean; onSelect: () => void }) {
  return (
    <button type="button" onClick={onSelect} aria-pressed={active}
      className={`w-full rounded-xl bg-white p-4 text-left shadow-sm ring-1 transition ${active ? "ring-2 ring-teal-600" : "ring-slate-200 hover:ring-slate-300"}`}>
      <div className="flex items-center justify-between gap-2">
        <span className="font-semibold text-slate-900">{trip.vehicle_code}</span>
        <span className={`text-lg font-semibold tabular-nums ${trip.no_data ? "text-slate-400" : "text-slate-900"}`}>
          {trip.last_temperature_c === null ? "—" : formatTemperature(trip.last_temperature_c)}
        </span>
      </div>
      <div className="mt-2 flex items-center justify-between gap-2">
        <span className="text-xs text-slate-500">{trip.trip_code}</span>
        <StatusBadge status={trip.current_status} />
      </div>
      <p className="mt-1 text-xs text-slate-500">
        {trip.reading_count} bản ghi{trip.last_recorded_at ? ` · mới nhất ${formatTime(trip.last_recorded_at)}` : " · chưa nhận dữ liệu"}
      </p>
      {trip.no_data && <div className="mt-1"><NoDataNote period={trip.no_data} compact /></div>}
      {trip.open_alert_count > 0 && (
        <p className="mt-1 text-xs font-semibold text-red-800">{trip.open_alert_count} cảnh báo đang mở</p>
      )}
    </button>
  );
}

function ThresholdNote({ limits }: { limits: Thresholds | undefined }) {
  if (!limits) return null;
  const n = (value: number) => value.toLocaleString("vi-VN");
  return (
    <p className="mt-3 text-xs leading-relaxed text-slate-500">
      Ngưỡng {limits.threshold_code} ({limits.product_group}):{" "}
      <strong className="font-semibold text-slate-700">Normal</strong> {n(limits.normal_min_c)} đến {n(limits.normal_max_c)} °C ·{" "}
      <strong className="font-semibold text-slate-700">Warning</strong> {n(limits.warning_min_c)} đến dưới {n(limits.normal_min_c)} °C hoặc trên {n(limits.normal_max_c)} đến {n(limits.warning_max_c)} °C ·{" "}
      <strong className="font-semibold text-slate-700">Critical</strong> dưới {n(limits.warning_min_c)} °C, trên {n(limits.warning_max_c)} °C hoặc Warning liên tục từ {limits.warning_to_critical_minutes} phút.
      Đã Critical thì giữ Critical cho đến khi nhiệt độ về vùng Normal.
    </p>
  );
}

function payloadText(payload: unknown): string {
  return typeof payload === "string" ? payload : JSON.stringify(payload);
}

export default function TelemetryPage() {
  const [selected, setSelected] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  const status = useQuery({ queryKey: ["telemetry", "status"], queryFn: () => api<IntakeStatus>("/telemetry/status"), refetchInterval: REFRESH_MS });
  const trips = useQuery({ queryKey: ["telemetry", "trips"], queryFn: () => api<TripTelemetry[]>("/telemetry/trips"), refetchInterval: REFRESH_MS });
  const thresholds = useQuery({ queryKey: ["telemetry", "thresholds"], queryFn: () => api<Thresholds[]>("/telemetry/thresholds"), staleTime: Infinity });
  const limits = thresholds.data?.[0];
  const systemErrors = useQuery({ queryKey: ["telemetry", "errors"], queryFn: () => api<SystemError[]>("/telemetry/errors?limit=10"), refetchInterval: REFRESH_MS });
  const rejections = useQuery({ queryKey: ["telemetry", "rejections"], queryFn: () => api<Rejection[]>("/telemetry/rejections?limit=10"), refetchInterval: REFRESH_MS });

  const today = todayInVietnam();
  const list = trips.data ?? [];
  const current = list.find((t) => t.trip_code === selected) ?? list.find((t) => t.shift_date === today) ?? list[0];
  const readings = useQuery({
    queryKey: ["telemetry", "readings", current?.trip_code],
    queryFn: () => api<Reading[]>(`/telemetry/trips/${current!.trip_code}/readings`),
    enabled: Boolean(current),
    refetchInterval: REFRESH_MS,
  });

  const groups = new Map<string, TripTelemetry[]>();
  list.forEach((trip) => groups.set(trip.shift_date, [...(groups.get(trip.shift_date) ?? []), trip]));
  const history = [...(readings.data ?? [])].reverse();
  const shown = showAll ? history : history.slice(0, 20);
  const latest = history[0];

  return (
    <div className="mx-auto max-w-7xl space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Giám sát nhiệt độ</h1>
          <p className="mt-1 text-sm text-slate-500">Dữ liệu nhiệt độ từ cảm biến trên xe (mô phỏng), gắn với chuyến giao hàng theo mã xe và ca.</p>
        </div>
        <ConnectionBadge status={status.data} />
      </div>

      {trips.isError && <p role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">{trips.error.message}</p>}
      {trips.isSuccess && list.length === 0 && (
        <div className="rounded-xl bg-white p-10 text-center shadow-sm ring-1 ring-slate-200">
          <h2 className="text-lg font-semibold text-slate-900">Chưa có chuyến giao hàng</h2>
          <p className="mt-1 text-sm text-slate-500">Dữ liệu nhiệt độ chỉ được tiếp nhận cho xe có chuyến đã chốt trong ca.</p>
        </div>
      )}

      {current && (
        <div className="grid gap-6 lg:grid-cols-[18rem_minmax(0,1fr)]">
          <nav aria-label="Chọn chuyến" className="space-y-4">
            {[...groups.entries()].map(([day, items]) => (
              <section key={day} className="space-y-2">
                <h2 className="text-sm font-semibold text-slate-700">Ca ngày {formatDate(day)}{day === today ? " (hôm nay)" : ""}</h2>
                {items.map((trip) => (
                  <TripButton key={trip.trip_code} trip={trip} active={trip.trip_code === current.trip_code} onSelect={() => { setSelected(trip.trip_code); setShowAll(false); }} />
                ))}
              </section>
            ))}
          </nav>

          <div className="min-w-0 space-y-6">
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <div className="rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
                <p className="text-sm text-slate-500">Trạng thái hiện tại</p>
                <div className="mt-2"><StatusBadge status={latest?.status ?? null} size="lg" /></div>
                <p className="mt-2 text-sm text-slate-500">
                  {latest?.status_since ? `Từ ${formatTime(latest.status_since)} (theo bản ghi mới nhất)` : "Chưa nhận dữ liệu"}
                </p>
              </div>
              <div className="rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
                <p className="text-sm text-slate-500">Nhiệt độ mới nhất</p>
                <p className="mt-1 text-2xl font-semibold tabular-nums text-slate-900">{latest ? formatTemperature(latest.temperature_c) : "—"}</p>
                <p className="mt-1 text-sm text-slate-500">{current.vehicle_code} · {current.trip_code}</p>
              </div>
              <div className="rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
                <p className="text-sm text-slate-500">Thời điểm đo gần nhất</p>
                <p className="mt-1 text-2xl font-semibold tabular-nums text-slate-900">{latest ? formatTime(latest.recorded_at) : "—"}</p>
                <p className="mt-1 text-sm text-slate-500">{latest ? formatTimestamp(latest.recorded_at).split(" ")[0] : "Chưa nhận dữ liệu"}</p>
              </div>
              <div className="rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
                <p className="text-sm text-slate-500">Số bản ghi đã nhận</p>
                <p className="mt-1 text-2xl font-semibold tabular-nums text-slate-900">{history.length}</p>
                <p className="mt-1 text-sm text-slate-500">Chu kỳ chuẩn 1 bản ghi/phút (BRULE06)</p>
              </div>
            </div>

            <section className="rounded-xl bg-white p-6 shadow-sm ring-1 ring-slate-200">
              <h2 className="mb-4 text-base font-semibold text-slate-900">Nhiệt độ thùng lạnh theo thời gian (°C)</h2>
              {history.length > 0 ? <TemperatureChart readings={readings.data ?? []} thresholds={limits} /> : (
                <p className="py-10 text-center text-sm text-slate-500">Chưa có bản ghi nào cho chuyến này. Chạy bộ mô phỏng cảm biến để gửi dữ liệu.</p>
              )}
              <ThresholdNote limits={limits} />
            </section>

            <section className="overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-slate-200">
              <h2 className="p-6 pb-4 text-base font-semibold text-slate-900">Lịch sử bản ghi</h2>
              {history.length === 0 ? <p className="px-6 pb-6 text-sm text-slate-500">Chưa có dữ liệu.</p> : (
                <>
                  <table className="w-full text-left text-sm">
                    <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                      <tr>
                        <th scope="col" className="px-6 py-3 font-semibold">Thời điểm đo</th>
                        <th scope="col" className="px-6 py-3 text-right font-semibold">Nhiệt độ</th>
                        <th scope="col" className="px-6 py-3 font-semibold">Trạng thái</th>
                      </tr>
                    </thead>
                    <tbody>
                      {shown.map((reading) => (
                        <tr key={reading.recorded_at} className="border-t border-slate-200">
                          <td className="px-6 py-2.5 tabular-nums text-slate-700">{formatTimestamp(reading.recorded_at)}</td>
                          <td className="px-6 py-2.5 text-right font-medium tabular-nums text-slate-900">{formatTemperature(reading.temperature_c)}</td>
                          <td className="px-6 py-2.5"><StatusBadge status={reading.status} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {history.length > 20 && (
                    <button type="button" onClick={() => setShowAll((v) => !v)} className="w-full border-t border-slate-200 px-6 py-3 text-sm font-medium text-teal-700 hover:bg-teal-50">
                      {showAll ? "Thu gọn" : `Xem tất cả ${history.length} bản ghi`}
                    </button>
                  )}
                </>
              )}
            </section>
          </div>
        </div>
      )}

      {(systemErrors.data ?? []).length > 0 && (
        <section className="overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-red-200">
          <div className="p-6 pb-4">
            <h2 className="text-base font-semibold text-slate-900">Lỗi hệ thống khi lưu bản ghi</h2>
            <p className="mt-1 text-sm text-slate-500">Các bản ghi dưới đây <strong>chưa được lưu</strong> do lỗi hệ thống (không phải lỗi dữ liệu). Nội dung gốc được giữ trong log logs/telemetry_errors.jsonl; hệ thống không tự gửi lại.</p>
          </div>
          <ul className="divide-y divide-slate-200 border-t border-slate-200 text-sm">
            {systemErrors.data!.map((entry, index) => (
              <li key={`${entry.logged_at}-${index}`} className="px-6 py-2.5">
                <span className="tabular-nums text-slate-700">{formatTime(entry.logged_at)}</span> · <span className="uppercase text-slate-600">{entry.source}</span> · <span className="text-red-800">{entry.error}</span>
                <p className="break-all font-mono text-xs text-slate-500">{payloadText(entry.payload)}</p>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-slate-200">
        <div className="p-6 pb-4">
          <h2 className="text-base font-semibold text-slate-900">Bản ghi bị loại gần đây</h2>
          <p className="mt-1 text-sm text-slate-500">Bản ghi thiếu trường, sai định dạng, ngoài dải −30 đến 50 °C hoặc không thuộc chuyến nào bị loại và ghi log, không lưu vào dữ liệu nhiệt độ.</p>
        </div>
        {(rejections.data ?? []).length === 0 ? <p className="px-6 pb-6 text-sm text-slate-500">Chưa có bản ghi bị loại.</p> : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th scope="col" className="px-6 py-3 font-semibold">Thời điểm</th>
                  <th scope="col" className="px-6 py-3 font-semibold">Nguồn</th>
                  <th scope="col" className="px-6 py-3 font-semibold">Lý do</th>
                  <th scope="col" className="px-6 py-3 font-semibold">Chi tiết</th>
                  <th scope="col" className="px-6 py-3 font-semibold">Dữ liệu nhận được</th>
                </tr>
              </thead>
              <tbody>
                {rejections.data!.map((entry, index) => (
                  <tr key={`${entry.logged_at}-${index}`} className="border-t border-slate-200 align-top">
                    <td className="whitespace-nowrap px-6 py-2.5 tabular-nums text-slate-700">{formatTime(entry.logged_at)}</td>
                    <td className="px-6 py-2.5 uppercase text-slate-600">{entry.source}</td>
                    <td className="whitespace-nowrap px-6 py-2.5"><span className="rounded-full bg-red-50 px-2.5 py-1 text-xs font-semibold text-red-800">{entry.reason}</span></td>
                    <td className="min-w-56 px-6 py-2.5 text-slate-700">{entry.detail}</td>
                    <td className="max-w-xs break-all px-6 py-2.5 font-mono text-xs text-slate-500">{payloadText(entry.payload)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
