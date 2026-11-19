import * as L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect, useRef } from "react";

import { formatKg } from "../../lib/format";
import type { PlanPoint, PlanStop } from "../../lib/types";
import { routeColor } from "./colors";

/** Anything with a warehouse and ordered routes: a CVRP plan or a baseline. */
export type MapPlan = { warehouse: PlanPoint; routes: { route_id: string; vehicle_code: string; stops: PlanStop[] }[] };
type Props = { plan: MapPlan; selected: string | null; onSelect: (routeId: string) => void };

const escapeHtml = (text: string) => text.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

function numberIcon(label: string, color: string): L.DivIcon {
  return L.divIcon({
    className: "",
    iconSize: [24, 24],
    iconAnchor: [12, 12],
    html: `<span style="display:flex;align-items:center;justify-content:center;width:24px;height:24px;border-radius:9999px;background:${color};color:#fff;font:600 11px 'Segoe UI',sans-serif;border:2px solid #fff;box-shadow:0 1px 3px rgb(0 0 0 / .35)">${escapeHtml(label)}</span>`,
  });
}

const WAREHOUSE_ICON = L.divIcon({
  className: "",
  iconSize: [40, 26],
  iconAnchor: [20, 13],
  html: `<span style="display:flex;align-items:center;justify-content:center;width:40px;height:26px;border-radius:6px;background:#0b2233;color:#fff;font:700 11px 'Segoe UI',sans-serif;border:2px solid #fff;box-shadow:0 1px 3px rgb(0 0 0 / .4)">KHO</span>`,
});

export default function RouteMap({ plan, selected, onSelect }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  useEffect(() => {
    const map = L.map(containerRef.current!, { scrollWheelZoom: false });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(map);
    mapRef.current = map;
    layerRef.current = L.layerGroup().addTo(map);
    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const points: L.LatLngExpression[] = [[plan.warehouse.latitude, plan.warehouse.longitude]];
    plan.routes.forEach((route) => route.stops.forEach((stop) => points.push([stop.latitude, stop.longitude])));
    map.fitBounds(L.latLngBounds(points), { padding: [32, 32] });
  }, [plan]);

  useEffect(() => {
    const layer = layerRef.current;
    if (!layer) return;
    layer.clearLayers();
    const warehouse: L.LatLngTuple = [plan.warehouse.latitude, plan.warehouse.longitude];
    plan.routes.forEach((route, index) => {
      const color = routeColor(index);
      const dimmed = selected !== null && selected !== route.route_id;
      const path: L.LatLngTuple[] = [warehouse, ...route.stops.map((s): L.LatLngTuple => [s.latitude, s.longitude]), warehouse];
      L.polyline(path, { color, weight: dimmed ? 3 : 5, opacity: dimmed ? 0.25 : 0.9 })
        .bindTooltip(`Tuyến ${index + 1} · ${escapeHtml(route.vehicle_code)}`, { sticky: true })
        .on("click", () => onSelectRef.current(route.route_id))
        .addTo(layer);
      if (dimmed) return;
      route.stops.forEach((stop) => {
        const demand = stop.demand_kg === null ? "" : ` · ${formatKg(stop.demand_kg)}`;
        L.marker([stop.latitude, stop.longitude], { icon: numberIcon(String(stop.sequence), color) })
          .bindTooltip(`${escapeHtml(stop.code)} · điểm ${stop.sequence} của ${escapeHtml(route.vehicle_code)}${demand}`)
          .on("click", () => onSelectRef.current(route.route_id))
          .addTo(layer);
      });
    });
    L.marker(warehouse, { icon: WAREHOUSE_ICON, zIndexOffset: 1000 })
      .bindTooltip(`Kho trung tâm ${escapeHtml(plan.warehouse.code)}`)
      .addTo(layer);
  }, [plan, selected]);

  return <div ref={containerRef} className="h-[420px] w-full rounded-xl ring-1 ring-slate-200 lg:h-[560px]" role="region" aria-label="Bản đồ tuyến đề xuất" />;
}
