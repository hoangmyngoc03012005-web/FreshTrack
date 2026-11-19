import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Navigate, useLocation } from "react-router-dom";

import Logo from "../components/Logo";
import { api, ApiError } from "../lib/api";
import { SESSION_KEY, useSession } from "../lib/session";
import type { Session } from "../lib/types";

const INPUT =
  "w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 outline-none focus:border-teal-600 focus:ring-2 focus:ring-teal-600/25";

const HIGHLIGHTS = [
  "Tối ưu tuyến giao hàng cho 1 kho và 18 cửa hàng",
  "Giám sát nhiệt độ từng xe trong suốt hành trình",
  "Theo dõi tuyến, nhiệt độ và cảnh báo tập trung",
];

function RouteArt() {
  return (
    <svg viewBox="0 0 400 260" className="absolute inset-x-0 bottom-0 w-full text-teal-400/30" fill="none" aria-hidden="true">
      <path d="M-10 220 C70 170 110 240 180 190 S290 90 410 120" stroke="currentColor" strokeWidth="2" strokeDasharray="6 8" />
      <path d="M-10 130 C60 150 120 90 200 120 S320 220 410 200" stroke="currentColor" strokeWidth="2" />
      {[[62, 192], [180, 190], [294, 118], [120, 111], [262, 165]].map(([cx, cy]) => (
        <circle key={`${cx}-${cy}`} cx={cx} cy={cy} r="6" fill="currentColor" />
      ))}
    </svg>
  );
}

export default function LoginPage() {
  const { data: session } = useSession();
  const queryClient = useQueryClient();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const login = useMutation({
    mutationFn: () => api<Session>("/auth/login", "POST", { username: username.trim(), password }),
    onSuccess: (data) => queryClient.setQueryData(SESSION_KEY, data),
    onError: (e) => setError(e instanceof ApiError ? e.message : "Đã xảy ra lỗi. Vui lòng thử lại."),
  });

  if (session) {
    const from = (location.state as { from?: string } | null)?.from;
    return <Navigate to={from ?? "/"} replace />;
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!username.trim() || !password) {
      setError("Vui lòng nhập tên đăng nhập và mật khẩu.");
      return;
    }
    setError(null);
    login.mutate();
  }

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[1.1fr_1fr]">
      <aside className="relative hidden overflow-hidden bg-navy-900 p-12 lg:flex lg:flex-col">
        <Logo />
        <div className="relative z-10 mt-24 max-w-md">
          <h1 className="text-4xl font-semibold leading-tight text-white">
            Tối ưu tuyến vận chuyển và giám sát chuỗi lạnh
          </h1>
          <ul className="mt-8 space-y-3">
            {HIGHLIGHTS.map((text) => (
              <li key={text} className="flex items-start gap-3 text-slate-300">
                <span className="mt-2 size-2 shrink-0 rounded-full bg-teal-400" />
                {text}
              </li>
            ))}
          </ul>
        </div>
        <RouteArt />
      </aside>

      <main className="flex min-h-screen items-center justify-center bg-white p-6 lg:min-h-0">
        <form onSubmit={submit} noValidate className="w-full max-w-sm">
          <div className="mb-8 lg:hidden">
            <Logo light={false} />
          </div>
          <h2 className="text-2xl font-semibold text-slate-900">Đăng nhập</h2>
          <p className="mb-8 mt-1 text-sm text-slate-500">Sử dụng tài khoản được cấp để truy cập hệ thống.</p>

          <label htmlFor="username" className="mb-1 block text-sm font-medium text-slate-700">Tên đăng nhập</label>
          <input id="username" className={`${INPUT} mb-5`} value={username} autoComplete="username" autoFocus onChange={(e) => setUsername(e.target.value)} />

          <label htmlFor="password" className="mb-1 block text-sm font-medium text-slate-700">Mật khẩu</label>
          <div className="relative mb-5">
            <input id="password" type={showPassword ? "text" : "password"} className={`${INPUT} pr-16`} value={password} autoComplete="current-password" onChange={(e) => setPassword(e.target.value)} />
            <button type="button" onClick={() => setShowPassword((value) => !value)} className="absolute inset-y-0 right-0 px-3 text-sm font-medium text-teal-700 hover:text-teal-900">
              {showPassword ? "Ẩn" : "Hiện"}
            </button>
          </div>

          {error && <p role="alert" className="mb-5 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}

          <button type="submit" disabled={login.isPending} className="w-full rounded-lg bg-teal-700 py-2.5 font-semibold text-white transition-colors hover:bg-teal-800 disabled:opacity-60">
            {login.isPending ? "Đang đăng nhập..." : "Đăng nhập"}
          </button>
        </form>
      </main>
    </div>
  );
}
