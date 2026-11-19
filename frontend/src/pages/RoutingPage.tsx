import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { routeColor } from "../components/routing/colors";
import AdjustmentPanel from "../components/routing/AdjustmentPanel";
import ConfirmPanel from "../components/routing/ConfirmPanel";
import RouteMap from "../components/routing/RouteMap";
import VersionsPanel from "../components/routing/VersionsPanel";
import { api, ApiError } from "../lib/api";
import { formatDateTime, formatDuration, formatKg, formatKm, formatMinutes, formatSeconds } from "../lib/format";
import { levelOf, useSession } from "../lib/session";
import type { Plan, PlanRoute } from "../lib/types";

const LATEST_KEY = ["routing", "latest"];

function SummaryCard({ label, value, detail }: { label: string; value: ReactNode; detail: ReactNode }) {
  return (
    <div className="rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
      <p className="text-sm text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold text-slate-900">{value}</p>
      <p className="mt-1 text-sm text-slate-500">{detail}</p>
    </div>
  );
}

function RouteCard({ route, index, warehouse, active, onSelect }: {
  route: PlanRoute; index: number; warehouse: string; active: boolean; onSelect: () => void;
}) {
  const color = routeColor(index);
  const usage = Math.round((route.load_kg / route.capacity_kg) * 100);
  return (
    <article className={`rounded-xl bg-white shadow-sm ring-1 transition ${active ? "ring-2 ring-teal-600" : "ring-slate-200"}`}>
      <button type="button" onClick={onSelect} aria-pressed={active} className="block w-full p-5 text-left">
        <div className="flex items-center justify-between gap-3">
          <h3 className="flex items-center gap-2 font-semibold text-slate-900">
            <span className="size-3 rounded-full" style={{ background: color }} aria-hidden="true" />
            Tuyến {index + 1} · {route.vehicle_code}
          </h3>
          {route.trip_code ? (
            <span className="rounded-full bg-emerald-100 px-2.5 py-1 text-xs font-semibold text-emerald-800">Đã chốt · {route.trip_code}</span>
          ) : (
            <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-600">{route.status}</span>
          )}
        </div>
        <p className="mt-1 text-xs text-slate-500">Mã tuyến {route.route_id} · {route.version}</p>
        <dl className="mt-4 grid grid-cols-3 gap-3 text-sm">
          <div>
            <dt className="text-slate-500">Tải sử dụng</dt>
            <dd className="font-semibold tabular-nums text-slate-900">{formatKg(route.load_kg)}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Quãng đường</dt>
            <dd className="font-semibold tabular-nums text-slate-900">{formatKm(route.distance_km)}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Thời gian dự kiến</dt>
            <dd className="font-semibold tabular-nums text-slate-900">{formatMinutes(route.duration_min)}</dd>
          </div>
        </dl>
        <div className="mt-3">
          <div className="h-2 overflow-hidden rounded-full bg-slate-100" role="img" aria-label={`Dùng ${usage}% tải trọng`}>
            <div className="h-full rounded-full" style={{ width: `${Math.min(usage, 100)}%`, background: color }} />
          </div>
          <p className="mt-1 text-xs text-slate-500">
            {usage}% của {formatKg(route.capacity_kg)} · di chuyển {formatMinutes(route.travel_min)} + dừng {route.stops.length} cửa hàng
          </p>
        </div>
        <ol className="mt-4 flex flex-wrap items-center gap-1.5 text-xs" aria-label={`Thứ tự điểm giao tuyến ${index + 1}`}>
          <li className="rounded bg-navy-900 px-2 py-1 font-semibold text-white">{warehouse}</li>
          {route.stops.map((stop) => (
            <li key={stop.code} className="flex items-center gap-1.5">
              <span className="text-slate-400" aria-hidden="true">→</span>
              <span className="rounded px-2 py-1 font-medium" style={{ background: `${color}1a`, color }}>
                {stop.sequence}. {stop.code}
              </span>
            </li>
          ))}
          <li className="flex items-center gap-1.5">
            <span className="text-slate-400" aria-hidden="true">→</span>
            <span className="rounded bg-navy-900 px-2 py-1 font-semibold text-white">{warehouse}</span>
          </li>
        </ol>
      </button>
    </article>
  );
}

