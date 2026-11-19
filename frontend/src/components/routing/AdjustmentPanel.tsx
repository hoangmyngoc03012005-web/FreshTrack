import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { api, ApiError } from "../../lib/api";
import { formatKg, formatKm, formatMinutes } from "../../lib/format";
import type { AdjustLayout, AdjustmentPreview, Plan } from "../../lib/types";
import { versionsKey } from "./VersionsPanel";
import { IconTile } from "../Icon";

type Props = { plan: Plan; latestKey: unknown[] };

/** The layout currently in effect: every vehicle of the plan (unused ones with no stores), sorted by code. */
function layoutOf(plan: Plan): AdjustLayout {
  const used = plan.routes.map((r) => ({ vehicle_code: r.vehicle_code, stops: r.stops.map((s) => s.code) }));
  const unused = plan.unused_vehicles.map((code) => ({ vehicle_code: code, stops: [] as string[] }));
  return [...used, ...unused].sort((a, b) => a.vehicle_code.localeCompare(b.vehicle_code));
}

const signature = (layout: AdjustLayout) => JSON.stringify(layout);

/** Message for an adjustment API error. 401 is handled for the whole app (back to the login page). */
function describe(error: unknown): string {
  if (!(error instanceof ApiError)) return "Đã xảy ra lỗi. Vui lòng thử lại.";
  switch (error.status) {
    case 403: return "Vai trò của bạn không có quyền điều chỉnh tuyến.";
    case 404: return "Không tìm thấy phương án tuyến. Phương án có thể đã bị thay thế, hãy tải lại trang.";
    case 409: return `Không thể điều chỉnh: ${error.message}`;
    case 422: return `Bố trí không hợp lệ: ${error.message}`;
    default: return error.message;
  }
}

const BUTTON = "rounded border border-slate-300 px-1.5 py-0.5 text-xs text-slate-700 hover:bg-slate-100 disabled:opacity-40";

/** FR04 (P2.3, US04): the Coordinator changes the delivery order or moves stores between vehicles,
 * previews the result computed by the backend and saves it as the "Đã điều chỉnh" version. */
