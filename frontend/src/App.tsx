import type { ReactNode } from "react";
import { F5_VIEW_LEVELS } from "./lib/alerts";
import AlertsPage from "./pages/AlertsPage";
import DashboardPage from "./pages/DashboardPage";
import HistoryPage from "./pages/HistoryPage";
import { Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";

import AppLayout from "./components/AppLayout";
import { levelOf, useSession } from "./lib/session";
import { NO_ACCESS } from "./lib/types";
import DistributionPage from "./pages/DistributionPage";
import EvaluationPage from "./pages/EvaluationPage";
import ForbiddenPage from "./pages/ForbiddenPage";
import HomePage from "./pages/HomePage";
import LoginPage from "./pages/LoginPage";
import RoutingPage from "./pages/RoutingPage";
import TelemetryPage from "./pages/TelemetryPage";
import TripsPage from "./pages/TripsPage";
import MyTripsPage from "./pages/MyTripsPage";
import UsersPage from "./pages/UsersPage";

function FullPageMessage({ children }: { children: ReactNode }) {
  return <div className="flex min-h-screen items-center justify-center text-slate-500">{children}</div>;
}

function RequireLogin() {
  const { data: session, isPending, isError } = useSession();
  const location = useLocation();

  if (isPending) return <FullPageMessage>Đang tải...</FullPageMessage>;
  if (isError) return <FullPageMessage>Không kết nối được máy chủ. Vui lòng tải lại trang.</FullPageMessage>;
  if (!session) return <Navigate to="/dang-nhap" replace state={{ from: location.pathname }} />;
  return <AppLayout session={session} />;
}

/** Shows the page only when the role's level on `code` is one of `levels` (any access if omitted). */
function RequireFunction({ code, levels }: { code: string; levels?: string[] }) {
  const { data: session } = useSession();
  const level = session ? levelOf(session, code) : undefined;
  const allowed = level !== undefined && level !== NO_ACCESS && (!levels || levels.includes(level));
  return allowed ? <Outlet /> : <ForbiddenPage />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/dang-nhap" element={<LoginPage />} />
      <Route element={<RequireLogin />}>
        <Route index element={<HomePage />} />
        <Route element={<RequireFunction code="F6" levels={["Xem"]} />}>
          <Route path="/tong-quan" element={<DashboardPage />} />
          <Route path="/tra-cuu-lich-su" element={<HistoryPage />} />
        </Route>
        <Route element={<RequireFunction code="F1" />}>
          <Route path="/du-lieu-phan-phoi" element={<DistributionPage />} />
        </Route>
        <Route element={<RequireFunction code="F2" levels={["Sửa", "Xem"]} />}>
          <Route path="/lap-tuyen" element={<RoutingPage />} />
          <Route path="/chuyen-giao-hang" element={<TripsPage />} />
        </Route>
        <Route element={<RequireFunction code="F2" levels={["Xem chuyến của mình"]} />}>
          <Route path="/chuyen-cua-toi" element={<MyTripsPage />} />
        </Route>
        <Route element={<RequireFunction code="F4" levels={["Xem"]} />}>
          <Route path="/giam-sat-nhiet-do" element={<TelemetryPage />} />
        </Route>
        <Route element={<RequireFunction code="F5" levels={F5_VIEW_LEVELS} />}>
          <Route path="/canh-bao-nhiet-do" element={<AlertsPage />} />
        </Route>
        <Route element={<RequireFunction code="F3" />}>
          <Route path="/danh-gia-hieu-qua" element={<EvaluationPage />} />
        </Route>
        <Route element={<RequireFunction code="F7" levels={["Sửa"]} />}>
          <Route path="/quan-tri/tai-khoan" element={<UsersPage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
