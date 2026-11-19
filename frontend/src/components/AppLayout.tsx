import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";

import { canViewAlerts, receivesEscalations } from "../lib/alerts";
import { api } from "../lib/api";
import { personName } from "../lib/format";
import { levelOf, SESSION_KEY } from "../lib/session";
import { NO_ACCESS, type AlertSummary, type Session } from "../lib/types";
import Icon, { type IconName } from "./Icon";
import Logo from "./Logo";
import RoleBadge from "./RoleBadge";

function navClass({ isActive }: { isActive: boolean }) {
  return `group relative flex items-center gap-3 whitespace-nowrap rounded-lg px-3 py-2.5 text-[0.9375rem] font-medium transition-colors ${
    isActive
      ? "bg-teal-500/20 text-white shadow-[inset_3px_0_0_var(--color-teal-400)]"
      : "text-slate-300 hover:bg-white/5 hover:text-white"
  }`;
}

/** One sidebar entry: the icon is decorative, the visible text stays the accessible name. */
function NavItem({ to, icon, end, children }: { to: string; icon: IconName; end?: boolean; children: ReactNode }) {
  return (
    <NavLink to={to} end={end} className={navClass}>
      {({ isActive }) => (
        <>
          <Icon name={icon} className={`size-5 ${isActive ? "text-teal-300" : "text-slate-400 group-hover:text-slate-200"}`} />
          {children}
        </>
      )}
    </NavLink>
  );
}

export default function AppLayout({ session }: { session: Session }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const alertsVisible = canViewAlerts(session);
  const alertSummary = useQuery({
    queryKey: ["alerts", "summary"],
    queryFn: () => api<AlertSummary>("/alerts/summary"),
    enabled: alertsVisible,
    refetchInterval: 10000,
  });
  // The Operations manager's badge counts the overdue Critical alerts reported to them (BRULE08).
  const badge = receivesEscalations(session) ? alertSummary.data?.escalated_open : alertSummary.data?.open;
  const logout = useMutation({
    mutationFn: () => api<void>("/auth/logout", "POST"),
    onSuccess: () => {
      navigate("/dang-nhap", { replace: true });
      queryClient.clear();
      queryClient.setQueryData(SESSION_KEY, null);
    },
  });
  const name = personName(session.user.display_name);

  return (
    // From md up the frame is exactly one screen high: the sidebar stays fixed on the left (scrolling inside itself
    // when the menu is taller than the screen) and only the content column on the right scrolls.
    <div className="min-h-screen md:flex md:h-screen md:overflow-hidden">
      <aside className="flex min-w-0 shrink-0 flex-col gap-4 bg-navy-900 p-4 md:h-full md:w-64 md:gap-7 md:overflow-y-auto md:px-4 md:py-6">
        <div className="md:px-2">
          <Logo />
        </div>
        {/* Small screens: the menu scrolls sideways inside itself instead of widening the page. */}
        <nav className="flex gap-1 overflow-x-auto md:flex-col md:gap-1.5 md:overflow-visible" aria-label="Điều hướng chính">
          <NavItem to="/" end icon="home">Trang chủ</NavItem>
          {levelOf(session, "F6") === "Xem" && <NavItem to="/tong-quan" icon="dashboard">Tổng quan vận chuyển</NavItem>}
          {levelOf(session, "F1") !== NO_ACCESS && <NavItem to="/du-lieu-phan-phoi" icon="database">Dữ liệu phân phối</NavItem>}
          {["Sửa", "Xem"].includes(levelOf(session, "F2") ?? "") && <NavItem to="/lap-tuyen" icon="route">Lập tuyến</NavItem>}
          {["Sửa", "Xem"].includes(levelOf(session, "F2") ?? "") && <NavItem to="/chuyen-giao-hang" icon="truck">Chuyến giao hàng</NavItem>}
          {levelOf(session, "F2") === "Xem chuyến của mình" && <NavItem to="/chuyen-cua-toi" icon="clipboard">Chuyến của tôi</NavItem>}
          {levelOf(session, "F4") === "Xem" && <NavItem to="/giam-sat-nhiet-do" icon="thermometer">Giám sát nhiệt độ</NavItem>}
          {alertsVisible && (
            <NavItem to="/canh-bao-nhiet-do" icon="bell">
              <span className="flex flex-1 items-center justify-between gap-2">
                Cảnh báo nhiệt độ
                {Boolean(badge) && (
                  <span className="rounded-full bg-red-600 px-2 py-0.5 text-xs font-semibold text-white"
                    aria-label={receivesEscalations(session) ? `${badge} cảnh báo quá hạn` : `${badge} cảnh báo đang mở`}>
                    {badge}
                  </span>
                )}
              </span>
            </NavItem>
          )}
          {levelOf(session, "F6") === "Xem" && <NavItem to="/tra-cuu-lich-su" icon="history">Tra cứu lịch sử</NavItem>}
          {levelOf(session, "F3") !== NO_ACCESS && <NavItem to="/danh-gia-hieu-qua" icon="chart">Đánh giá hiệu quả</NavItem>}
          {levelOf(session, "F7") === "Sửa" && <NavItem to="/quan-tri/tai-khoan" icon="users">Quản lý tài khoản</NavItem>}
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col md:h-full md:overflow-y-auto">
        {/* z-index above Leaflet's panes and controls (up to 1000), so a map never scrolls over the header. */}
        <header className="flex flex-wrap items-center justify-end gap-x-4 gap-y-2 border-b border-slate-200 bg-white px-4 py-2.5 md:sticky md:top-0 md:z-1100 md:px-6">
          <div className="flex items-center gap-3">
            <span className="flex size-9 items-center justify-center rounded-full bg-navy-800 text-sm font-semibold text-white" aria-hidden="true">
              {name.trim().charAt(0).toUpperCase() || "?"}
            </span>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="text-sm font-semibold text-slate-900">{name}</span>
              <RoleBadge role={session.user.role} />
            </div>
          </div>
          <button
            type="button"
            onClick={() => logout.mutate()}
            disabled={logout.isPending}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-100 disabled:opacity-60"
          >
            <Icon name="logout" className="size-4" />
            Đăng xuất
          </button>
        </header>
        <main className="flex-1 p-4 md:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
