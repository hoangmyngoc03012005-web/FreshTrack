import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";

import { currentStatus, NoDataNote } from "../components/alerts/NoData";
import OpenAlerts from "../components/dashboard/OpenAlerts";
import VehicleList from "../components/dashboard/VehicleList";
import RouteMap, { type MapPlan } from "../components/routing/RouteMap";
import StatusBadge from "../components/telemetry/StatusBadge";
import { api } from "../lib/api";
import { formatDate, formatTemperature, formatTime } from "../lib/format";
import type { Dashboard } from "../lib/types";

const REFRESH_MS = 5000;

function CountTile({ label, value, icon, note }: { label: string; value: number; icon?: string; note?: string }) {
  return (
    <div className="rounded-xl bg-white p-4 shadow-sm ring-1 ring-slate-200">
      <p className="text-sm text-slate-500">{icon && <span aria-hidden="true">{icon} </span>}{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums text-slate-900">{value}</p>
      {note && <p className="mt-0.5 text-xs text-slate-500">{note}</p>}
    </div>
  );
}

/** FR16 / US14: routes, current temperature of each vehicle and open alerts, together on one screen. */
export default function DashboardPage() {
  const [shift, setShift] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const query = useQuery({
    queryKey: ["dashboard", shift ?? "default"],
    queryFn: () => api<Dashboard>(`/dashboard${shift ? `?shift_date=${shift}` : ""}`),
    refetchInterval: REFRESH_MS,
    placeholderData: keepPreviousData,
  });
  const data = query.data;

  // Pin the day chosen by the server's default rule, so refreshes keep showing the same shift.
  useEffect(() => {
    if (shift === null && data?.shift_date) setShift(data.shift_date);
  }, [shift, data?.shift_date]);

  const showingOtherShift = Boolean(shift && data && data.shift_date !== shift);
  const trips = useMemo(() => (showingOtherShift ? [] : data?.trips ?? []), [data, showingOtherShift]);
  const current = trips.find((t) => t.trip_code === selected) ?? null;

  // Rebuilt only when the routes themselves change, so the map keeps its zoom across refreshes.
  const routeKey = trips.map((t) => `${t.trip_code}:${t.route_id}`).join("|");
  const mapPlan = useMemo<MapPlan | null>(() => {
    if (trips.length === 0) return null;
    return {
      warehouse: trips[0].warehouse,
      // The label carries the trip code: a vehicle is identified by its trip, not only by its code.
      routes: trips.map((t) => ({ route_id: t.route_id, vehicle_code: `${t.vehicle_code} · ${t.trip_code}`, stops: t.stops })),
    };
  }, [routeKey]);

  function chooseShift(day: string) {
    setShift(day);
    setSelected(null);
  }
  const selectTrip = (tripCode: string) => setSelected((c) => (c === tripCode ? null : tripCode));
  const selectRoute = (routeId: string) => {
    const trip = trips.find((t) => t.route_id === routeId);
    if (trip) selectTrip(trip.trip_code);
  };

  return (
    <div className="mx-auto max-w-7xl space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Tổng quan vận chuyển</h1>
          <p className="mt-1 text-sm text-slate-500">
            Bản đồ tuyến, nhiệt độ hiện tại của từng xe và cảnh báo đang mở trong một ca. Bản đồ thể hiện tuyến đã chốt, không phải vị trí GPS của xe.
          </p>
        </div>
        {data && data.shift_dates.length > 0 && (
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <label htmlFor="shift" className="font-medium text-slate-700">Ca giao hàng</label>
            <select id="shift" value={shift ?? data.shift_date ?? ""} onChange={(e) => chooseShift(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus:border-teal-600 focus:ring-2 focus:ring-teal-600/25">
              {data.shift_dates.map((day) => (
                <option key={day} value={day}>Ca ngày {formatDate(day)}{day === data.today ? " (hôm nay)" : ""}</option>
              ))}
            </select>
          </div>
        )}
      </div>

      {query.isError && (
        <p role="alert" className="rounded-lg bg-amber-50 px-4 py-3 text-sm text-amber-900">
          Không cập nhật được dữ liệu ({query.error.message}).
          {data ? ` Số liệu bên dưới là của lần cập nhật lúc ${formatTime(data.generated_at)} và có thể đã cũ.` : ""}
        </p>
      )}

      {data && data.shift_date === null && (
        <div className="rounded-xl bg-white p-10 text-center shadow-sm ring-1 ring-slate-200">
          <h2 className="text-lg font-semibold text-slate-900">Chưa có chuyến giao hàng</h2>
          <p className="mt-1 text-sm text-slate-500">Dashboard hiển thị khi đã có phương án được chốt thành chuyến (trang Lập tuyến).</p>
        </div>
      )}

      {data && data.shift_date !== null && (
        <>
          <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
            <p className="font-medium text-slate-900">
              Đang xem: Ca ngày {formatDate(shift ?? data.shift_date)}{(shift ?? data.shift_date) === data.today ? " (hôm nay)" : ""}
              {showingOtherShift && <span className="ml-2 font-normal text-slate-500">· đang tải…</span>}
            </p>
            <p className={query.isError ? "text-amber-800" : "text-slate-500"}>
              Cập nhật lúc {formatTime(data.generated_at)}{query.isError ? " (có thể đã cũ)" : " · tự làm mới mỗi 5 giây"}
            </p>
          </div>

          {!showingOtherShift && (
            <>
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
                <CountTile label="Chuyến trong ca" value={data.counts.trips} />
                <CountTile label="Cảnh báo Warning đang mở" icon="▲" value={data.counts.warning_open} />
                <CountTile label="Cảnh báo Critical đang mở" icon="■" value={data.counts.critical_open} />
                <CountTile label="Critical quá hạn xác nhận" icon="■" value={data.counts.critical_overdue} note="Chưa xác nhận sau hơn 10 phút" />
                <CountTile label="Xe đang No Data" icon="○" value={data.no_data_counts?.no_data_trips ?? 0} note="Không nhận dữ liệu ≥ 3 phút" />
                <CountTile label="Cảnh báo Mất kết nối đang mở" icon="○" value={data.no_data_counts?.connection_lost_open ?? 0} />
              </div>
              <p className="-mt-3 text-xs text-slate-500">Số cảnh báo đếm theo bản ghi cảnh báo, không phải số sự cố: một đợt Warning → Critical gồm 2 cảnh báo.</p>

              {trips.length === 0 ? (
                <p className="rounded-xl bg-white p-8 text-center text-sm text-slate-500 shadow-sm ring-1 ring-slate-200">Ca này không có chuyến giao hàng.</p>
              ) : (
                <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
                  <section aria-label="Bản đồ tuyến" className="min-w-0 space-y-2">
                    {mapPlan && <RouteMap plan={mapPlan} selected={current?.route_id ?? null} onSelect={selectRoute} />}
                    <p className="text-xs text-slate-500">Bấm vào một tuyến trên bản đồ hoặc một thẻ xe để xem nhiệt độ và cảnh báo của chuyến đó.</p>
                  </section>
                  <section aria-label="Xe và chuyến" className="space-y-3">
                    {current && (
                      <div className="rounded-xl bg-teal-50 p-4 ring-1 ring-teal-200">
                        <p className="text-xs font-medium uppercase tracking-wide text-teal-800">Đang chọn</p>
                        <p className="mt-1 font-semibold text-slate-900">{current.vehicle_code} · {current.trip_code}</p>
                        <div className="mt-2 flex flex-wrap items-center gap-2 text-sm text-slate-700">
                          {current.latest ? (
                            <>
                              <span className={`font-semibold tabular-nums ${current.no_data ? "text-slate-400" : ""}`}>{formatTemperature(current.latest.temperature_c)}</span>
                              <StatusBadge status={currentStatus(current.current_status, current.latest.status)} />
                              <span className="text-slate-500">đo lúc {formatTime(current.latest.recorded_at)}</span>
                            </>
                          ) : <StatusBadge status={null} />}
                        </div>
                        {current.no_data && <div className="mt-2"><NoDataNote period={current.no_data} /></div>}
                        <p className="mt-1 text-sm text-slate-700">{current.open_alert_count} cảnh báo đang mở</p>
                        <button type="button" onClick={() => setSelected(null)} className="mt-2 text-sm font-medium text-teal-700 hover:underline">Bỏ chọn</button>
                      </div>
                    )}
                    <VehicleList trips={trips} selected={selected} onSelect={selectTrip} />
                  </section>
                </div>
              )}

              <OpenAlerts alerts={data.alerts} tripCode={current?.trip_code ?? null} otherShifts={data.other_shifts_open_alerts} onClear={() => setSelected(null)} />
            </>
          )}
        </>
      )}

      {query.isPending && <p className="text-sm text-slate-500">Đang tải dữ liệu…</p>}
    </div>
  );
}
