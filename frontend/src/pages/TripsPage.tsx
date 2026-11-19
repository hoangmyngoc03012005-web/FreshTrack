import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { routeColor } from "../components/routing/colors";
import { api, ApiError } from "../lib/api";
import { formatDate, formatDateTime, formatKg, formatKm, formatMinutes } from "../lib/format";
import { levelOf, useSession } from "../lib/session";
import type { DriverOption, Trip } from "../lib/types";

/** FR17 (P2.6): the Coordinator assigns a driver to a confirmed trip, once (changing it is not specified). */
function DriverAssignment({ trip, drivers }: { trip: Trip; drivers: DriverOption[] }) {
  const queryClient = useQueryClient();
  const [choice, setChoice] = useState("");
  const assign = useMutation({
    mutationFn: () => api<Trip>(`/trips/${trip.trip_code}/driver`, "PUT", { driver_user_id: choice }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["trips"] }),
  });
  return (
    <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
      <label htmlFor={`driver-${trip.trip_code}`} className="text-slate-600">Giao cho tài xế</label>
      <select id={`driver-${trip.trip_code}`} value={choice} onChange={(e) => setChoice(e.target.value)}
        className="rounded-lg border border-slate-300 px-2 py-1.5 text-sm">
        <option value="">Chọn tài xế…</option>
        {drivers.map((d) => <option key={d.user_id} value={d.user_id}>{d.display_name} ({d.user_id})</option>)}
      </select>
      <button type="button" disabled={!choice || assign.isPending} onClick={() => assign.mutate()}
        className="rounded-lg bg-teal-700 px-3 py-1.5 font-semibold text-white hover:bg-teal-800 disabled:opacity-60">
        Giao chuyến
      </button>
      {assign.isError && <p role="alert" className="w-full text-red-800">{assign.error instanceof ApiError ? assign.error.message : String(assign.error)}</p>}
    </div>
  );
}

export function TripCard({ trip, index, drivers }: { trip: Trip; index: number; drivers?: DriverOption[] }) {
  const color = routeColor(index);
  return (
    <article className="rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="flex items-center gap-2 font-semibold text-slate-900">
            <span className="size-3 rounded-full" style={{ background: color }} aria-hidden="true" />
            {trip.trip_code}
          </h3>
          <p className="mt-1 text-xs text-slate-500">Xe {trip.vehicle_code} · Tuyến {trip.route_id} · Phương án {trip.plan_id}</p>
        </div>
        <span className="rounded-full bg-emerald-100 px-2.5 py-1 text-xs font-semibold text-emerald-800">{trip.status}</span>
      </div>
      <dl className="mt-4 grid grid-cols-3 gap-3 text-sm">
        <div><dt className="text-slate-500">Tải</dt><dd className="font-semibold tabular-nums">{formatKg(trip.load_kg)}</dd></div>
        <div><dt className="text-slate-500">Quãng đường</dt><dd className="font-semibold tabular-nums">{formatKm(trip.distance_km)}</dd></div>
        <div><dt className="text-slate-500">Thời gian dự kiến</dt><dd className="font-semibold tabular-nums">{formatMinutes(trip.duration_min)}</dd></div>
      </dl>
      <ol className="mt-4 flex flex-wrap items-center gap-1.5 text-xs" aria-label={`Thứ tự giao chuyến ${trip.trip_code}`}>
        <li className="rounded bg-navy-900 px-2 py-1 font-semibold text-white">{trip.warehouse.code}</li>
        {trip.stops.map((stop) => (
          <li key={stop.code} className="flex items-center gap-1.5">
            <span className="text-slate-400" aria-hidden="true">→</span>
            <span className="rounded px-2 py-1 font-medium" style={{ background: `${color}1a`, color }}>{stop.sequence}. {stop.code}</span>
          </li>
        ))}
        <li className="flex items-center gap-1.5">
          <span className="text-slate-400" aria-hidden="true">→</span>
          <span className="rounded bg-navy-900 px-2 py-1 font-semibold text-white">{trip.warehouse.code}</span>
        </li>
      </ol>
      <p className="mt-3 text-xs text-slate-500">Chốt lúc {formatDateTime(trip.confirmed_at)} bởi {trip.confirmed_by}</p>
      {trip.driver ? (
        <p className="mt-1 text-sm text-slate-700">Tài xế: <strong>{trip.driver.display_name}</strong>
          <span className="text-xs text-slate-500"> · giao lúc {formatDateTime(trip.driver.assigned_at)} bởi {trip.driver.assigned_by}</span></p>
      ) : drivers ? <DriverAssignment trip={trip} drivers={drivers} /> : null}
    </article>
  );
}

export default function TripsPage() {
  const session = useSession().data;
  const canAssign = session ? levelOf(session, "F2") === "Sửa" : false;
  const query = useQuery({ queryKey: ["trips"], queryFn: () => api<Trip[]>("/trips") });
  const drivers = useQuery({ queryKey: ["trips", "drivers"], queryFn: () => api<DriverOption[]>("/trips/drivers"), enabled: canAssign });
  const groups = new Map<string, Trip[]>();
  query.data?.forEach((trip) => groups.set(trip.shift_date, [...(groups.get(trip.shift_date) ?? []), trip]));

  return (
    <div className="mx-auto max-w-7xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">Chuyến giao hàng</h1>
        <p className="mt-1 text-sm text-slate-500">Các chuyến được tạo khi Điều phối viên chốt phương án tuyến. Mã chuyến dùng chung để liên kết dữ liệu nhiệt độ và cảnh báo ở các bước sau.</p>
      </div>
      {query.isPending && <p className="text-sm text-slate-500">Đang tải...</p>}
      {query.isError && <p role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">{query.error.message}</p>}
      {query.isSuccess && query.data.length === 0 && (
        <div className="rounded-xl bg-white p-10 text-center shadow-sm ring-1 ring-slate-200">
          <h2 className="text-lg font-semibold text-slate-900">Chưa có chuyến giao hàng</h2>
          <p className="mt-1 text-sm text-slate-500">Chuyến được tạo khi phương án tuyến được chốt ở trang Lập tuyến.</p>
        </div>
      )}
      {[...groups.entries()].map(([day, trips]) => (
        <section key={day} className="space-y-3">
          <h2 className="text-base font-semibold text-slate-900">Ca ngày {formatDate(day)} · {trips.length} chuyến</h2>
          <div className="grid gap-4 lg:grid-cols-2 xl:grid-cols-3">
            {trips.map((trip, index) => <TripCard key={trip.trip_code} trip={trip} index={index} drivers={canAssign ? drivers.data ?? [] : undefined} />)}
          </div>
        </section>
      ))}
    </div>
  );
}
