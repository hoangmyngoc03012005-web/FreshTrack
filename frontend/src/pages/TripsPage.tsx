import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { routeColor } from "../components/routing/colors";
import { api, ApiError } from "../lib/api";
import { formatDate, formatDateTime, formatKg, formatKm, formatMinutes, personName } from "../lib/format";
import { levelOf, useSession } from "../lib/session";
import type { DriverOption, Trip, TripProgress } from "../lib/types";
import Icon, { IconTile, PageHeading, type IconName } from "../components/Icon";

/** Progress of a trip as returned by the backend (`progress`), with an icon and its name (never colour alone).
 * The backend value "Đã chốt" means confirmed but not started, so it is shown as "Chưa xuất phát"; the confirmation
 * status itself stays visible on the card's confirmation line. */
const PROGRESS: Record<TripProgress, { label: string; icon: IconName; badge: string }> = {
  "Đã chốt": { label: "Chưa xuất phát", icon: "clock", badge: "bg-slate-100 text-slate-700 ring-slate-300" },
  "Đang giao": { label: "Đang giao", icon: "truck", badge: "bg-sky-50 text-sky-800 ring-sky-300" },
  "Hoàn thành": { label: "Hoàn thành", icon: "checkCircle", badge: "bg-emerald-50 text-emerald-800 ring-emerald-300" },
};

export function progressOf(trip: Trip): TripProgress {
  return trip.progress ?? "Đã chốt";
}

