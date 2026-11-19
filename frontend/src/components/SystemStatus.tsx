import { useQuery } from "@tanstack/react-query";

import { api } from "../lib/api";
import Icon, { SectionTitle, type IconName } from "./Icon";

type Health = { status: string; database: string; foreign_keys: boolean };
type CheckState = "checking" | "ok" | "error";

const LABELS: Record<CheckState, { text: string; className: string }> = {
  checking: { text: "Đang kiểm tra", className: "bg-slate-100 text-slate-700" },
  ok: { text: "Hoạt động", className: "bg-emerald-100 text-emerald-800" },
  error: { text: "Lỗi kết nối", className: "bg-red-100 text-red-800" },
};

function StatusRow({ name, state, icon }: { name: string; state: CheckState; icon: IconName }) {
  const label = LABELS[state];
  return (
    <div className="flex items-center justify-between gap-3 border-t border-slate-200 py-3">
      <span className="flex items-center gap-3 text-sm text-slate-700"><Icon name={icon} className="size-[18px] text-slate-400" />{name}</span>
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
    <section className="rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
      <SectionTitle icon="activity" className="mb-4">Trạng thái hệ thống</SectionTitle>
      <StatusRow icon="monitor" name="Giao diện" state="ok" />
      <StatusRow icon="server" name="Máy chủ ứng dụng" state={backend} />
      <StatusRow icon="database" name="Cơ sở dữ liệu" state={database} />
    </section>
  );
}
