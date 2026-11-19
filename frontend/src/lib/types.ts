export type User = {
  user_id: string;
  username: string;
  display_name: string;
  role: string;
};

export type Permission = { code: string; name: string; level: string };

export type Session = { user: User; permissions: Permission[] };

export const NO_ACCESS = "–";

export type Warehouse = { warehouse_code: string; latitude: number; longitude: number };
export type Store = { store_code: string; latitude: number; longitude: number; demand_kg: number | null };
export type Vehicle = { vehicle_code: string; capacity_kg: number };
export type Distribution = { warehouse: Warehouse | null; stores: Store[]; vehicles: Vehicle[] };

export type PlanPoint = { code: string; latitude: number; longitude: number };
export type PlanStop = PlanPoint & { sequence: number; demand_kg: number | null };
export type PlanRoute = {
  route_id: string;
  version: string;
  vehicle_code: string;
  capacity_kg: number;
  load_kg: number;
  distance_km: number;
  travel_min: number;
  duration_min: number;
  stops: PlanStop[];
  status: string;
  trip_code: string | null;
};
export type Confirmation = {
  shift_date: string;
  confirmed_at: string;
  confirmed_by: string;
  trips: { trip_code: string; route_id: string; vehicle_code: string; status: string }[];
};
export type Readiness = { shift_date: string; ready: boolean; conflicts: string[]; problems: string[] };
export type Trip = {
  trip_code: string;
  status: string;
  shift_date: string;
  plan_id: string;
  route_id: string;
  vehicle_code: string;
  capacity_kg: number;
  load_kg: number;
  distance_km: number;
  duration_min: number;
  warehouse: PlanPoint;
  stops: PlanStop[];
  confirmed_at: string;
  confirmed_by: string;
  driver?: TripDriver | null;
  /** Operational status set by the assigned driver: Đã chốt (not started) -> Đang giao -> Hoàn thành. */
  progress?: TripProgress;
  started_at?: string | null;
  completed_at?: string | null;
};
export type TripProgress = "Đã chốt" | "Đang giao" | "Hoàn thành";
/** FR17 (P2.6): the driver assigned to a trip. */
export type TripDriver = { user_id: string; display_name: string; assigned_at: string; assigned_by: string };
export type DriverOption = { user_id: string; display_name: string };
/** FR17 (P5.3): a Critical alert of one of the driver's trips. */
export type DriverNotification = {
  alert_code: string; level: string; vehicle_code: string; trip_code: string; temperature_c: number | null;
  reading_recorded_at: string | null; raised_at: string; driver_ack_at: string | null;
};
export type Plan = {
  plan_id: string;
  created_at: string;
  created_by: string;
  solver_seconds: number;
  warehouse: PlanPoint;
  routes: PlanRoute[];
  unused_vehicles: string[];
  total_distance_km: number;
  longest_duration_min: number;
  total_load_kg: number;
  method: {
    road_factor: number;
    average_speed_kmh: number;
    service_minutes_per_store: number;
    balance_metres_per_minute: number;
    time_limit_seconds: number;
  };
  confirmation: Confirmation | null;
  /** FR04: the routes shown are the "Đã điều chỉnh" version (the effective one). */
  adjusted?: boolean;
};

/** FR04 (AC 04-3): one version of a plan's routes, as returned by the backend. */
export type PlanVersion = {
  version: string;
  routes: PlanRoute[];
  unused_vehicles: string[];
  total_distance_km: number;
  longest_duration_min: number;
  total_load_kg: number;
};
/** FR04: result of POST /routing/plans/{id}/adjustment/preview (computed by the backend, never saved). */
export type AdjustmentPreview = PlanVersion & { plan_id: string; overloads: string[]; can_save: boolean };
/** FR04: GET /routing/plans/{id}/versions. `effective` is the version used when the plan is confirmed. */
export type PlanVersions = { plan_id: string; confirmed: boolean; effective: string; original: PlanVersion; adjusted: PlanVersion | null };
/** FR04: the layout sent to the backend: every vehicle with its stores in delivery order (empty = unused). */
export type AdjustLayout = { vehicle_code: string; stops: string[] }[];

export type Kpi = { baseline: number; optimised: number; reduction_pct: number; target_pct: number; met: boolean };
export type BaselineRoute = Omit<PlanRoute, "version" | "status" | "trip_code">;
export type Comparison = {
  comparison_id: string;
  plan_id: string;
  created_at: string;
  created_by: string;
  distance: Kpi;
  time: Kpi;
  kpi_met: boolean;
  baseline_routes: BaselineRoute[];
  baseline_unused_vehicles: string[];
};
export type Evaluation = { plan: Plan | null; comparison: Comparison | null };

