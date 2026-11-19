const ROLE_STYLES: Record<string, string> = {
  "Điều phối viên": "bg-sky-100 text-sky-800",
  "Giám sát chuỗi lạnh": "bg-teal-100 text-teal-800",
  "Tài xế": "bg-amber-100 text-amber-800",
  "Quản lý vận hành": "bg-indigo-100 text-indigo-800",
  "Quản trị hệ thống": "bg-slate-200 text-slate-800",
};

export default function RoleBadge({ role }: { role: string }) {
  return (
    <span className={`inline-block whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-semibold ${ROLE_STYLES[role] ?? "bg-slate-100"}`}>
      {role}
    </span>
  );
}
