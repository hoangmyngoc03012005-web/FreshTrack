import { api } from "../../lib/api";
import { CODE_HINT, CODE_PATTERN, parseDecimal } from "../../lib/format";
import type { Store, Vehicle, Warehouse } from "../../lib/types";
import FormDialog from "../FormDialog";

type Common = { onClose: () => void; onSaved: (message: string) => void };
type Values = Record<string, string>;

const LATITUDE = { name: "latitude", label: "Vĩ độ", hint: "Từ -90 đến 90, ví dụ 10,0452.", decimal: true };
const LONGITUDE = { name: "longitude", label: "Kinh độ", hint: "Từ -180 đến 180, ví dụ 105,7768.", decimal: true };

function checkCoordinates(values: Values): string | null {
  const latitude = parseDecimal(values.latitude);
  const longitude = parseDecimal(values.longitude);
  if (!values.latitude.trim() || !values.longitude.trim()) return "Vui lòng nhập đủ vĩ độ và kinh độ.";
  if (!(latitude >= -90 && latitude <= 90)) return "Vĩ độ phải là số từ -90 đến 90.";
  if (!(longitude >= -180 && longitude <= 180)) return "Kinh độ phải là số từ -180 đến 180.";
  return null;
}

function checkCode(code: string): string | null {
  return CODE_PATTERN.test(code.trim()) ? null : CODE_HINT;
}

const coordinates = (values: Values) => ({
  latitude: parseDecimal(values.latitude),
  longitude: parseDecimal(values.longitude),
});

export function WarehouseDialog({ warehouse, ...common }: Common & { warehouse: Warehouse | null }) {
  return (
    <FormDialog
      {...common}
      title={warehouse ? "Sửa kho trung tâm" : "Thêm kho trung tâm"}
      fields={[{ name: "code", label: "Mã kho", disabled: warehouse !== null }, LATITUDE, LONGITUDE]}
      initial={{
        code: warehouse?.warehouse_code ?? "",
        latitude: warehouse ? String(warehouse.latitude) : "",
        longitude: warehouse ? String(warehouse.longitude) : "",
      }}
      validate={(v) => checkCode(v.code) ?? checkCoordinates(v)}
      save={async (v) => {
        const saved = await api<Warehouse>("/distribution/warehouse", "PUT", { warehouse_code: v.code.trim(), ...coordinates(v) });
        return `Đã lưu kho trung tâm ${saved.warehouse_code}.`;
      }}
    />
  );
}

export function StoreDialog({ store, ...common }: Common & { store: Store | null }) {
  return (
    <FormDialog
      {...common}
      title={store ? `Sửa tọa độ cửa hàng ${store.store_code}` : "Thêm cửa hàng"}
      fields={[{ name: "code", label: "Mã cửa hàng", disabled: store !== null }, LATITUDE, LONGITUDE]}
      initial={{
        code: store?.store_code ?? "",
        latitude: store ? String(store.latitude) : "",
        longitude: store ? String(store.longitude) : "",
      }}
      validate={(v) => checkCode(v.code) ?? checkCoordinates(v)}
      save={async (v) => {
        if (store) {
          await api(`/distribution/stores/${store.store_code}`, "PATCH", coordinates(v));
          return `Đã cập nhật tọa độ cửa hàng ${store.store_code}.`;
        }
        const created = await api<Store>("/distribution/stores", "POST", { store_code: v.code.trim(), ...coordinates(v) });
        return `Đã thêm cửa hàng ${created.store_code}. Điều phối viên cần nhập nhu cầu cho cửa hàng này.`;
      }}
    />
  );
}

export function DemandDialog({ store, ...common }: Common & { store: Store }) {
  return (
    <FormDialog
      {...common}
      title={`Nhu cầu cửa hàng ${store.store_code}`}
      fields={[{ name: "demand", label: "Nhu cầu (kg)", hint: "Khối lượng hàng cần giao trong ca, không âm.", decimal: true }]}
      initial={{ demand: store.demand_kg === null ? "" : String(store.demand_kg) }}
      validate={(v) => {
        const demand = parseDecimal(v.demand);
        if (!v.demand.trim()) return "Vui lòng nhập nhu cầu.";
        return demand >= 0 ? null : "Nhu cầu phải là số không âm.";
      }}
      save={async (v) => {
        await api(`/distribution/stores/${store.store_code}/demand`, "PUT", { demand_kg: parseDecimal(v.demand) });
        return `Đã cập nhật nhu cầu cửa hàng ${store.store_code}.`;
      }}
    />
  );
}

export function VehicleDialog({ vehicle, ...common }: Common & { vehicle: Vehicle | null }) {
  return (
    <FormDialog
      {...common}
      title={vehicle ? `Sửa xe ${vehicle.vehicle_code}` : "Thêm xe"}
      fields={[
        { name: "code", label: "Mã xe", disabled: vehicle !== null },
        { name: "capacity", label: "Tải trọng (kg)", hint: "Lớn hơn 0.", decimal: true },
      ]}
      initial={{ code: vehicle?.vehicle_code ?? "", capacity: vehicle ? String(vehicle.capacity_kg) : "" }}
      validate={(v) => {
        if (!vehicle) {
          const problem = checkCode(v.code);
          if (problem) return problem;
        }
        return parseDecimal(v.capacity) > 0 ? null : "Tải trọng phải là số lớn hơn 0.";
      }}
      save={async (v) => {
        const capacity_kg = parseDecimal(v.capacity);
        if (vehicle) {
          await api(`/distribution/vehicles/${vehicle.vehicle_code}`, "PATCH", { capacity_kg });
          return `Đã cập nhật xe ${vehicle.vehicle_code}.`;
        }
        const created = await api<Vehicle>("/distribution/vehicles", "POST", { vehicle_code: v.code.trim(), capacity_kg });
        return `Đã thêm xe ${created.vehicle_code}.`;
      }}
    />
  );
}
