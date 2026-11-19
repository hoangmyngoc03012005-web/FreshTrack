import { formatTemperature, formatTime } from "../../lib/format";
import type { DashboardTrip } from "../../lib/types";
import { currentStatus, NoDataNote } from "../alerts/NoData";
import { routeColor } from "../routing/colors";
import StatusBadge from "../telemetry/StatusBadge";

/** One card per trip of the shift; the colour swatch matches the trip's route on the map. */
export default function VehicleList({ trips, selected, onSelect }: { trips: DashboardTrip[]; selected: string | null; onSelect: (tripCode: string) => void }) {
  return (
    <ul className="space-y-2" aria-label="Xe và chuyến trong ca">
      {trips.map((trip, index) => {
        const active = trip.trip_code === selected;
        return (
          <li key={trip.trip_code}>
            <button type="button" onClick={() => onSelect(trip.trip_code)} aria-pressed={active}
              className={`w-full rounded-xl bg-white p-4 text-left shadow-sm ring-1 transition ${active ? "ring-2 ring-teal-600" : "ring-slate-200 hover:ring-slate-300"}`}>
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-2 font-semibold text-slate-900">
                  <span aria-hidden="true" className="inline-block h-3 w-3 rounded-full" style={{ background: routeColor(index) }} />
                  {trip.vehicle_code}
                </span>
                <span className={`text-lg font-semibold tabular-nums ${trip.no_data ? "text-slate-400" : "text-slate-900"}`}>
                  {trip.latest ? formatTemperature(trip.latest.temperature_c) : "—"}
                </span>
              </div>
              <div className="mt-2 flex items-center justify-between gap-2">
                <span className="text-xs text-slate-500">{trip.trip_code}</span>
                <StatusBadge status={currentStatus(trip.current_status, trip.latest?.status)} />
              </div>
              <p className="mt-1 text-xs text-slate-500">
                {trip.latest ? `Đo lúc ${formatTime(trip.latest.recorded_at)}` : "Chưa nhận bản ghi nhiệt độ"}
                {" · "}{trip.stops.length} điểm giao
              </p>
              {trip.no_data && <div className="mt-1"><NoDataNote period={trip.no_data} compact /></div>}
              {trip.open_alert_count > 0 && <p className="mt-1 text-xs font-semibold text-red-800">{trip.open_alert_count} cảnh báo đang mở</p>}
            </button>
          </li>
        );
      })}
    </ul>
  );
}