function ProgressBadge({ trip }: { trip: Trip }) {
  const style = PROGRESS[progressOf(trip)];
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-semibold ring-1 ring-inset ${style.badge}`}>
      <Icon name={style.icon} className="size-3.5" />
      {style.label}
    </span>
  );
}

/** FR17 (P2.6): the Coordinator assigns a driver to a confirmed trip, once (changing it is not specified).
 * `drivers` are the drivers still free on the trip's shift (one trip per driver per shift, checked again by the API). */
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
        {drivers.map((d) => <option key={d.user_id} value={d.user_id}>{personName(d.display_name)} ({d.user_id})</option>)}
      </select>
      <button type="button" disabled={!choice || assign.isPending} onClick={() => assign.mutate()}
        className="inline-flex items-center gap-2 rounded-lg bg-teal-700 px-3 py-1.5 font-semibold text-white hover:bg-teal-800 disabled:opacity-60">
        <Icon name="user" className="size-4" />
        Giao chuyến
      </button>
      {drivers.length === 0 && <p className="w-full text-slate-500">Không còn tài xế khả dụng trong ca này (mỗi tài xế chỉ nhận 1 chuyến trong một ca).</p>}
      {assign.isError && <p role="alert" className="w-full text-red-800">{assign.error instanceof ApiError ? assign.error.message : String(assign.error)}</p>}
    </div>
  );
}

export function TripCard({ trip, index, drivers, actions }: { trip: Trip; index: number; drivers?: DriverOption[]; actions?: ReactNode }) {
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
        <ProgressBadge trip={trip} />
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
      <p className="mt-3 text-xs text-slate-500">Trạng thái chốt: {trip.status} · lúc {formatDateTime(trip.confirmed_at)} bởi {personName(trip.confirmed_by)}</p>
      {trip.driver ? (
        <p className="mt-1 text-sm text-slate-700">Tài xế: <strong>{personName(trip.driver.display_name)}</strong>
          <span className="text-xs text-slate-500"> · giao lúc {formatDateTime(trip.driver.assigned_at)} bởi {personName(trip.driver.assigned_by)}</span></p>
      ) : drivers ? <DriverAssignment trip={trip} drivers={drivers} /> : null}
      {(trip.started_at || trip.completed_at) && (
        <p className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-sm text-slate-700">
          {trip.started_at && <span className="inline-flex items-center gap-1.5"><Icon name="truck" className="size-4 text-slate-400" />Xuất phát lúc {formatDateTime(trip.started_at)}</span>}
          {trip.completed_at && <span className="inline-flex items-center gap-1.5"><Icon name="checkCircle" className="size-4 text-slate-400" />Hoàn thành lúc {formatDateTime(trip.completed_at)}</span>}
        </p>
      )}
      {actions}
    </article>
  );
}

type Filter = "all" | TripProgress;
const FILTERS: { key: Filter; label: string }[] = [
  { key: "all", label: "Tất cả" },
  { key: "Đã chốt", label: "Chưa xuất phát" },
  { key: "Đang giao", label: "Đang giao" },
  { key: "Hoàn thành", label: "Hoàn thành" },
];

/** One shift: its trips, and (for the Coordinator) the drivers still free on that shift. */
function ShiftSection({ day, trips, canAssign }: { day: string; trips: Trip[]; canAssign: boolean }) {
  const drivers = useQuery({
    queryKey: ["trips", "drivers", day],
    queryFn: () => api<DriverOption[]>(`/trips/drivers?shift_date=${day}`),
    enabled: canAssign,
  });
  return (
    <section className="space-y-3">
      <h2 className="flex items-center gap-3 text-base font-semibold text-slate-900"><IconTile name="calendar" size="sm" />Ca ngày {formatDate(day)} · {trips.length} chuyến</h2>
      <div className="grid gap-4 lg:grid-cols-2 xl:grid-cols-3">
        {trips.map((trip, index) => <TripCard key={trip.trip_code} trip={trip} index={index} drivers={canAssign ? drivers.data ?? [] : undefined} />)}
      </div>
    </section>
  );
}

export default function TripsPage() {
  const session = useSession().data;
  const canAssign = session ? levelOf(session, "F2") === "Sửa" : false;
  const query = useQuery({ queryKey: ["trips"], queryFn: () => api<Trip[]>("/trips") });
  const [filter, setFilter] = useState<Filter>("all");
  const all = query.data ?? [];
  const count = (key: Filter) => (key === "all" ? all.length : all.filter((t) => progressOf(t) === key).length);
  const groups = new Map<string, Trip[]>();
  all.filter((t) => filter === "all" || progressOf(t) === filter)
    .forEach((trip) => groups.set(trip.shift_date, [...(groups.get(trip.shift_date) ?? []), trip]));

  return (
    <div className="mx-auto max-w-360 space-y-5">
      <PageHeading icon="truck" title={<>Chuyến giao hàng</>}>
        Các chuyến được tạo khi Điều phối viên chốt phương án tuyến. Tài xế được giao chuyến bấm bắt đầu và hoàn thành chuyến.
      </PageHeading>
      {query.isPending && <p className="text-sm text-slate-500">Đang tải...</p>}
      {query.isError && <p role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">{query.error.message}</p>}
      {query.isSuccess && all.length === 0 && (
        <div className="rounded-xl bg-white p-10 text-center shadow-sm ring-1 ring-slate-200">
          <h2 className="text-lg font-semibold text-slate-900">Chưa có chuyến giao hàng</h2>
          <p className="mt-1 text-sm text-slate-500">Chuyến được tạo khi phương án tuyến được chốt ở trang Lập tuyến.</p>
        </div>
      )}
      {all.length > 0 && (
        <div role="tablist" aria-label="Lọc theo trạng thái chuyến" className="flex gap-1 overflow-x-auto overflow-y-hidden border-b border-slate-200">
          {FILTERS.map(({ key, label }) => (
            <button key={key} type="button" role="tab" aria-selected={filter === key} onClick={() => setFilter(key)}
              className={`-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium ${filter === key ? "border-teal-700 text-teal-800" : "border-transparent text-slate-500 hover:text-slate-800"}`}>
              {label} ({count(key)})
            </button>
          ))}
        </div>
      )}
      {query.isSuccess && all.length > 0 && groups.size === 0 && (
        <p className="rounded-xl bg-white p-8 text-center text-sm text-slate-500 shadow-sm ring-1 ring-slate-200">Không có chuyến nào ở trạng thái này.</p>
      )}
      {[...groups.entries()].map(([day, trips]) => <ShiftSection key={day} day={day} trips={trips} canAssign={canAssign} />)}
    </div>
  );
}