export type TripTelemetry = {
  trip_code: string;
  vehicle_code: string;
  shift_date: string;
  plan_id: string;
  reading_count: number;
  last_temperature_c: number | null;
  last_recorded_at: string | null;
  current_status: TemperatureStatus | null;
  current_status_since: string | null;
  open_alert_count: number;
  no_data?: NoDataInfo | null;
};
/** FR12: one declared No Data period (no valid reading received for at least 3 minutes, BRULE06). */
export type NoDataInfo = {
  period_id: number;
  last_reading_at: string;
  started_at: string;
  detected_at: string;
  transport_resumed_at: string | null;
  ended_at: string | null;
  recovered_reading_at: string | null;
  gap_filled: boolean;
};
/** Data Dictionary 2.4. FR10 gives readings Normal, Warning or Critical; "No Data" is a trip's status while a FR12 No Data period is open. */
export type TemperatureStatus = "Normal" | "Warning" | "Critical" | "No Data";
export type Reading = { recorded_at: string; temperature_c: number; status: TemperatureStatus | null; status_since: string | null };
export type Thresholds = {
  threshold_code: string;
  product_group: string;
  normal_min_c: number;
  normal_max_c: number;
  warning_min_c: number;
  warning_max_c: number;
  warning_to_critical_minutes: number;
  source: string;
};
export type Rejection = { logged_at: string; source: string; reason: string; detail: string; payload: unknown };
export type IntakeStatus = {
  mqtt: {
    enabled: boolean; connected: boolean; last_error?: string | null; last_message_at?: string | null;
    accepted?: number; rejected?: number; errors?: number; last_system_error?: string | null;
  };
  http: { enabled: boolean };
};

/** A record that could not be stored because of a system error (FR09 log; nothing was stored). */
export type SystemError = { logged_at: string; source: string; error: string; stored: boolean; payload: unknown };

/** D7 (Data Dictionary 2.5), FR11/FR13. Handling status is independent of the temperature status. */
export type AlertStatus = "Mới" | "Đã xác nhận" | "Đã xử lý";
export type Alert = {
  alert_code: string;
  alert_type: string;
  level: "Warning" | "Critical" | null;
  vehicle_code: string;
  trip_code: string;
  temperature_c: number | null;
  reading_recorded_at: string | null;
  raised_at: string;
  status: AlertStatus;
  acknowledged_by: string | null;
  acknowledged_by_name: string | null;
  acknowledged_at: string | null;
  handled_by: string | null;
  handled_by_name: string | null;
  handled_at: string | null;
  action_taken: string | null;
  handling_note: string | null;
  escalated_at: string | null;
  related_alert_code: string | null;
  recomputed_at: string | null;
  event_matches: boolean;
  acknowledge_deadline: string | null;
  overdue: boolean;
  trip_current_status: TemperatureStatus | null;
  no_data?: NoDataInfo | null;
  driver_ack_by_name?: string | null;
  driver_ack_at?: string | null;
};
/** FR16 Dashboard (GET /api/dashboard): one shift, matched by trip code. */
export type DashboardTrip = {
  trip_code: string;
  vehicle_code: string;
  plan_id: string;
  route_id: string;
  load_kg: number;
  distance_km: number;
  warehouse: PlanPoint;
  stops: PlanStop[];
  latest: { temperature_c: number; status: TemperatureStatus | null; recorded_at: string; status_since: string | null } | null;
  open_alert_count: number;
  current_status?: TemperatureStatus | null;
  no_data?: NoDataInfo | null;
};
export type DashboardAlert = Pick<Alert,
  "alert_code" | "alert_type" | "level" | "vehicle_code" | "trip_code" | "temperature_c" | "reading_recorded_at" | "raised_at"
  | "status" | "escalated_at" | "related_alert_code" | "recomputed_at" | "event_matches" | "acknowledge_deadline" | "overdue" | "no_data">;
export type Dashboard = {
  today: string;
  shift_date: string | null;
  shift_dates: string[];
  generated_at: string;
  counts: { trips: number; warning_open: number; critical_open: number; critical_overdue: number };
  trips: DashboardTrip[];
  alerts: DashboardAlert[];
  other_shifts_open_alerts: number;
  no_data_counts?: { no_data_trips: number; connection_lost_open: number } | null;
};
/** FR14 history search (GET /api/history/*). */
export type HistoryOptions = { vehicles: string[]; trips: { trip_code: string; vehicle_code: string; shift_date: string }[] };
export type HistoryReading = {
  vehicle_code: string; trip_code: string; recorded_at: string; temperature_c: number;
  status: TemperatureStatus | null; status_since: string | null;
};
export type Paged<T> = { total: number; page: number; page_size: number; pages: number; items: T[] };
export type HistorySeries = { trip_code: string; total: number; items: HistoryReading[] };
export type HistoryAlert = {
  alert_code: string; alert_type: string; level: "Warning" | "Critical" | null; vehicle_code: string; trip_code: string;
  temperature_c: number | null; reading_recorded_at: string | null; raised_at: string; status: AlertStatus;
  acknowledged_by_name: string | null; acknowledged_at: string | null; handled_by_name: string | null; handled_at: string | null;
  action_taken: string | null; handling_note: string | null; escalated_at: string | null; related_alert_code: string | null;
  recomputed_at: string | null; event_matches: boolean; no_data?: NoDataInfo | null;
};
export type AlertSummary = { open: number; new: number; critical_open: number; escalated_open: number };

export type ImportResult = {
  kind: string;
  saved: number;
  rejected: { line: number; reason: string; detail: string }[];
};