export default function AdjustmentPanel({ plan, latestKey }: Props) {
  const queryClient = useQueryClient();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const [layout, setLayout] = useState<AdjustLayout>(() => layoutOf(plan));
  const [preview, setPreview] = useState<{ signature: string; result: AdjustmentPreview } | null>(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const demand = new Map(plan.routes.flatMap((r) => r.stops.map((s) => [s.code, s.demand_kg] as const)));
  const current = signature(layout);
  const fresh = preview !== null && preview.signature === current;
  const changed = current !== signature(layoutOf(plan));

  useEffect(() => {
    const dialog = dialogRef.current;
    if (dialogOpen && dialog && !dialog.open) dialog.showModal();
    if (!dialogOpen && dialog?.open) dialog.close();
  }, [dialogOpen]);

  const refreshAfterConflict = async (e: unknown) => {
    if (e instanceof ApiError && (e.status === 404 || e.status === 409)) {
      await queryClient.invalidateQueries({ queryKey: latestKey });
    }
  };

  const runPreview = useMutation({
    mutationFn: (sent: AdjustLayout) =>
      api<AdjustmentPreview>(`/routing/plans/${plan.plan_id}/adjustment/preview`, "POST", { routes: sent }),
    onSuccess: (result, sent) => setPreview({ signature: signature(sent), result }),
    onError: async (e) => { setPreview(null); setError(describe(e)); await refreshAfterConflict(e); },
  });

  const save = useMutation({
    mutationFn: (sent: AdjustLayout) => api<Plan>(`/routing/plans/${plan.plan_id}/adjustment`, "PUT", { routes: sent }),
    onSuccess: async (saved) => {
      setDialogOpen(false);
      setPreview(null);
      setLayout(layoutOf(saved));
      setNotice(`Đã lưu bản điều chỉnh cho phương án ${saved.plan_id}. Bản đã điều chỉnh hiện là phiên bản hiệu lực; bản đề xuất gốc được giữ nguyên.`);
      queryClient.setQueryData(latestKey, { plan: saved });
      await queryClient.invalidateQueries({ queryKey: versionsKey(saved.plan_id) });
      await queryClient.invalidateQueries({ queryKey: ["routing", "readiness"] });
    },
    onError: async (e) => { setDialogOpen(false); setError(describe(e)); await refreshAfterConflict(e); },
  });

  const edit = (next: AdjustLayout) => { setLayout(next); setError(null); setNotice(null); };
  const moveWithin = (vehicle: string, index: number, step: -1 | 1) =>
    edit(layout.map((row) => {
      if (row.vehicle_code !== vehicle) return row;
      const stops = [...row.stops];
      [stops[index], stops[index + step]] = [stops[index + step], stops[index]];
      return { ...row, stops };
    }));
  const moveTo = (store: string, target: string) =>
    edit(layout.map((row) => {
      const stops = row.stops.filter((code) => code !== store);
      return row.vehicle_code === target ? { ...row, stops: [...stops, store] } : { ...row, stops };
    }));

  if (plan.confirmation) {
    return (
      <div className="space-y-2">
        {error && <p role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">{error}</p>}
        <p className="rounded-lg bg-slate-100 px-4 py-3 text-sm text-slate-700">
          Phương án {plan.plan_id} đã chốt nên không thể điều chỉnh tuyến.
        </p>
      </div>
    );
  }

  const result = fresh ? preview.result : null;
  const resultBy = new Map((result?.routes ?? []).map((r) => [r.vehicle_code, r]));

  return (
    <section aria-labelledby="adjust-title" className="rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="adjust-title" className="flex items-center gap-3 text-base font-semibold text-slate-900"><IconTile name="pencil" size="sm" />Điều chỉnh tuyến</h2>
          <p className="mt-1 text-sm text-slate-500">
            Đổi thứ tự điểm giao hoặc chuyển cửa hàng giữa các xe, xem trước kết quả do hệ thống tính rồi lưu thành bản đã điều chỉnh.
            Tuyến vượt tải trọng không được lưu và không được chốt.
          </p>
        </div>
        <button type="button" onClick={() => { setOpen((v) => !v); setError(null); }} aria-expanded={open}
          className="rounded-lg border border-teal-700 px-4 py-2 text-sm font-semibold text-teal-800 hover:bg-teal-50">
          {open ? "Đóng điều chỉnh" : "Điều chỉnh tuyến"}
        </button>
      </div>

      {notice && <p role="status" className="mt-4 rounded-lg bg-emerald-50 px-4 py-3 text-sm text-emerald-900">{notice}</p>}
      {error && <p role="alert" className="mt-4 rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">{error}</p>}

      {open && (
        <div className="mt-4 space-y-4">
          <div className="grid gap-4 md:grid-cols-2">
            {layout.map((row) => {
              const computed = resultBy.get(row.vehicle_code);
              const over = computed ? computed.load_kg > computed.capacity_kg : false;
              return (
                <div key={row.vehicle_code} data-adjust-vehicle={row.vehicle_code}
                  className={`rounded-lg p-4 ring-1 ${over ? "bg-red-50 ring-red-300" : "ring-slate-200"}`}>
                  <h3 className="font-semibold text-slate-900">
                    {row.vehicle_code}
                    {row.stops.length === 0 && <span className="ml-2 text-xs font-normal text-slate-500">không sử dụng</span>}
                  </h3>
                  {computed && (
                    <p className={`mt-1 text-xs tabular-nums ${over ? "font-semibold text-red-800" : "text-slate-600"}`} data-testid={`preview-${row.vehicle_code}`}>
                      Tải {formatKg(computed.load_kg)} / {formatKg(computed.capacity_kg)} · {formatKm(computed.distance_km)} · {formatMinutes(computed.duration_min)}
                    </p>
                  )}
                  {row.stops.length > 0 && (
                    <ol className="mt-3 space-y-1.5" aria-label={`Điểm giao của xe ${row.vehicle_code}`}>
                      {row.stops.map((code, index) => (
                        <li key={code} className="flex flex-wrap items-center gap-2 text-sm">
                          <span className="w-6 text-right tabular-nums text-slate-500">{index + 1}.</span>
                          <span className="min-w-16 font-medium text-slate-900">{code}</span>
                          <span className="text-xs text-slate-500">{demand.has(code) ? formatKg(demand.get(code) ?? 0) : ""}</span>
                          <button type="button" className={BUTTON} disabled={index === 0} onClick={() => moveWithin(row.vehicle_code, index, -1)}
                            aria-label={`Đưa ${code} lên trước`}>↑</button>
                          <button type="button" className={BUTTON} disabled={index === row.stops.length - 1} onClick={() => moveWithin(row.vehicle_code, index, 1)}
                            aria-label={`Đưa ${code} xuống sau`}>↓</button>
                          <label className="sr-only" htmlFor={`move-${code}`}>Chuyển {code} sang xe</label>
                          <select id={`move-${code}`} value={row.vehicle_code} onChange={(e) => moveTo(code, e.target.value)}
                            className="rounded border border-slate-300 px-1.5 py-0.5 text-xs">
                            {layout.map((target) => <option key={target.vehicle_code} value={target.vehicle_code}>{target.vehicle_code}</option>)}
                          </select>
                        </li>
                      ))}
                    </ol>
                  )}
                </div>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button type="button" disabled={runPreview.isPending} onClick={() => { setError(null); setNotice(null); runPreview.mutate(layout); }}
              className="rounded-lg bg-slate-800 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-900 disabled:opacity-60">
              {runPreview.isPending ? "Đang tính..." : "Xem trước"}
            </button>
            <button type="button" disabled={!result?.can_save || save.isPending} onClick={() => { setError(null); setDialogOpen(true); }}
              className="rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:cursor-not-allowed disabled:opacity-50">
              Lưu bản điều chỉnh
            </button>
            <button type="button" disabled={!changed} onClick={() => { edit(layoutOf(plan)); setPreview(null); }}
              className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50">
              Bỏ thay đổi chưa lưu
            </button>
          </div>

          <div aria-live="polite" className="space-y-2">
            {preview && !fresh && (
              <p className="rounded-lg bg-amber-50 px-4 py-3 text-sm text-amber-900">Bố trí đã thay đổi sau lần xem trước. Bấm “Xem trước” để tính lại trước khi lưu.</p>
            )}
            {!preview && <p className="text-sm text-slate-500">Bấm “Xem trước” để hệ thống tính tải, quãng đường và thời gian của bố trí này.</p>}
            {result && result.overloads.length > 0 && (
              <div role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">
                <p className="font-semibold">Cảnh báo vượt tải, không thể lưu và không thể chốt:</p>
                <ul className="mt-1 list-disc space-y-1 pl-5">{result.overloads.map((o) => <li key={o}>{o}</li>)}</ul>
              </div>
            )}
            {result?.can_save && (
              <p className="rounded-lg bg-emerald-50 px-4 py-3 text-sm text-emerald-900" data-testid="preview-totals">
                Bố trí hợp lệ: tổng {formatKm(result.total_distance_km)}, tuyến dài nhất {formatMinutes(result.longest_duration_min)}, tổng tải {formatKg(result.total_load_kg)}
                {result.unused_vehicles.length > 0 && `; không dùng: ${result.unused_vehicles.join(", ")}`}. Có thể lưu.
              </p>
            )}
          </div>
        </div>
      )}

      <dialog ref={dialogRef} onClose={() => setDialogOpen(false)} aria-labelledby="adjust-confirm-title" className="m-auto w-[calc(100%-2rem)] max-w-md rounded-xl bg-white p-0 shadow-xl">
        <div className="space-y-4 p-6">
          <h3 id="adjust-confirm-title" className="text-lg font-semibold text-slate-900">Lưu bản điều chỉnh cho phương án {plan.plan_id}?</h3>
          <ul className="space-y-1 text-sm text-slate-700">
            <li>Bản đã điều chỉnh sẽ thay thế bản điều chỉnh trước đó (nếu có) và trở thành phiên bản hiệu lực khi chốt.</li>
            <li>Bản đề xuất gốc được giữ nguyên để đối chiếu; KPI vẫn tính trên bản đề xuất gốc.</li>
          </ul>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setDialogOpen(false)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100">Hủy</button>
            <button type="button" disabled={save.isPending || !fresh} onClick={() => save.mutate(layout)}
              className="rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60">
              {save.isPending ? "Đang lưu..." : "Xác nhận lưu"}
            </button>
          </div>
        </div>
      </dialog>
    </section>
  );
}
