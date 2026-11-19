import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { DemandDialog, StoreDialog, VehicleDialog, WarehouseDialog } from "../components/distribution/dialogs";
import ImportPanel from "../components/distribution/ImportPanel";
import { api } from "../lib/api";
import { formatCoordinate, formatKg } from "../lib/format";
import { DEMAND_EDITOR_ROLE, levelOf, useSession } from "../lib/session";
import type { Distribution, Store, Vehicle } from "../lib/types";
import { IconTile, PageHeading, type IconName } from "../components/Icon";

type Tab = "locations" | "vehicles" | "import";
type Dialog =
  | { type: "warehouse" }
  | { type: "store"; store: Store | null }
  | { type: "demand"; store: Store }
  | { type: "vehicle"; vehicle: Vehicle | null }
  | null;

const TH = "px-5 py-2.5 font-semibold";
const TD = "whitespace-nowrap px-5 py-2.5";
const PRIMARY = "rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-teal-800";
const SECONDARY = "rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-100";
const ROW_ACTION = "rounded-lg px-3 py-1.5 text-sm font-medium text-teal-700 transition-colors hover:bg-teal-50";

function SummaryCard({ label, value, detail, icon }: { label: string; value: ReactNode; detail: ReactNode; icon: IconName }) {
  return (
    <div className="rounded-xl bg-white p-4 shadow-sm ring-1 ring-slate-200">
      <p className="flex items-center justify-between gap-3 text-sm text-slate-500">{label}<IconTile name={icon} size="sm" /></p>
      <p className="mt-1 text-2xl font-semibold text-slate-900">{value}</p>
      <p className="mt-1 text-sm text-slate-500">{detail}</p>
    </div>
  );
}

