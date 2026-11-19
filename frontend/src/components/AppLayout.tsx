import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { NavLink, Outlet, useNavigate } from "react-router-dom";

import { canViewAlerts, receivesEscalations } from "../lib/alerts";
import { api } from "../lib/api";
import { levelOf, SESSION_KEY } from "../lib/session";
import { NO_ACCESS, type AlertSummary, type Session } from "../lib/types";
import Logo from "./Logo";
import RoleBadge from "./RoleBadge";

function navClass({ isActive }: { isActive: boolean }) {
  return `block whitespace-nowrap rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
    isActive ? "bg-teal-500/20 text-white" : "text-slate-300 hover:bg-white/5 hover:text-white"
  }`;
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

  return (
    <div className="min-h-screen md:flex">
      <aside className="flex min-w-0 shrink-0 flex-col gap-4 bg-navy-900 p-4 md:min-h-screen md:w-64 md:gap-8 md:p-5">
        <Logo />
        {/* Small screens: the menu scrolls sideways inside itself instead of widening the page. */}
        <nav className="flex gap-1 overflow-x-auto md:flex-col md:overflow-visible" aria-label="Điều hướng chính">
          <NavLink to="/" end className={navClass}>
            Trang chủ
          </NavLink>
          {levelOf(session, "F6") === "Xem" && (
            <NavLink to="/tong-quan" className={navClass}>
              Tổng quan vận chuyển
            </NavLink>
          )}
          {levelOf(session, "F1") !== NO_ACCESS && (
            <NavLink to="/du-lieu-phan-phoi" className={navClass}>
              Dữ liệu phân phối
            </NavLink>
          )}
          {["Sửa", "Xem"].includes(levelOf(session, "F2") ?? "") && (
            <NavLink to="/lap-tuyen" className={navClass}>
              Lập tuyến
            </NavLink>
          )}
          {["Sửa", "Xem"].includes(levelOf(session, "F2") ?? "") && (
            <NavLink to="/chuyen-giao-hang" className={navClass}>
              Chuyến giao hàng
            </NavLink>
          )}
          {levelOf(session, "F2") === "Xem chuyến của mình" && (
            <NavLink to="/chuyen-cua-toi" className={navClass}>
              Chuyến của tôi
            </NavLink>
          )}
          {levelOf(session, "F4") === "Xem" && (
            <NavLink to="/giam-sat-nhiet-do" className={navClass}>
              Giám sát nhiệt độ
            </NavLink>
          )}
          {alertsVisible && (
            <NavLink to="/canh-bao-nhiet-do" className={navClass}>
              <span className="flex items-center justify-between gap-2">
                Cảnh báo nhiệt độ
                {Boolean(badge) && (
                  <span className="rounded-full bg-red-600 px-2 py-0.5 text-xs font-semibold text-white"
                    aria-label={receivesEscalations(session) ? `${badge} cảnh báo quá hạn` : `${badge} cảnh báo đang mở`}>
                    {badge}
                  </span>
                )}
              </span>
            </NavLink>
          )}
          {levelOf(session, "F6") === "Xem" && (
            <NavLink to="/tra-cuu-lich-su" className={navClass}>
              Tra cứu lịch sử
            </NavLink>
          )}
          {levelOf(session, "F3") !== NO_ACCESS && (
            <NavLink to="/danh-gia-hieu-qua" className={navClass}>
              Đánh giá hiệu quả
            </NavLink>
          )}
          {levelOf(session, "F7") === "Sửa" && (
            <NavLink to="/quan-tri/tai-khoan" className={navClass}>
              Quản lý tài khoản
            </NavLink>
          )}
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-end gap-x-4 gap-y-2 border-b border-slate-200 bg-white px-4 py-3 md:px-8">
          <span className="text-sm font-medium text-slate-900">{session.user.display_name}</span>
          <RoleBadge role={session.user.role} />
          <button
            type="button"
            onClick={() => logout.mutate()}
            disabled={logout.isPending}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-100 disabled:opacity-60"
          >
            Đăng xuất
          </button>
        </header>
        <main className="flex-1 p-4 md:p-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
