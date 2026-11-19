import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import Icon, { PageHeading, SectionTitle, type IconName } from "../components/Icon";
import RoleBadge from "../components/RoleBadge";
import SystemStatus from "../components/SystemStatus";
import { receivesEscalations } from "../lib/alerts";
import { api } from "../lib/api";
import { personName } from "../lib/format";
import { useSession } from "../lib/session";
import { NO_ACCESS, type AlertSummary } from "../lib/types";

/** Same icon as the matching sidebar item, so a function is recognised everywhere by one picture. */
const FUNCTION_ICONS: Record<string, IconName> = {
  F1: "database", F2: "route", F3: "chart", F4: "thermometer", F5: "bell", F6: "dashboard", F7: "users",
};

/** Operations manager: overdue Critical alerts stay on record in D7, so they show here at any login. */
function EscalationNotice() {
  const summary = useQuery({ queryKey: ["alerts", "summary"], queryFn: () => api<AlertSummary>("/alerts/summary"), refetchInterval: 10000 });
  const count = summary.data?.escalated_open ?? 0;
  if (!count) return null;
  return (
    <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-red-50 px-5 py-4 ring-1 ring-red-200">
      <p className="flex items-center gap-2.5 text-sm text-red-900">
        <Icon name="alert" className="size-5 text-red-700" />
        <span><strong className="font-semibold">{count} cảnh báo Critical quá hạn xác nhận</strong> đã được báo lên Quản lý vận hành.</span>
      </p>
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

function AccountRow({ icon, term, children }: { icon: IconName; term: string; children: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3 border-t border-slate-200 py-3">
      <dt className="flex items-center gap-3 text-slate-600"><Icon name={icon} className="size-[18px] text-slate-400" />{term}</dt>
      <dd className="font-semibold text-slate-900">{children}</dd>
    </div>
  );
}

export default function HomePage() {
  const { data: session } = useSession();
  if (!session) return null;
  const { user, permissions } = session;

  return (
    <div className="mx-auto max-w-360 space-y-5">
      <PageHeading icon="home" title={<>Xin chào, {personName(user.display_name)}</>}>
        Thông tin tài khoản và phạm vi quyền của bạn trong hệ thống.
      </PageHeading>
      {receivesEscalations(session) && <EscalationNotice />}

      <div className="grid gap-5 lg:grid-cols-2">
        <section className="rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
          <SectionTitle icon="idCard" className="mb-4">Tài khoản</SectionTitle>
          <dl className="text-sm">
            <AccountRow icon="idCard" term="Mã người dùng">{user.user_id}</AccountRow>
            <AccountRow icon="user" term="Tên đăng nhập">{user.username}</AccountRow>
            <AccountRow icon="user" term="Tên hiển thị">{personName(user.display_name)}</AccountRow>
            <AccountRow icon="users" term="Vai trò"><RoleBadge role={user.role} /></AccountRow>
          </dl>
        </section>
        <SystemStatus />
      </div>

      <section className="overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-slate-200">
        <SectionTitle icon="shield" className="px-5 pb-3 pt-4">Quyền theo vai trò {user.role}</SectionTitle>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-y border-slate-200 bg-slate-50 text-xs uppercase tracking-wide text-slate-600">
              <tr>
                <th scope="col" className="w-20 px-5 py-3 font-semibold">Mã</th>
                <th scope="col" className="px-5 py-3 font-semibold">Chức năng</th>
                <th scope="col" className="px-5 py-3 font-semibold">Mức quyền</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {permissions.map((permission) => (
                <tr key={permission.code} className="hover:bg-slate-50/70">
                  <td className="px-5 py-3 font-semibold text-slate-900">{permission.code}</td>
                  <td className="px-5 py-3 text-slate-700">
                    <span className="flex items-center gap-3">
                      <Icon name={FUNCTION_ICONS[permission.code] ?? "list"} className="size-[18px] text-teal-700" />
                      {permission.name}
                    </span>
                  </td>
                  <td className="px-5 py-3"><LevelBadge level={permission.level} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