function Table({ headers, children }: { headers: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="border-y border-slate-200 bg-slate-50 text-xs uppercase tracking-wide text-slate-600">
          <tr>
            {headers.map((header) => (
              <th key={header} scope="col" className={TH}>{header || <span className="sr-only">Thao tác</span>}</th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export default function DistributionPage() {
  const { data: session } = useSession();
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["distribution"], queryFn: () => api<Distribution>("/distribution") });
  const [tab, setTab] = useState<Tab>("locations");
  const [dialog, setDialog] = useState<Dialog>(null);
  const [notice, setNotice] = useState<string | null>(null);

  if (!session) return null;
  const canEditData = levelOf(session, "F1") === "Sửa";
  const canEditDemand = canEditData && session.user.role === DEMAND_EDITOR_ROLE;
  const importKinds = [...(canEditData ? ["kho-cua-hang", "xe"] : []), ...(canEditDemand ? ["nhu-cau"] : [])];
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["distribution"] });
  const open = (next: Dialog) => { setNotice(null); setDialog(next); };
  const saved = async (message: string) => { setDialog(null); setNotice(message); await refresh(); };

  const data = query.data;
  const totalDemand = data?.stores.reduce((sum, store) => sum + (store.demand_kg ?? 0), 0) ?? 0;
  const withDemand = data?.stores.filter((store) => store.demand_kg !== null).length ?? 0;
  const totalCapacity = data?.vehicles.reduce((sum, vehicle) => sum + vehicle.capacity_kg, 0) ?? 0;

  const tabs: { id: Tab; label: string }[] = [
    { id: "locations", label: "Kho và cửa hàng" },
    { id: "vehicles", label: "Phương tiện" },
    ...(importKinds.length ? [{ id: "import" as Tab, label: "Nạp file CSV" }] : []),
  ];

  return (
    <div className="mx-auto max-w-360 space-y-5">
      <PageHeading icon="database" title={<>Dữ liệu phân phối</>}>
        Kho trung tâm, cửa hàng, nhu cầu và phương tiện dùng làm đầu vào cho lập tuyến.
      </PageHeading>

      {!canEditData && (
        <p className="rounded-lg bg-sky-50 px-4 py-3 text-sm text-sky-900">Vai trò của bạn chỉ được xem dữ liệu phân phối.</p>
      )}
      {canEditData && !canEditDemand && (
        <p className="rounded-lg bg-sky-50 px-4 py-3 text-sm text-sky-900">Nhu cầu cửa hàng chỉ do Điều phối viên nhập. Bạn được sửa kho, cửa hàng và phương tiện.</p>
      )}
      {notice && <p role="status" className="rounded-lg bg-emerald-50 px-4 py-3 text-sm font-medium text-emerald-800">{notice}</p>}
      {query.isPending && <p className="text-sm text-slate-500">Đang tải dữ liệu...</p>}
      {query.isError && <p role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">{query.error.message}</p>}

      {data && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <SummaryCard
              label="Kho trung tâm" icon="warehouse"
              value={data.warehouse?.warehouse_code ?? "Chưa có"}
              detail={data.warehouse ? `${formatCoordinate(data.warehouse.latitude)}, ${formatCoordinate(data.warehouse.longitude)}` : "Cần nhập kho trung tâm"}
            />
            <SummaryCard label="Cửa hàng" icon="store" value={data.stores.length} detail={`${withDemand}/${data.stores.length} đã có nhu cầu`} />
            <SummaryCard label="Tổng nhu cầu" icon="package" value={formatKg(totalDemand)} detail="Cộng nhu cầu các cửa hàng" />
            <SummaryCard label="Phương tiện" icon="truck" value={data.vehicles.length} detail={`Tổng tải trọng ${formatKg(totalCapacity)}`} />
          </div>

          <div role="tablist" aria-label="Nhóm dữ liệu" className="flex gap-1 overflow-x-auto border-b border-slate-200">
            {tabs.map((item) => (
              <button
                key={item.id}
                role="tab"
                type="button"
                aria-selected={tab === item.id}
                onClick={() => { setTab(item.id); setNotice(null); }}
                className={`-mb-px whitespace-nowrap border-b-2 px-4 py-2.5 text-sm font-medium transition-colors ${tab === item.id ? "border-teal-600 text-teal-800" : "border-transparent text-slate-500 hover:text-slate-800"}`}
              >
                {item.label}
              </button>
            ))}
          </div>

          {tab === "locations" && (
            <section className="overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-slate-200">
              <div className="flex flex-wrap items-center justify-between gap-3 px-5 pb-3 pt-4">
                <h2 className="flex items-center gap-3 text-base font-semibold text-slate-900"><IconTile name="store" size="sm" />Kho trung tâm và {data.stores.length} cửa hàng</h2>
                {canEditData && (
                  <div className="flex flex-wrap gap-2">
                    <button type="button" className={SECONDARY} onClick={() => open({ type: "warehouse" })}>
                      {data.warehouse ? "Sửa kho trung tâm" : "Thêm kho trung tâm"}
                    </button>
                    <button type="button" className={PRIMARY} onClick={() => open({ type: "store", store: null })}>Thêm cửa hàng</button>
                  </div>
                )}
              </div>
              <Table headers={["Mã", "Loại", "Vĩ độ", "Kinh độ", "Nhu cầu", ""]}>
                {data.warehouse && (
                  <tr className="border-t border-slate-200 bg-teal-50/40">
                    <td className={`${TD} font-semibold text-slate-900`}>{data.warehouse.warehouse_code}</td>
                    <td className={TD}><span className="rounded-full bg-teal-100 px-2.5 py-1 text-xs font-semibold text-teal-800">Kho trung tâm</span></td>
                    <td className={`${TD} tabular-nums`}>{formatCoordinate(data.warehouse.latitude)}</td>
                    <td className={`${TD} tabular-nums`}>{formatCoordinate(data.warehouse.longitude)}</td>
                    <td className={`${TD} text-slate-400`}>—</td>
                    <td className={TD} />
                  </tr>
                )}
                {data.stores.map((store) => (
                  <tr key={store.store_code} className="border-t border-slate-200 hover:bg-slate-50/70">
                    <td className={`${TD} font-medium text-slate-900`}>{store.store_code}</td>
                    <td className={`${TD} text-slate-600`}>Cửa hàng</td>
                    <td className={`${TD} tabular-nums`}>{formatCoordinate(store.latitude)}</td>
                    <td className={`${TD} tabular-nums`}>{formatCoordinate(store.longitude)}</td>
                    <td className={`${TD} tabular-nums`}>
                      {store.demand_kg === null ? <span className="text-amber-700">Chưa có nhu cầu</span> : formatKg(store.demand_kg)}
                    </td>
                    <td className={`${TD} whitespace-nowrap text-right`}>
                      {canEditData && <button type="button" className={ROW_ACTION} aria-label={`Sửa tọa độ ${store.store_code}`} onClick={() => open({ type: "store", store })}>Sửa tọa độ</button>}
                      {canEditDemand && <button type="button" className={ROW_ACTION} aria-label={`Sửa nhu cầu ${store.store_code}`} onClick={() => open({ type: "demand", store })}>Sửa nhu cầu</button>}
                    </td>
                  </tr>
                ))}
              </Table>
            </section>
          )}

          {tab === "vehicles" && (
            <section className="overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-slate-200">
              <div className="flex flex-wrap items-center justify-between gap-3 px-5 pb-3 pt-4">
                <h2 className="flex items-center gap-3 text-base font-semibold text-slate-900"><IconTile name="truck" size="sm" />{data.vehicles.length} phương tiện</h2>
                {canEditData && <button type="button" className={PRIMARY} onClick={() => open({ type: "vehicle", vehicle: null })}>Thêm xe</button>}
              </div>
              <Table headers={["Mã xe", "Tải trọng", ""]}>
                {data.vehicles.map((vehicle) => (
                  <tr key={vehicle.vehicle_code} className="border-t border-slate-200 hover:bg-slate-50/70">
                    <td className={`${TD} font-medium text-slate-900`}>{vehicle.vehicle_code}</td>
                    <td className={`${TD} tabular-nums`}>{formatKg(vehicle.capacity_kg)}</td>
                    <td className={`${TD} text-right`}>
                      {canEditData && <button type="button" className={ROW_ACTION} aria-label={`Sửa xe ${vehicle.vehicle_code}`} onClick={() => open({ type: "vehicle", vehicle })}>Sửa</button>}
                    </td>
                  </tr>
                ))}
              </Table>
            </section>
          )}

          {tab === "import" && importKinds.length > 0 && <ImportPanel kinds={importKinds} onImported={refresh} />}
        </>
      )}

      {dialog?.type === "warehouse" && <WarehouseDialog warehouse={data?.warehouse ?? null} onClose={() => setDialog(null)} onSaved={saved} />}
      {dialog?.type === "store" && <StoreDialog store={dialog.store} onClose={() => setDialog(null)} onSaved={saved} />}
      {dialog?.type === "demand" && <DemandDialog store={dialog.store} onClose={() => setDialog(null)} onSaved={saved} />}
      {dialog?.type === "vehicle" && <VehicleDialog vehicle={dialog.vehicle} onClose={() => setDialog(null)} onSaved={saved} />}
    </div>
  );
}
