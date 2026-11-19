const coordinate = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 4, maximumFractionDigits: 6 });
const kilograms = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 });

const oneDecimal = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const twoDecimals = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export const formatKm = (value: number) => `${twoDecimals.format(value)} km`;
export const formatMinutes = (value: number) => `${oneDecimal.format(value)} phút`;
export const formatSeconds = (value: number) => `${oneDecimal.format(value)} giây`;
export function formatDuration(minutes: number): string {
  const total = Math.round(minutes);
  const hours = Math.floor(total / 60);
  return hours ? `${hours} giờ ${total % 60} phút` : `${total} phút`;
}
export const formatDateTime = (iso: string) =>
  new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" }).format(new Date(iso));

const temperature = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 1, maximumFractionDigits: 2 });
export const formatTemperature = (value: number) => `${temperature.format(value)} °C`;
export const formatTime = (iso: string) =>
  new Intl.DateTimeFormat("vi-VN", { hour: "2-digit", minute: "2-digit", second: "2-digit" }).format(new Date(iso));
/** "12/11/2026 19:34:16" */
export const formatTimestamp = (iso: string) => {
  const date = new Date(iso);
  const day = new Intl.DateTimeFormat("vi-VN", { day: "2-digit", month: "2-digit", year: "numeric" }).format(date);
  return `${day} ${formatTime(iso)}`;
};

/** "2026-11-12" -> "12/11/2026" without time-zone shifts. */
export const formatDate = (isoDate: string) => isoDate.split("-").reverse().join("/");

/** Today's date in Vietnam (UTC+7) as YYYY-MM-DD, matching the server's notion of a shift. */
export const todayInVietnam = () =>
  new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Ho_Chi_Minh" }).format(new Date());

export const formatCoordinate = (value: number) => coordinate.format(value);
export const formatKg = (value: number) => `${kilograms.format(value)} kg`;

/** Accepts both "10.5" and "10,5". Returns NaN for empty or invalid input. */
export function parseDecimal(text: string): number {
  const cleaned = text.trim().replace(",", ".");
  return cleaned === "" ? Number.NaN : Number(cleaned);
}

export const CODE_PATTERN = /^[A-Za-z0-9_-]{1,20}$/;
export const CODE_HINT = "Mã chỉ gồm chữ không dấu, số, gạch ngang hoặc gạch dưới, tối đa 20 ký tự.";

/**
 * A person's name for display. The five seeded accounts are named "<role> Demo" (for example "Tài xế Demo"); the
 * trailing " Demo" is dropped on screen only. The stored name, the username and the user id are never changed, and
 * forms that edit the name keep showing the stored value.
 */
export function personName(name: string | null | undefined): string {
  return (name ?? "").replace(/\s+Demo$/, "");
}