export default function RoutingPage() {
  const { data: session } = useSession();
  const queryClient = useQueryClient();
  const latest = useQuery({ queryKey: LATEST_KEY, queryFn: () => api<{ plan: Plan | null }>("/routing/plans/latest") });
  const [selected, setSelected] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const optimise = useMutation({
    mutationFn: () => api<Plan>("/routing/plans", "POST"),
    onSuccess: (plan) => {
      setSelected(null);
      queryClient.setQueryData(LATEST_KEY, { plan });
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Đã xảy ra lỗi. Vui lòng thử lại."),
  });

  if (!session) return null;
  const canOptimise = levelOf(session, "F2") === "Sửa";
  const plan = latest.data?.plan ?? null;
  const toggle = (routeId: string) => setSelected((current) => (current === routeId ? null : routeId));

  return (
    <div className="mx-auto max-w-7xl space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Lập tuyến vận chuyển</h1>
          <p className="mt-1 text-sm text-slate-500">Tối ưu tuyến giao hàng theo CVRP từ dữ liệu kho, cửa hàng, nhu cầu và phương tiện hiện có.</p>
        </div>
        {canOptimise && (
          <button
            type="button"
            disabled={optimise.isPending}
            onClick={() => { setError(null); optimise.mutate(); }}
            className="rounded-lg bg-teal-700 px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-teal-800 disabled:opacity-60"
          >
            {optimise.isPending ? `Đang tối ưu (tối đa ${plan?.method.time_limit_seconds ?? 10} giây)...` : "Tối ưu tuyến"}
          </button>
        )}
      </div>

      {!canOptimise && (
        <p className="rounded-lg bg-sky-50 px-4 py-3 text-sm text-sky-900">Vai trò của bạn chỉ được xem phương án tuyến. Điều phối viên thực hiện tối ưu tuyến.</p>
      )}
      {error && <p role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">{error}</p>}
      {latest.isPending && <p className="text-sm text-slate-500">Đang tải phương án...</p>}
      {latest.isError && <p role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">{latest.error.message}</p>}

      {latest.isSuccess && !plan && (
        <div className="rounded-xl bg-white p-10 text-center shadow-sm ring-1 ring-slate-200">
          <h2 className="text-lg font-semibold text-slate-900">Chưa có phương án tuyến</h2>
          <p className="mt-1 text-sm text-slate-500">
            {canOptimise ? "Bấm “Tối ưu tuyến” để tạo phương án từ dữ liệu phân phối hiện có." : "Điều phối viên chưa tạo phương án nào."}
          </p>
        </div>
      )}

      {plan && (
        <>
          <p className="text-sm text-slate-500">
            Phương án <span className="font-semibold text-slate-800">{plan.plan_id}</span> · lập lúc {formatDateTime(plan.created_at)} bởi {plan.created_by} ·
            thời gian giải {formatSeconds(plan.solver_seconds)} · trạng thái{" "}
            <span className="font-medium text-slate-700">{plan.confirmation ? "đã chốt" : "đề xuất, chưa chốt"}</span> ·
            phiên bản hiệu lực <span className="font-medium text-slate-700">{plan.adjusted ? "Đã điều chỉnh" : "Đề xuất gốc"}</span>
          </p>

          <ConfirmPanel plan={plan} canConfirm={canOptimise} latestKey={LATEST_KEY} />

          {/* FR04: only the Coordinator (F2 "Sửa") adjusts; every role allowed on this page compares the versions. */}
          {canOptimise && <AdjustmentPanel key={plan.plan_id} plan={plan} latestKey={LATEST_KEY} />}
          <VersionsPanel planId={plan.plan_id} warehouse={plan.warehouse.code} />

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <SummaryCard
              label="Số tuyến"
              value={plan.routes.length}
              detail={plan.unused_vehicles.length ? `Không dùng: ${plan.unused_vehicles.join(", ")}` : "Dùng tất cả phương tiện"}
            />
            <SummaryCard label="Tổng quãng đường" value={formatKm(plan.total_distance_km)} detail="Cộng quãng đường các tuyến" />
            <SummaryCard label="Tuyến dài nhất" value={formatMinutes(plan.longest_duration_min)} detail={`Khoảng ${formatDuration(plan.longest_duration_min)}`} />
            <SummaryCard label="Tổng tải" value={formatKg(plan.total_load_kg)} detail="Cộng nhu cầu các cửa hàng được giao" />
          </div>

          <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
            <div className="space-y-2">
              <RouteMap plan={plan} selected={selected} onSelect={toggle} />
              <p className="text-xs text-slate-500">
                Đường trên bản đồ nối thẳng các điểm theo thứ tự giao, không phải đường đi thực tế. Bấm vào một tuyến để làm nổi bật.
              </p>
            </div>
            <div className="space-y-4">
              {plan.routes.map((route, index) => (
                <RouteCard key={route.route_id} route={route} index={index} warehouse={plan.warehouse.code} active={selected === route.route_id} onSelect={() => toggle(route.route_id)} />
              ))}
            </div>
          </div>

          <section className="rounded-xl bg-white p-6 text-sm text-slate-600 shadow-sm ring-1 ring-slate-200">
            <h2 className="mb-2 text-base font-semibold text-slate-900">Cách tính (BRULE02)</h2>
            <ul className="list-disc space-y-1 pl-5">
              <li>Quãng đường giữa hai điểm = khoảng cách đường chim bay (Haversine) × {plan.method.road_factor.toLocaleString("vi-VN")}. Đây là ước lượng quy đổi để so sánh các phương án, không phải quãng đường đường bộ đo thực tế.</li>
              <li>Thời gian tuyến = quãng đường ÷ {plan.method.average_speed_kmh.toLocaleString("vi-VN")} km/h + {plan.method.service_minutes_per_store.toLocaleString("vi-VN")} phút × số cửa hàng.</li>
              <li>Mỗi tuyến xuất phát và quay về kho, mỗi cửa hàng thuộc đúng một tuyến, tải không vượt tải trọng xe (BRULE01).</li>
              <li>Solver ưu tiên tổng quãng đường ngắn, kèm hệ số cân bằng: 1 phút ở tuyến dài nhất tương đương {plan.method.balance_metres_per_minute} m tổng quãng đường (giả định demo).</li>
            </ul>
          </section>
        </>
      )}
    </div>
  );
}
