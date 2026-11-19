import { levelOf } from "./session";
import type { Session } from "./types";

/** F5 levels in BRD Table 18 (BRULE07). The backend enforces the same rules. */
export const F5_VIEW_LEVELS = ["Xem", "Xử lý", "Xem, nhận báo cáo quá hạn"];
export const F5_PROCESS = "Xử lý";
export const F5_ESCALATIONS = "Xem, nhận báo cáo quá hạn";

export const canViewAlerts = (session: Session) => F5_VIEW_LEVELS.includes(levelOf(session, "F5") ?? "");
export const canProcessAlerts = (session: Session) => levelOf(session, "F5") === F5_PROCESS;
export const receivesEscalations = (session: Session) => levelOf(session, "F5") === F5_ESCALATIONS;
