import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { AlertKindBadge, NoDataNote } from "../components/alerts/NoData";
import StatusBadge from "../components/telemetry/StatusBadge";
import TemperatureChart from "../components/telemetry/TemperatureChart";
import { api } from "../lib/api";
import { formatDate, formatTemperature, personName } from "../lib/format";
import type { AlertStatus, HistoryAlert, HistoryOptions, HistoryReading, HistorySeries, Paged, Thresholds } from "../lib/types";
import Icon, { IconTile, PageHeading } from "../components/Icon";

const PAGE_SIZE = 200;
const INPUT = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus:border-teal-600 focus:ring-2 focus:ring-teal-600/25";

/** Always Vietnam time (UTC+7), whatever the browser's time zone: the filter is sent as +07:00 too. */
const vnTime = new Intl.DateTimeFormat("vi-VN", {
  timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit",
});
const vn = (iso: string | null) => (iso ? vnTime.format(new Date(iso)) : "—");

type Filter = { vehicle: string; trip: string; from: string; to: string };
const EMPTY: Filter = { vehicle: "", trip: "", from: "", to: "" };

/** The current moment as a datetime-local value in Vietnam time ("2026-11-13T08:00:05"), the zone of the filter. */
function nowInVietnam(): string {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Ho_Chi_Minh", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
  }).formatToParts(new Date()).map((p) => [p.type, p.value]));
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}:${parts.second}`;
}

/** datetime-local "2026-11-13T08:00" (Vietnam time) -> "2026-11-13T08:00:00+07:00". */
const toInstant = (local: string) => (local ? `${local.length === 16 ? `${local}:00` : local}+07:00` : "");

function query(filter: Filter, extra: Record<string, string | number> = {}): string {
  const params = new URLSearchParams();
  if (filter.vehicle) params.set("vehicle_code", filter.vehicle);
  if (filter.trip) params.set("trip_code", filter.trip);
  if (filter.from) params.set("from", toInstant(filter.from));
  if (filter.to) params.set("to", toInstant(filter.to));
  Object.entries(extra).forEach(([k, v]) => params.set(k, String(v)));
  return params.toString();
}

const HANDLING: Record<AlertStatus, { icon: string; style: string }> = {
  "Mới": { icon: "●", style: "bg-sky-100 text-sky-900 ring-sky-600/30" },
  "Đã xác nhận": { icon: "◐", style: "bg-indigo-50 text-indigo-900 ring-indigo-500/30" },
  "Đã xử lý": { icon: "✓", style: "bg-slate-100 text-slate-700 ring-slate-400/40" },
};

function Pager({ data, onPage, label }: { data: Paged<unknown>; onPage: (page: number) => void; label: string }) {
  const first = data.total === 0 ? 0 : (data.page - 1) * data.page_size + 1;
  const last = Math.min(data.page * data.page_size, data.total);
  const button = "rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40";
  return (
    <nav aria-label={`Phân trang ${label}`} className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 px-4 py-3 text-sm">
      <span className="text-slate-600">{label} {first}–{last} / {data.total} · Trang {data.page}/{data.pages}</span>
      <span className="flex gap-1">
        <button type="button" className={button} disabled={data.page <= 1} onClick={() => onPage(1)}>Đầu</button>
        <button type="button" className={button} disabled={data.page <= 1} onClick={() => onPage(data.page - 1)}>Trước</button>
        <button type="button" className={button} disabled={data.page >= data.pages} onClick={() => onPage(data.page + 1)}>Sau</button>
        <button type="button" className={button} disabled={data.page >= data.pages} onClick={() => onPage(data.pages)}>Cuối</button>
      </span>
    </nav>
  );
}

function Problem({ error }: { error: Error }) {
  return <p role="alert" className="mx-4 my-3 rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">Không tra cứu được: {error.message}</p>;
}

/** FR14 / US13: search the stored temperature and alert history by vehicle, trip and time range. */
export default function HistoryPage() {
  const [form, setForm] = useState<Filter>(EMPTY);
  const [applied, setApplied] = useState<Filter | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  // Upper limit of "Đến trước": now, refreshed whenever the picker is opened or focused (never a fixed date).
  const [maxTo, setMaxTo] = useState(nowInVietnam);
  const [readingPage, setReadingPage] = useState(1);
  const [alertPage, setAlertPage] = useState(1);

  const options = useQuery({ queryKey: ["history", "options"], queryFn: () => api<HistoryOptions>("/history/options") });
  const thresholds = useQuery({ queryKey: ["telemetry", "thresholds"], queryFn: () => api<Thresholds[]>("/telemetry/thresholds"), staleTime: Infinity });
  const readings = useQuery({
    queryKey: ["history", "readings", applied, readingPage],
    queryFn: () => api<Paged<HistoryReading>>(`/history/readings?${query(applied!, { page: readingPage, page_size: PAGE_SIZE })}`),
    enabled: applied !== null,
    placeholderData: keepPreviousData,
  });
  const series = useQuery({
    queryKey: ["history", "series", applied],
    queryFn: () => api<HistorySeries>(`/history/series?${query(applied!)}`),
    enabled: Boolean(applied?.trip),
  });
  const alerts = useQuery({
    queryKey: ["history", "alerts", applied, alertPage],
    queryFn: () => api<Paged<HistoryAlert>>(`/history/alerts?${query(applied!, { page: alertPage, page_size: PAGE_SIZE })}`),
    enabled: applied !== null,
    placeholderData: keepPreviousData,
  });

  const trips = (options.data?.trips ?? []).filter((t) => !form.vehicle || t.vehicle_code === form.vehicle);

  function apply(next: Filter) {
    setApplied(next);
    setReadingPage(1);
    setAlertPage(1);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (form.to && toInstant(form.to) > toInstant(nowInVietnam())) {
      setFormError("Thời điểm “Đến trước” không được vượt quá thời điểm hiện tại.");
      return;
    }
    if (form.from && form.to && toInstant(form.from) >= toInstant(form.to)) {
      setFormError("Thời điểm bắt đầu phải trước thời điểm kết thúc.");
      return;
    }
    setFormError(null);
    apply({ ...form });
  }

  function showTrip(tripCode: string) {
    const trip = options.data?.trips.find((t) => t.trip_code === tripCode);
    const next = { ...(applied ?? EMPTY), trip: tripCode, vehicle: trip?.vehicle_code ?? "" };
    setForm(next);
    apply(next);
  }

  const tripsOnPage = [...new Set((readings.data?.items ?? []).map((r) => r.trip_code))];
  const chartMatches = series.data && readings.data && series.data.total === readings.data.total;

  return (
    <div className="mx-auto max-w-360 space-y-5">
      <PageHeading icon="history" title={<>Tra cứu lịch sử</>}>
        Lịch sử nhiệt độ và cảnh báo đã lưu, lọc theo xe, chuyến và khoảng thời gian. Thời gian theo giờ Việt Nam (UTC+7).
      </PageHeading>

      <form onSubmit={submit} noValidate aria-label="Bộ lọc tra cứu" className="grid gap-4 rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200 sm:grid-cols-2 lg:grid-cols-[1fr_1.4fr_1fr_1fr_auto]">
        <div>
          <label htmlFor="h-vehicle" className="mb-1 block text-sm font-medium text-slate-700">Xe</label>
          <select id="h-vehicle" className={INPUT} value={form.vehicle}
            onChange={(e) => setForm((f) => ({ ...f, vehicle: e.target.value, trip: options.data?.trips.find((t) => t.trip_code === f.trip)?.vehicle_code === e.target.value ? f.trip : "" }))}>
            <option value="">Tất cả xe</option>
            {(options.data?.vehicles ?? []).map((v) => <option key={v} value={v}>{v}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="h-trip" className="mb-1 block text-sm font-medium text-slate-700">Chuyến</label>
          <select id="h-trip" className={INPUT} value={form.trip} onChange={(e) => setForm((f) => ({ ...f, trip: e.target.value }))}>
            <option value="">Tất cả chuyến</option>
            {trips.map((t) => <option key={t.trip_code} value={t.trip_code} title={`Ca ngày ${formatDate(t.shift_date)}`}>{t.trip_code}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="h-from" className="mb-1 block text-sm font-medium text-slate-700">Từ (bao gồm)</label>
          <input id="h-from" type="datetime-local" step="1" className={INPUT} value={form.from} onChange={(e) => setForm((f) => ({ ...f, from: e.target.value }))} />
        </div>
        <div>
          <label htmlFor="h-to" className="mb-1 block text-sm font-medium text-slate-700">Đến trước (không bao gồm)</label>
          <input id="h-to" type="datetime-local" step="1" className={INPUT} value={form.to} max={maxTo}
            onFocus={() => setMaxTo(nowInVietnam())} onClick={() => setMaxTo(nowInVietnam())}
            onChange={(e) => setForm((f) => ({ ...f, to: e.target.value }))} />
        </div>
        <div className="flex items-end gap-2">
          <button type="submit" className="inline-flex items-center gap-2 rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800"><Icon name="search" className="size-4" />Tra cứu</button>
          <button type="button" onClick={() => { setForm(EMPTY); setFormError(null); }} className="rounded-lg border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100">Xóa lọc</button>
        </div>
        {formError && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800 sm:col-span-2 lg:col-span-5">{formError}</p>}
        <p className="text-xs text-slate-500 sm:col-span-2 lg:col-span-5">
          Bản ghi nhiệt độ lọc theo thời điểm đo; cảnh báo lọc theo thời điểm phát sinh.
        </p>
      </form>

      {applied === null ? (
        <p className="rounded-xl bg-white p-8 text-center text-sm text-slate-500 shadow-sm ring-1 ring-slate-200">Chọn bộ lọc rồi bấm “Tra cứu”. Để trống tất cả để xem toàn bộ dữ liệu đã lưu.</p>
      ) : (
        <>
          <section aria-labelledby="h-readings" className="overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-slate-200">
            <div className="px-4 py-3">
              <h2 id="h-readings" className="flex items-center gap-3 text-base font-semibold text-slate-900"><IconTile name="thermometer" size="sm" />
                Lịch sử nhiệt độ{readings.data ? ` (${readings.data.total} bản ghi)` : ""}
              </h2>
            </div>
            {readings.isError && <Problem error={readings.error} />}
            {readings.isPending && <p className="px-4 pb-4 text-sm text-slate-500">Đang tải…</p>}

            {applied.trip ? (
              <div className="border-t border-slate-200 px-4 py-4">
                <h3 className="mb-2 text-sm font-semibold text-slate-700">Biểu đồ nhiệt độ chuyến {applied.trip}</h3>
                {series.isPending && <p className="text-sm text-slate-500">Đang tải biểu đồ…</p>}
                {series.isError && <Problem error={series.error} />}
                {series.data && series.data.items.length === 0 && <p className="text-sm text-slate-500">Không có bản ghi để vẽ biểu đồ.</p>}
                {series.data && series.data.items.length > 0 && (
                  <>
                    <TemperatureChart readings={series.data.items} thresholds={thresholds.data?.[0]} />
                    <p className={`mt-2 text-xs ${chartMatches ? "text-slate-500" : "text-amber-800"}`}>
                      {chartMatches
                        ? `Biểu đồ vẽ toàn bộ ${series.data.total} bản ghi của bộ lọc, đúng bằng tổng số ở bảng dưới.`
                        : `Lưu ý: biểu đồ có ${series.data.total} bản ghi nhưng bảng có ${readings.data?.total ?? "?"}; dữ liệu vừa thay đổi, hãy bấm Tra cứu lại.`}
                    </p>
                  </>
                )}
              </div>
            ) : (
              readings.data && readings.data.total > 0 && (
                <div className="flex flex-wrap items-center gap-2 border-t border-slate-200 px-4 py-3 text-sm text-slate-600">
                  <span>Biểu đồ vẽ cho từng chuyến (không nối dữ liệu của nhiều chuyến). Xem biểu đồ:</span>
                  {tripsOnPage.map((code) => (
                    <button key={code} type="button" onClick={() => showTrip(code)} className="rounded-full bg-teal-50 px-3 py-1 font-medium text-teal-800 ring-1 ring-teal-200 hover:bg-teal-100">{code}</button>
                  ))}
                </div>
              )
            )}

            {readings.data && readings.data.total === 0 && (
              <p className="border-t border-slate-200 px-4 py-6 text-center text-sm text-slate-500">Không có bản ghi nhiệt độ phù hợp bộ lọc.</p>
            )}
            {readings.data && readings.data.items.length > 0 && (
              <>
                <div className="overflow-x-auto border-t border-slate-200">
                  <table className="w-full min-w-[36rem] text-left text-sm">
                    <thead className="border-y border-slate-200 bg-slate-50 text-xs uppercase tracking-wide text-slate-600">
                      <tr>
                        <th scope="col" className="px-4 py-3 font-semibold">Thời điểm đo</th>
                        <th scope="col" className="px-4 py-3 font-semibold">Xe</th>
                        <th scope="col" className="px-4 py-3 font-semibold">Chuyến</th>
                        <th scope="col" className="px-4 py-3 text-right font-semibold">Nhiệt độ</th>
                        <th scope="col" className="px-4 py-3 font-semibold">Trạng thái</th>
                      </tr>
                    </thead>
                    <tbody>
                      {readings.data.items.map((r) => (
                        <tr key={`${r.vehicle_code}-${r.recorded_at}`} className="border-t border-slate-200">
                          <td className="whitespace-nowrap px-4 py-2.5 tabular-nums text-slate-700">{vn(r.recorded_at)}</td>
                          <td className="px-4 py-2.5 text-slate-900">{r.vehicle_code}</td>
                          <td className="whitespace-nowrap px-4 py-2.5 text-slate-600">{r.trip_code}</td>
                          <td className="px-4 py-2.5 text-right font-medium tabular-nums text-slate-900">{formatTemperature(r.temperature_c)}</td>
                          <td className="px-4 py-2.5"><StatusBadge status={r.status} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <Pager data={readings.data} onPage={setReadingPage} label="Bản ghi" />
              </>
            )}
          </section>

          <section aria-labelledby="h-alerts" className="overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-slate-200">
            <div className="px-4 py-3">
              <h2 id="h-alerts" className="flex items-center gap-3 text-base font-semibold text-slate-900"><IconTile name="bell" size="sm" />Lịch sử cảnh báo{alerts.data ? ` (${alerts.data.total})` : ""}</h2>
            </div>
            {alerts.isError && <Problem error={alerts.error} />}
            {alerts.isPending && <p className="px-4 pb-4 text-sm text-slate-500">Đang tải…</p>}
            {alerts.data && alerts.data.total === 0 && (
              <p className="border-t border-slate-200 px-4 py-6 text-center text-sm text-slate-500">Không có cảnh báo phù hợp bộ lọc.</p>
            )}
            {alerts.data && alerts.data.items.length > 0 && (
              <>
                <div className="overflow-x-auto border-t border-slate-200">
                  <table className="w-full min-w-[56rem] text-left text-sm">
                    <thead className="border-y border-slate-200 bg-slate-50 text-xs uppercase tracking-wide text-slate-600">
                      <tr>
                        <th scope="col" className="px-4 py-3 font-semibold">Cảnh báo</th>
                        <th scope="col" className="px-4 py-3 font-semibold">Xe · chuyến</th>
                        <th scope="col" className="px-4 py-3 font-semibold">Phát sinh</th>
                        <th scope="col" className="px-4 py-3 font-semibold">Trạng thái xử lý</th>
                        <th scope="col" className="px-4 py-3 font-semibold">Xác nhận</th>
                        <th scope="col" className="px-4 py-3 font-semibold">Xử lý</th>
                      </tr>
                    </thead>
                    <tbody>
                      {alerts.data.items.map((a) => (
                        <tr key={a.alert_code} className="border-t border-slate-200 align-top hover:bg-slate-50/70">
                          <td className="px-4 py-2.5">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="font-semibold text-slate-900">{a.alert_code}</span>
                              <AlertKindBadge type={a.alert_type} level={a.level} />
                            </div>
                            <p className="mt-1 text-xs text-slate-500">
                              {a.temperature_c !== null && `${formatTemperature(a.temperature_c)} lúc ${vn(a.reading_recorded_at)}`}
                            </p>
                            {a.no_data && <div className="mt-1"><NoDataNote period={a.no_data} compact /></div>}
                            {a.related_alert_code && <p className="text-xs text-slate-500">Nâng mức từ {a.related_alert_code}</p>}
                            {a.recomputed_at && !a.event_matches && (
                              <p className="mt-1 rounded bg-amber-50 px-2 py-1 text-xs text-amber-900">▲ Căn cứ đã thay đổi do lịch sử được tính lại lúc {vn(a.recomputed_at)}</p>
                            )}
                          </td>
                          <td className="whitespace-nowrap px-4 py-2.5 text-slate-700">{a.vehicle_code} · {a.trip_code}</td>
                          <td className="whitespace-nowrap px-4 py-2.5 tabular-nums text-slate-700">
                            {vn(a.raised_at)}
                            {a.escalated_at && <p className="text-xs text-red-800">Đã báo quá hạn {vn(a.escalated_at)}</p>}
                          </td>
                          <td className="px-4 py-2.5">
                            <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold ring-1 ring-inset ${HANDLING[a.status].style}`}>
                              <span aria-hidden="true">{HANDLING[a.status].icon}</span>{a.status}
                            </span>
                          </td>
                          <td className="px-4 py-2.5 text-xs text-slate-700">{a.acknowledged_at ? <>{personName(a.acknowledged_by_name)}<br />{vn(a.acknowledged_at)}</> : "—"}</td>
                          <td className="max-w-xs px-4 py-2.5 text-xs text-slate-700">
                            {a.handled_at ? (
                              <>
                                {personName(a.handled_by_name)} · {vn(a.handled_at)}
                                <p className="mt-1"><span className="font-medium">Hành động:</span> {a.action_taken}</p>
                                {a.handling_note && <p><span className="font-medium">Nội dung:</span> {a.handling_note}</p>}
                              </>
                            ) : "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <Pager data={alerts.data} onPage={setAlertPage} label="Cảnh báo" />
              </>
            )}
          </section>
        </>
      )}
    </div>
  );
}
