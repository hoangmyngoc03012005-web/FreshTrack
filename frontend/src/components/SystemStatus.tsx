import { useQuery } from "@tanstack/react-query";

import { api } from "../lib/api";

type Health = { status: string; database: string; foreign_keys: boolean };
type CheckState = "checking" | "ok" | "error";

const LABELS: Record<CheckState, { text: string; className: string }> = {
  checking: { text: "Đang kiểm tra", className: "bg-slate-100 text-slate-700" },
  ok: { text: "Hoạt động", className: "bg-emerald-100 text-emerald-800" },
  error: { text: "Lỗi kết nối", className: "bg-red-100 text-red-800" },
};

function StatusRow({ name, state }: { name: string; state: CheckState }) {
  const label = LABELS[state];
  return (
    <div className="flex items-center justify-between gap-3 border-t border-slate-200 py-3">
      <span className="text-sm text-slate-700">{name}</span>
      <span className={`whitespace-nowrap rounded-full px-3 py-1 text-xs font-semibold ${label.className}`}>
        {label.text}
      </span>
    </div>
  );
}

export default function SystemStatus() {
  const { data, isError } = useQuery({ queryKey: ["health"], queryFn: () => api<Health>("/health") });

  const backend: CheckState = isError ? "error" : data ? "ok" : "checking";
  const database: CheckState = isError ? "error" : data ? (data.foreign_keys ? "ok" : "error") : "checking";

  return (
    <section className="rounded-xl bg-white p-6 shadow-sm ring-1 ring-slate-200">
      <h2 className="mb-4 text-base font-semibold text-slate-900">Trạng thái hệ thống</h2>
      <StatusRow name="Frontend (React + Tailwind)" state="ok" />
      <StatusRow name="Backend (FastAPI)" state={backend} />
      <StatusRow name="Database (SQLite, khóa ngoại)" state={database} />
    </section>
  );
}
