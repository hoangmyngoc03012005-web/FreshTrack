import { useQuery } from "@tanstack/react-query";

import { api, ApiError } from "../../lib/api";
import { formatKg, formatKm, formatMinutes } from "../../lib/format";
import type { PlanRoute, PlanVersion, PlanVersions } from "../../lib/types";
import { IconTile } from "../Icon";

export const versionsKey = (planId: string) => ["routing", "versions", planId];

const ORIGINAL = "Đề xuất gốc";

function order(route: PlanRoute | undefined, warehouse: string): string {
  return route ? [warehouse, ...route.stops.map((s) => s.code), warehouse].join(" → ") : "Không sử dụng";
}

function Totals({ version }: { version: PlanVersion }) {
  return (
    <span className="tabular-nums">
      {formatKm(version.total_distance_km)} · dài nhất {formatMinutes(version.longest_duration_min)} · {formatKg(version.total_load_kg)}
    </span>
  );
}

function Badge({ effective }: { effective: boolean }) {
  return effective ? (
    <span className="ml-2 rounded-full bg-teal-100 px-2 py-0.5 text-xs font-semibold text-teal-800">Đang hiệu lực</span>
  ) : null;
}

/** FR04, AC 04-3 / TC10: the original proposal and the adjusted version side by side (data from the backend). */
export default function VersionsPanel({ planId, warehouse }: { planId: string; warehouse: string }) {
  const versions = useQuery({ queryKey: versionsKey(planId), queryFn: () => api<PlanVersions>(`/routing/plans/${planId}/versions`) });

  if (versions.isPending) return <p className="text-sm text-slate-500">Đang tải các phiên bản tuyến...</p>;
  if (versions.isError) {
    const status = versions.error instanceof ApiError ? versions.error.status : 0;
    return (
      <p role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">
        {status === 403 ? "Vai trò của bạn không được xem các phiên bản tuyến." : status === 404 ? "Không tìm thấy phương án tuyến." : versions.error.message}
      </p>
    );
  }

  const data = versions.data;
  const originalEffective = data.effective === ORIGINAL;
  const vehicles = [...new Set([
    ...data.original.routes.map((r) => r.vehicle_code), ...data.original.unused_vehicles,
    ...(data.adjusted?.routes.map((r) => r.vehicle_code) ?? []),
  ])].sort();
  const byVehicle = (version: PlanVersion | null) => new Map((version?.routes ?? []).map((r) => [r.vehicle_code, r]));
  const original = byVehicle(data.original);
  const adjusted = byVehicle(data.adjusted);

  return (
    <section aria-labelledby="versions-title" className="rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
      <h2 id="versions-title" className="flex items-center gap-3 text-base font-semibold text-slate-900"><IconTile name="layers" size="sm" />Phiên bản tuyến</h2>
      <p className="mt-1 text-sm text-slate-600">
        Phiên bản hiệu lực: <strong data-testid="effective-version">{data.effective}</strong>
        {originalEffective && !data.adjusted && " (chưa có bản điều chỉnh)"}. Khi chốt, hệ thống tạo chuyến từ phiên bản hiệu lực.
        Bản đề xuất gốc luôn được giữ nguyên; KPI so sánh với baseline tính trên bản đề xuất gốc.
      </p>

      <div className="mt-4 overflow-x-auto">
        <table className="w-full min-w-[640px] text-left text-sm" aria-label="Đối chiếu bản đề xuất gốc và bản đã điều chỉnh">
          <thead className="text-xs uppercase text-slate-500">
            <tr>
              <th scope="col" className="py-2 pr-3">Xe</th>
              <th scope="col" className="py-2 pr-3">Đề xuất gốc<Badge effective={originalEffective} /></th>
              <th scope="col" className="py-2">Đã điều chỉnh<Badge effective={!originalEffective} /></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {vehicles.map((vehicle) => {
              const a = original.get(vehicle);
              const b = adjusted.get(vehicle);
              return (
                <tr key={vehicle} data-vehicle={vehicle}>
                  <th scope="row" className="py-2 pr-3 font-semibold text-slate-900">{vehicle}</th>
                  <td className="py-2.5 pr-3 align-top">
                    <p className="text-slate-800">{order(a, warehouse)}</p>
                    {a && <p className="text-xs tabular-nums text-slate-500">{formatKg(a.load_kg)} · {formatKm(a.distance_km)} · {formatMinutes(a.duration_min)}</p>}
                  </td>
                  <td className="py-2.5 align-top">
                    {data.adjusted ? (
                      <>
                        <p className="text-slate-800">{order(b, warehouse)}</p>
                        {b && <p className="text-xs tabular-nums text-slate-500">{formatKg(b.load_kg)} · {formatKm(b.distance_km)} · {formatMinutes(b.duration_min)}</p>}
                      </>
                    ) : (
                      <p className="text-slate-400">Chưa có</p>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
          <tfoot className="border-t border-slate-200 text-slate-700">
            <tr>
              <th scope="row" className="py-2 pr-3">Tổng</th>
              <td className="py-2.5 pr-3"><Totals version={data.original} /></td>
              <td className="py-2.5">{data.adjusted ? <Totals version={data.adjusted} /> : "—"}</td>
            </tr>
          </tfoot>
        </table>
      </div>
    </section>
  );
}
