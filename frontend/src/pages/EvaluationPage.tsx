import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import KpiCompare, { BASELINE_COLOR, CVRP_COLOR } from "../components/evaluation/KpiCompare";
import RouteMap, { type MapPlan } from "../components/routing/RouteMap";
import { api, ApiError } from "../lib/api";
import { formatDateTime, formatKg, formatKm, formatMinutes } from "../lib/format";
import { levelOf, useSession } from "../lib/session";
import type { BaselineRoute, Comparison, Evaluation, PlanRoute } from "../lib/types";

const KEY = ["evaluation", "latest"];
type View = "baseline" | "cvrp";
const pct = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

function RouteTable({ title, color, routes, warehouse }: { title: string; color: string; routes: (PlanRoute | BaselineRoute)[]; warehouse: string }) {
  return (
    <section className="overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-slate-200">
      <h3 className="flex items-center gap-2 p-5 pb-3 font-semibold text-slate-900">
        <span className="size-3 rounded-sm" style={{ background: color }} aria-hidden="true" />
        {title}
      </h3>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th scope="col" className="px-5 py-2.5 font-semibold">Xe</th>
              <th scope="col" className="px-5 py-2.5 font-semibold">Thứ tự giao</th>
              <th scope="col" className="px-5 py-2.5 text-right font-semibold">Tải</th>
              <th scope="col" className="px-5 py-2.5 text-right font-semibold">Quãng đường</th>
              <th scope="col" className="px-5 py-2.5 text-right font-semibold">Thời gian</th>
            </tr>
          </thead>
          <tbody>
            {routes.map((route) => (
              <tr key={route.route_id} className="border-t border-slate-200 align-top">
                <td className="whitespace-nowrap px-5 py-3 font-medium text-slate-900">{route.vehicle_code}</td>
                <td className="min-w-64 px-5 py-3 text-slate-600">
                  {[warehouse, ...route.stops.map((s) => s.code), warehouse].join(" → ")}
                </td>
                <td className="whitespace-nowrap px-5 py-3 text-right tabular-nums">{formatKg(route.load_kg)}</td>
                <td className="whitespace-nowrap px-5 py-3 text-right tabular-nums">{formatKm(route.distance_km)}</td>
                <td className="whitespace-nowrap px-5 py-3 text-right tabular-nums">{formatMinutes(route.duration_min)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Conclusion({ comparison }: { comparison: Comparison }) {
  const { distance, time } = comparison;
  return comparison.kpi_met ? (
    <div className="rounded-xl bg-emerald-50 p-5 ring-1 ring-emerald-200">
      <p className="font-semibold text-emerald-900"><span aria-hidden="true">✓ </span>Đạt KPI theo BRULE04</p>
      <p className="mt-1 text-sm text-emerald-900">Tổng quãng đường giảm ≥ 10% và thời gian hoàn thành phân phối giảm ≥ 15% so với baseline.</p>
    </div>
  ) : (
    <div className="rounded-xl bg-red-50 p-5 ring-1 ring-red-200">
      <p className="font-semibold text-red-900"><span aria-hidden="true">✕ </span>Chưa đạt KPI theo BRULE04</p>
      <p className="mt-1 text-sm text-red-900">
        Tổng quãng đường giảm {pct.format(distance.reduction_pct)}% (cần ≥ {distance.target_pct}%), thời gian hoàn thành phân phối giảm{" "}
        {pct.format(time.reduction_pct)}% (cần ≥ {time.target_pct}%). Kết quả được tính đúng công thức trên dữ liệu hiện có, không điều chỉnh.
      </p>
    </div>
  );
}

export default function EvaluationPage() {
  const { data: session } = useSession();
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: KEY, queryFn: () => api<Evaluation>("/evaluation/latest") });
  const [view, setView] = useState<View>("cvrp");
  const [selected, setSelected] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = useMutation({
    mutationFn: (planId: string) => api<Comparison>("/evaluation/comparisons", "POST", { plan_id: planId }),
    onSuccess: (comparison) => queryClient.setQueryData<Evaluation>(KEY, (old) => (old ? { ...old, comparison } : old)),
    onError: (e) => setError(e instanceof ApiError ? e.message : "Đã xảy ra lỗi. Vui lòng thử lại."),
  });

  if (!session) return null;
  const canRun = levelOf(session, "F3") === "Xử lý";
  const plan = query.data?.plan ?? null;
  const comparison = query.data?.comparison ?? null;
  const mapPlan: MapPlan | null = plan && (view === "cvrp" || !comparison ? plan : { warehouse: plan.warehouse, routes: comparison.baseline_routes });

  return (
    <div className="mx-auto max-w-7xl space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Đánh giá hiệu quả tuyến</h1>
          <p className="mt-1 text-sm text-slate-500">So sánh phương án tối ưu CVRP với phương án điều phối thủ công mô phỏng (baseline) trên cùng bộ dữ liệu.</p>
        </div>
        {comparison && (
          <a href={`/api/evaluation/comparisons/${comparison.comparison_id}/export`} download className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-100">
            Xuất bảng so sánh (CSV)
          </a>
        )}
      </div>

      {error && <p role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">{error}</p>}
      {query.isPending && <p className="text-sm text-slate-500">Đang tải...</p>}
      {query.isError && <p role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">{query.error.message}</p>}

      {query.isSuccess && !plan && (
        <div className="rounded-xl bg-white p-10 text-center shadow-sm ring-1 ring-slate-200">
          <h2 className="text-lg font-semibold text-slate-900">Chưa có phương án tuyến</h2>
          <p className="mt-1 text-sm text-slate-500">
            Cần lập tuyến trước khi so sánh.{" "}
            {levelOf(session, "F2") === "Sửa" && <Link to="/lap-tuyen" className="font-medium text-teal-700 hover:underline">Đến trang Lập tuyến</Link>}
          </p>
        </div>
      )}

      {plan && !comparison && (
        <div className="rounded-xl bg-white p-8 shadow-sm ring-1 ring-slate-200">
          <h2 className="text-lg font-semibold text-slate-900">Phương án {plan.plan_id} chưa được so sánh</h2>
          <p className="mt-1 text-sm text-slate-500">
            Baseline được lập theo BRULE03 từ chính dữ liệu của phương án này (lập lúc {formatDateTime(plan.created_at)}).
          </p>
          {canRun ? (
            <button type="button" disabled={run.isPending} onClick={() => { setError(null); run.mutate(plan.plan_id); }} className="mt-5 rounded-lg bg-teal-700 px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-teal-800 disabled:opacity-60">
              {run.isPending ? "Đang lập baseline..." : "Lập baseline và so sánh"}
            </button>
          ) : (
            <p className="mt-4 text-sm text-slate-600">Điều phối viên chưa thực hiện so sánh cho phương án này.</p>
          )}
        </div>
      )}

      {plan && comparison && (
        <>
          <p className="text-sm text-slate-500">
            Lần so sánh <span className="font-semibold text-slate-800">{comparison.comparison_id}</span> cho phương án{" "}
            <span className="font-semibold text-slate-800">{plan.plan_id}</span> · thực hiện lúc {formatDateTime(comparison.created_at)} bởi {comparison.created_by}
          </p>

          <Conclusion comparison={comparison} />

          <div className="flex flex-wrap items-center gap-4 text-sm text-slate-600" aria-label="Chú giải">
            <span className="flex items-center gap-2"><span className="size-3 rounded-sm" style={{ background: BASELINE_COLOR }} />Baseline (BRULE03)</span>
            <span className="flex items-center gap-2"><span className="size-3 rounded-sm" style={{ background: CVRP_COLOR }} />Tối ưu CVRP</span>
          </div>
          <div className="grid gap-6 lg:grid-cols-2">
            <KpiCompare title="Tổng quãng đường" meaning="Cộng quãng đường tất cả tuyến (BO01)" kpi={comparison.distance} format={formatKm} />
            <KpiCompare title="Thời gian hoàn thành phân phối" meaning="Thời gian của tuyến dài nhất (BO02)" kpi={comparison.time} format={formatMinutes} />
          </div>

          <section className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-base font-semibold text-slate-900">Bản đồ tuyến</h2>
              <div role="tablist" aria-label="Phương án hiển thị" className="inline-flex rounded-lg bg-slate-200/70 p-1">
                {(["baseline", "cvrp"] as View[]).map((value) => (
                  <button key={value} role="tab" type="button" aria-selected={view === value} onClick={() => { setView(value); setSelected(null); }}
                    className={`rounded-md px-4 py-1.5 text-sm font-medium transition-colors ${view === value ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900"}`}>
                    {value === "baseline" ? "Baseline" : "Tối ưu CVRP"}
                  </button>
                ))}
              </div>
            </div>
            {mapPlan && <RouteMap plan={mapPlan} selected={selected} onSelect={(id) => setSelected((c) => (c === id ? null : id))} />}
            <p className="text-xs text-slate-500">Đường trên bản đồ nối thẳng các điểm theo thứ tự giao, không phải đường đi thực tế.</p>
          </section>

          <div className="space-y-6">
            <RouteTable title={`Baseline · ${comparison.baseline_routes.length} xe`} color={BASELINE_COLOR} routes={comparison.baseline_routes} warehouse={plan.warehouse.code} />
            <RouteTable title={`Tối ưu CVRP · ${plan.routes.length} xe`} color={CVRP_COLOR} routes={plan.routes} warehouse={plan.warehouse.code} />
          </div>

          <section className="rounded-xl bg-white p-6 text-sm text-slate-600 shadow-sm ring-1 ring-slate-200">
            <h2 className="mb-2 text-base font-semibold text-slate-900">Cách so sánh</h2>
            <ul className="list-disc space-y-1 pl-5">
              <li>Baseline (BRULE03): sắp cửa hàng theo góc phương vị quanh kho (0° là hướng Bắc, tăng theo chiều kim đồng hồ), lần lượt gán vào xe theo mã xe đến khi đầy tải; trong mỗi xe đi tới cửa hàng gần nhất chưa giao.</li>
              <li>Hai phương án dùng cùng dữ liệu của phương án {plan.plan_id}, cùng đội xe và cùng ma trận khoảng cách (Haversine × 1,3; 25 km/h; 15 phút/cửa hàng).</li>
              <li>Tỷ lệ giảm (BRULE04) = (Baseline − Tối ưu) ÷ Baseline × 100%. Đạt KPI khi quãng đường giảm ≥ 10% và thời gian giảm ≥ 15%.</li>
            </ul>
          </section>
        </>
      )}
    </div>
  );
}
