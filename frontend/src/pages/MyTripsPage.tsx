import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, ApiError } from "../lib/api";
import { formatDate, formatTemperature, formatTime, formatTimestamp } from "../lib/format";
import type { DriverNotification, Trip } from "../lib/types";
import { progressOf, TripCard } from "./TripsPage";
import Icon, { IconTile, PageHeading } from "../components/Icon";

const REFRESH_MS = 5000;

/** Step 13: the assigned driver moves the trip Đã chốt -> Đang giao -> Hoàn thành (the backend checks it again). */
function TripActions({ trip }: { trip: Trip }) {
  const queryClient = useQueryClient();
  const progress = progressOf(trip);
  const step = useMutation({
    mutationFn: (action: "start" | "complete") => api<Trip>(`/driver/trips/${trip.trip_code}/${action}`, "POST"),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["driver"] }),
  });
  if (progress === "Hoàn thành") return null;
  const action = progress === "Đã chốt" ? "start" : "complete";
  const label = action === "start" ? "Bắt đầu chuyến" : "Hoàn thành chuyến";
  const question = action === "start"
    ? `Xác nhận bắt đầu chuyến ${trip.trip_code}? Trạng thái sẽ chuyển sang Đang giao.`
    : `Xác nhận đã hoàn thành chuyến ${trip.trip_code}? Sau khi hoàn thành không thể thay đổi lại.`;
  return (
    <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-slate-200 pt-4">
      <button type="button" disabled={step.isPending} onClick={() => { if (window.confirm(question)) step.mutate(action); }}
        className="inline-flex items-center gap-2 rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60">
        <Icon name={action === "start" ? "truck" : "checkCircle"} className="size-4" />
        {step.isPending ? "Đang lưu..." : label}
      </button>
      {step.isError && <p role="alert" className="text-sm text-red-800">{step.error instanceof ApiError ? step.error.message : String(step.error)}</p>}
    </div>
  );
}

/** FR17 / US15: the driver's own trips (delivery order, expected time) and Critical alert notifications. */
export default function MyTripsPage() {
  const queryClient = useQueryClient();
  const trips = useQuery({ queryKey: ["driver", "trips"], queryFn: () => api<Trip[]>("/driver/trips"), refetchInterval: REFRESH_MS });
  const notes = useQuery({ queryKey: ["driver", "notifications"], queryFn: () => api<DriverNotification[]>("/driver/notifications"), refetchInterval: REFRESH_MS });
  const ack = useMutation({
    mutationFn: (code: string) => api<DriverNotification>(`/driver/notifications/${code}/ack`, "POST"),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["driver"] }),
  });
  const waiting = notes.data?.filter((n) => !n.driver_ack_at) ?? [];

  return (
    <div className="mx-auto max-w-360 space-y-5">
      <PageHeading icon="clipboard" title={<>Chuyến của tôi</>}>
        Chuyến được Điều phối viên giao cho bạn và thông báo khi xe có cảnh báo nhiệt độ Critical. Tự cập nhật mỗi 5 giây.
      </PageHeading>

      <section aria-labelledby="h-notes" className="overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-slate-200">
        <h2 id="h-notes" className="flex items-center gap-3 px-4 py-3 text-base font-semibold text-slate-900"><IconTile name="bell" size="sm" />
          Thông báo cảnh báo Critical {waiting.length > 0 && <span className="ml-1 rounded-full bg-red-600 px-2 py-0.5 text-xs font-semibold text-white">{waiting.length} chưa xác nhận</span>}
        </h2>
        {notes.isError && <p role="alert" className="border-t border-slate-200 px-4 py-3 text-sm text-red-800">{notes.error.message}</p>}
        {notes.isSuccess && notes.data.length === 0 && <p className="border-t border-slate-200 px-4 py-4 text-sm text-slate-500">Chưa có thông báo.</p>}
        <ul>
          {notes.data?.map((note) => (
            <li key={note.alert_code} className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 px-4 py-3">
              <div className="text-sm text-slate-700">
                <p className="font-semibold text-red-800">■ Critical · {note.alert_code} · Xe {note.vehicle_code} · {note.trip_code}</p>
                <p>
                  {note.temperature_c !== null && <>Nhiệt độ <strong className="tabular-nums">{formatTemperature(note.temperature_c)}</strong></>}
                  {note.reading_recorded_at && <> lúc {formatTime(note.reading_recorded_at)}</>} · phát sinh {formatTimestamp(note.raised_at)}.
                  Kiểm tra thùng lạnh tại chỗ.
                </p>
              </div>
              {note.driver_ack_at ? (
                <span className="inline-flex items-center gap-1.5 text-sm text-emerald-800"><Icon name="checkCircle" className="size-4" />Đã xác nhận lúc {formatTime(note.driver_ack_at)}</span>
              ) : (
                <button type="button" disabled={ack.isPending} onClick={() => ack.mutate(note.alert_code)}
                  className="inline-flex items-center gap-2 rounded-lg bg-teal-700 px-3 py-1.5 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60">
                  <Icon name="check" className="size-4" />
                  Đã nhận thông báo
                </button>
              )}
            </li>
          ))}
        </ul>
        {ack.isError && <p role="alert" className="border-t border-slate-200 px-4 py-2 text-sm text-red-800">{ack.error instanceof ApiError ? ack.error.message : String(ack.error)}</p>}
      </section>

      {trips.isPending && <p className="text-sm text-slate-500">Đang tải...</p>}
      {trips.isError && <p role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">{trips.error.message}</p>}
      {trips.isSuccess && trips.data.length === 0 && (
        <div className="rounded-xl bg-white p-10 text-center shadow-sm ring-1 ring-slate-200">
          <h2 className="text-lg font-semibold text-slate-900">Chưa có chuyến được giao</h2>
          <p className="mt-1 text-sm text-slate-500">Chuyến sẽ hiện ở đây khi Điều phối viên giao cho bạn.</p>
        </div>
      )}
      {trips.data?.map((trip, index) => (
        <section key={trip.trip_code} className="space-y-2">
          <h2 className="flex items-center gap-3 text-base font-semibold text-slate-900"><IconTile name="calendar" size="sm" />Ca ngày {formatDate(trip.shift_date)}</h2>
          <TripCard trip={trip} index={index} actions={<TripActions trip={trip} />} />
        </section>
      ))}
    </div>
  );
}
