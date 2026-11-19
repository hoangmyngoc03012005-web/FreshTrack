import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { api, ApiError } from "../../lib/api";
import { formatDate, formatDateTime, todayInVietnam, personName } from "../../lib/format";
import type { Plan, Readiness } from "../../lib/types";
import { IconTile } from "../Icon";

type Props = { plan: Plan; canConfirm: boolean; latestKey: unknown[] };

function Confirmed({ plan }: { plan: Plan }) {
  const confirmation = plan.confirmation!;
  return (
    <section className="rounded-xl bg-emerald-50 p-5 ring-1 ring-emerald-200">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="font-semibold text-emerald-900"><span aria-hidden="true">✓ </span>Đã chốt phương án {plan.plan_id} cho ca ngày {formatDate(confirmation.shift_date)}</p>
          <p className="mt-1 text-sm text-emerald-900">
            Chốt lúc {formatDateTime(confirmation.confirmed_at)} bởi {personName(confirmation.confirmed_by)}. Đã tạo {confirmation.trips.length} chuyến:{" "}
            {confirmation.trips.map((t) => t.trip_code).join(", ")}. Phương án đã khóa, không thể sửa.
          </p>
        </div>
        <Link to="/chuyen-giao-hang" className="rounded-lg bg-white px-4 py-2 text-sm font-semibold text-emerald-800 ring-1 ring-emerald-300 hover:bg-emerald-100">
          Xem chuyến giao hàng
        </Link>
      </div>
    </section>
  );
}

export default function ConfirmPanel({ plan, canConfirm, latestKey }: Props) {
  const queryClient = useQueryClient();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [shiftDate, setShiftDate] = useState(todayInVietnam());
  const [dialogOpen, setDialogOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const readiness = useQuery({
    queryKey: ["routing", "readiness", plan.plan_id, shiftDate],
    queryFn: () => api<Readiness>(`/routing/plans/${plan.plan_id}/readiness?shift_date=${shiftDate}`),
    enabled: canConfirm && !plan.confirmation && /^\d{4}-\d{2}-\d{2}$/.test(shiftDate),
  });

  const confirm = useMutation({
    mutationFn: () => api<Plan>(`/routing/plans/${plan.plan_id}/confirm`, "POST", { shift_date: shiftDate }),
    onSuccess: async (confirmed) => {
      setDialogOpen(false);
      queryClient.setQueryData(latestKey, { plan: confirmed });
      await queryClient.invalidateQueries({ queryKey: ["trips"] });
    },
    onError: (e) => {
      setDialogOpen(false);
      setError(e instanceof ApiError ? e.message : "Đã xảy ra lỗi. Vui lòng thử lại.");
      readiness.refetch();
    },
  });

  useEffect(() => {
    const dialog = dialogRef.current;
    if (dialogOpen && dialog && !dialog.open) dialog.showModal();
    if (!dialogOpen && dialog?.open) dialog.close();
  }, [dialogOpen]);

  if (plan.confirmation) return <Confirmed plan={plan} />;
  if (!canConfirm) {
    return (
      <p className="rounded-lg bg-slate-100 px-4 py-3 text-sm text-slate-700">
        Phương án {plan.plan_id} đang ở trạng thái <span className="font-semibold">đề xuất, chưa chốt</span>. Điều phối viên chốt phương án để tạo chuyến giao hàng.
      </p>
    );
  }

  const report = readiness.data;
  const issues = report ? [...report.conflicts, ...report.problems] : [];
  const vehicles = plan.routes.map((r) => r.vehicle_code);

  return (
    <section className="rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
      <h2 className="flex items-center gap-3 text-base font-semibold text-slate-900"><IconTile name="lock" size="sm" />Chốt phương án và tạo chuyến giao hàng</h2>
      <p className="mt-1 text-sm text-slate-500">
        Mỗi tuyến tạo một chuyến có mã riêng, gắn với đúng một xe. Mỗi xe tối đa 1 chuyến trong một ca. Sau khi chốt, phương án bị khóa.
      </p>
      <div className="mt-4 flex flex-wrap items-end gap-4">
        <div>
          <label htmlFor="shift-date" className="mb-1 block text-sm font-medium text-slate-700">Ca giao hàng (ngày)</label>
          <input id="shift-date" type="date" min={todayInVietnam()} value={shiftDate} onChange={(e) => { setShiftDate(e.target.value); setError(null); }}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus:border-teal-600 focus:ring-2 focus:ring-teal-600/25" />
        </div>
        <button type="button" disabled={!report?.ready || confirm.isPending} onClick={() => { setError(null); setDialogOpen(true); }}
          className="rounded-lg bg-teal-700 px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-teal-800 disabled:cursor-not-allowed disabled:opacity-50">
          Chốt phương án
        </button>
      </div>

      <div className="mt-4" aria-live="polite">
        {readiness.isFetching && <p className="text-sm text-slate-500">Đang kiểm tra điều kiện chốt...</p>}
        {!readiness.isFetching && report?.ready && (
          <p className="rounded-lg bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
            <span aria-hidden="true">✓ </span>Đủ điều kiện chốt: sẽ tạo {plan.routes.length} chuyến cho {vehicles.join(", ")} trong ca ngày {formatDate(shiftDate)}.
          </p>
        )}
        {!readiness.isFetching && issues.length > 0 && (
          <div role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">
            <p className="font-semibold">Chưa thể chốt phương án:</p>
            <ul className="mt-1 list-disc space-y-1 pl-5">{issues.map((issue) => <li key={issue}>{issue}</li>)}</ul>
          </div>
        )}
        {readiness.isError && <p role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">{readiness.error.message}</p>}
        {error && <p role="alert" className="mt-2 rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">{error}</p>}
      </div>

      <dialog ref={dialogRef} onClose={() => setDialogOpen(false)} aria-labelledby="confirm-title" className="m-auto w-[calc(100%-2rem)] max-w-md rounded-xl bg-white p-0 shadow-xl">
        <div className="space-y-4 p-6">
          <h3 id="confirm-title" className="text-lg font-semibold text-slate-900">Xác nhận chốt phương án {plan.plan_id}</h3>
          <ul className="space-y-1 text-sm text-slate-700">
            <li>Ca giao hàng: <span className="font-semibold">{formatDate(shiftDate)}</span></li>
            <li>Số chuyến tạo mới: <span className="font-semibold">{plan.routes.length}</span> ({vehicles.join(", ")})</li>
            {plan.unused_vehicles.length > 0 && <li>Không tạo chuyến cho xe không sử dụng: {plan.unused_vehicles.join(", ")}</li>}
          </ul>
          <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">Sau khi chốt, phương án và các tuyến không thể sửa.</p>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setDialogOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100">Hủy</button>
            <button type="button" disabled={confirm.isPending} onClick={() => confirm.mutate()} className="rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60">
              {confirm.isPending ? "Đang chốt..." : "Xác nhận chốt"}
            </button>
          </div>
        </div>
      </dialog>
    </section>
  );
}
