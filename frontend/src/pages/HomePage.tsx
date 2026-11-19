import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import RoleBadge from "../components/RoleBadge";
import SystemStatus from "../components/SystemStatus";
import { receivesEscalations } from "../lib/alerts";
import { api } from "../lib/api";
import { useSession } from "../lib/session";
import { NO_ACCESS, type AlertSummary } from "../lib/types";

/** Operations manager: overdue Critical alerts stay on record in D7, so they show here at any login. */
function EscalationNotice() {
  const summary = useQuery({ queryKey: ["alerts", "summary"], queryFn: () => api<AlertSummary>("/alerts/summary"), refetchInterval: 10000 });
  const count = summary.data?.escalated_open ?? 0;
  if (!count) return null;
  return (
    <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-red-50 px-5 py-4 ring-1 ring-red-200">
      <p className="text-sm text-red-900"><span aria-hidden="true">■ </span><strong className="font-semibold">{count} cảnh báo Critical quá hạn xác nhận</strong> đã được báo lên Quản lý vận hành (BRULE08).</p>
      <Link to="/canh-bao-nhiet-do" className="rounded-lg bg-red-700 px-3 py-1.5 text-sm font-semibold text-white hover:bg-red-800">Xem cảnh báo</Link>
    </div>
  );
}

function LevelBadge({ level }: { level: string }) {
  if (level === NO_ACCESS) {
    return <span className="text-sm text-slate-400">Không có quyền</span>;
  }
  const strong = level === "Sửa" || level === "Xử lý";
  return (
    <span className={`inline-block rounded-full px-2.5 py-1 text-xs font-semibold ${strong ? "bg-teal-100 text-teal-800" : "bg-sky-100 text-sky-800"}`}>
      {level}
    </span>
  );
}

export default function HomePage() {
  const { data: session } = useSession();
  if (!session) return null;
  const { user, permissions } = session;

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">Xin chào, {user.display_name}</h1>
        <p className="mt-1 text-sm text-slate-500">Thông tin tài khoản và phạm vi quyền của bạn trong hệ thống.</p>
      </div>
      {receivesEscalations(session) && <EscalationNotice />}

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-xl bg-white p-6 shadow-sm ring-1 ring-slate-200">
          <h2 className="mb-4 text-base font-semibold text-slate-900">Tài khoản</h2>
          <dl className="text-sm">
            {[["Mã người dùng", user.user_id], ["Tên đăng nhập", user.username], ["Tên hiển thị", user.display_name]].map(([term, value]) => (
              <div key={term} className="flex justify-between gap-3 border-t border-slate-200 py-3">
                <dt className="text-slate-500">{term}</dt>
                <dd className="font-medium text-slate-900">{value}</dd>
              </div>
            ))}
            <div className="flex items-center justify-between gap-3 border-t border-slate-200 py-3">
              <dt className="text-slate-500">Vai trò</dt>
              <dd><RoleBadge role={user.role} /></dd>
            </div>
          </dl>
        </section>
        <SystemStatus />
      </div>

      <section className="overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-slate-200">
        <h2 className="p-6 pb-4 text-base font-semibold text-slate-900">Quyền theo vai trò {user.role}</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th scope="col" className="px-6 py-3 font-semibold">Mã</th>
                <th scope="col" className="px-6 py-3 font-semibold">Chức năng</th>
                <th scope="col" className="px-6 py-3 font-semibold">Mức quyền</th>
              </tr>
            </thead>
            <tbody>
              {permissions.map((permission) => (
                <tr key={permission.code} className="border-t border-slate-200">
                  <td className="px-6 py-3 font-medium text-slate-900">{permission.code}</td>
                  <td className="px-6 py-3 text-slate-700">{permission.name}</td>
                  <td className="px-6 py-3"><LevelBadge level={permission.level} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
