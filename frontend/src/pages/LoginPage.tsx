import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Navigate, useLocation } from "react-router-dom";

import Icon, { type IconName } from "../components/Icon";
import Logo from "../components/Logo";
import { api, ApiError } from "../lib/api";
import { SESSION_KEY, useSession } from "../lib/session";
import type { Session } from "../lib/types";

const INPUT =
  "w-full rounded-xl border border-slate-300 bg-white py-3 pl-11 text-base text-slate-900 outline-none transition-shadow placeholder:text-slate-400 focus:border-teal-600 focus:ring-4 focus:ring-teal-600/15";

const HIGHLIGHTS: { icon: IconName; text: string }[] = [
  { icon: "route", text: "Tối ưu tuyến giao hàng cho 1 kho và 18 cửa hàng" },
  { icon: "thermometer", text: "Giám sát nhiệt độ từng xe trong suốt hành trình" },
  { icon: "dashboard", text: "Theo dõi tuyến, nhiệt độ và cảnh báo tập trung" },
];

/** A refrigerated truck drawn at the origin, facing right (about 120 × 58). */
function Truck({ x, y, scale = 1 }: { x: number; y: number; scale?: number }) {
  return (
    <g transform={`translate(${x} ${y}) scale(${scale})`}>
      <ellipse cx="60" cy="58" rx="62" ry="6" fill="#020617" opacity="0.35" />
      <rect x="0" y="0" width="82" height="44" rx="4" fill="#f1f5f9" />
      <rect x="0" y="34" width="82" height="10" fill="#cbd5e1" />
      <path d="M41 10v22M31.5 15.5l19 11M31.5 26.5l19-11" stroke="#14b8a6" strokeWidth="2.6" strokeLinecap="round" />
      <path d="M84 12h20l14 16v16H84z" fill="#e2e8f0" />
      <path d="M90 16h13l9 11H90z" fill="#0b2233" opacity="0.85" />
      <rect x="114" y="34" width="5" height="4" rx="1" fill="#fde68a" />
      <circle cx="22" cy="48" r="8" fill="#0f172a" /><circle cx="22" cy="48" r="3.5" fill="#94a3b8" />
      <circle cx="100" cy="48" r="8" fill="#0f172a" /><circle cx="100" cy="48" r="3.5" fill="#94a3b8" />
    </g>
  );
}

/** Map pin, tip at (x, y). */
function Pin({ x, y }: { x: number; y: number }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <ellipse cx="0" cy="1" rx="9" ry="3" fill="#2dd4bf" opacity="0.35" />
      <path d="M0 0c-6-8-11-13-11-20a11 11 0 0 1 22 0c0 7-5 12-11 20z" fill="#2dd4bf" />
      <circle cx="0" cy="-20" r="4.2" fill="#0b2233" />
    </g>
  );
}

/** Logistics illustration: cold-storage warehouse, delivery route with stops and refrigerated trucks. */
function LogisticsArt() {
  return (
    <svg viewBox="0 0 560 300" className="max-h-[36vh] w-full" fill="none" aria-hidden="true">
      {/* city skyline */}
      <g fill="#1b4361" opacity="0.55">
        <rect x="300" y="40" width="26" height="120" /><rect x="330" y="70" width="34" height="90" /><rect x="368" y="20" width="22" height="140" />
        <rect x="394" y="60" width="30" height="100" /><rect x="428" y="35" width="24" height="125" /><rect x="456" y="80" width="40" height="80" />
        <rect x="500" y="50" width="26" height="110" /><rect x="530" y="90" width="30" height="70" />
      </g>
      <g fill="#5eead4" opacity="0.35">
        {[[306, 52], [306, 72], [374, 34], [374, 58], [374, 82], [434, 48], [434, 72], [506, 64], [506, 88], [338, 84], [400, 74], [462, 94]].map(([x, y]) => (
          <rect key={`${x}-${y}`} x={x} y={y} width="5" height="7" />
        ))}
      </g>
      <ellipse cx="290" cy="250" rx="300" ry="70" fill="#14b8a6" opacity="0.08" />

      {/* warehouse */}
      <g>
        <ellipse cx="118" cy="212" rx="104" ry="12" fill="#020617" opacity="0.35" />
        <path d="M22 120 118 88l96 32v88H22z" fill="#e2e8f0" />
        <path d="M14 122 118 84l104 38" stroke="#14b8a6" strokeWidth="6" strokeLinejoin="round" />
        <rect x="22" y="120" width="192" height="12" fill="#cbd5e1" />
        <rect x="44" y="150" width="40" height="58" rx="2" fill="#94a3b8" />
        <path d="M44 162h40M44 174h40M44 186h40M44 198h40" stroke="#cbd5e1" strokeWidth="2" />
        <rect x="98" y="150" width="40" height="58" rx="2" fill="#94a3b8" />
        <path d="M98 162h40M98 174h40M98 186h40M98 198h40" stroke="#cbd5e1" strokeWidth="2" />
        <rect x="152" y="146" width="46" height="26" rx="3" fill="#0b2233" />
        <path d="M175 151v16M168 155l14 8M168 163l14-8" stroke="#2dd4bf" strokeWidth="2" strokeLinecap="round" />
      </g>

      {/* delivery route */}
      <path d="M150 214c60 30 120 36 190 18s120-56 210-48" stroke="#2dd4bf" strokeWidth="10" opacity="0.15" strokeLinecap="round" />
      <path d="M150 214c60 30 120 36 190 18s120-56 210-48" stroke="#2dd4bf" strokeWidth="3" strokeLinecap="round" />
      <path d="M20 282c80-20 150-6 230-18s170-54 300-40" stroke="#5eead4" strokeWidth="2" strokeDasharray="7 9" opacity="0.6" strokeLinecap="round" />
      <Pin x={262} y={238} />
      <Pin x={410} y={196} />
      <Pin x={520} y={186} />
      <Pin x={96} y={278} />

      <Truck x={200} y={170} scale={0.72} />
      <Truck x={318} y={214} scale={1} />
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
    <div className="flex min-h-screen bg-gradient-to-br from-slate-100 via-slate-50 to-teal-50 lg:p-6">
      <div className="flex w-full overflow-hidden bg-white lg:grid lg:grid-cols-[1.15fr_1fr] lg:rounded-3xl lg:shadow-xl lg:ring-1 lg:ring-slate-200">
        <aside className="relative hidden flex-col overflow-hidden bg-gradient-to-br from-navy-950 via-navy-900 to-navy-800 px-12 pb-6 pt-11 lg:flex">
          <Logo />
          <div className="relative z-10 mt-10 max-w-xl xl:mt-14">
            <h1 className="text-4xl font-semibold leading-tight text-white xl:text-[2.6rem]">
              Tối ưu tuyến vận chuyển và giám sát chuỗi lạnh
            </h1>
            <ul className="mt-8 space-y-4">
              {HIGHLIGHTS.map(({ icon, text }) => (
                <li key={text} className="flex items-center gap-3.5 text-base text-slate-200">
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-teal-400/15 text-teal-300 ring-1 ring-teal-300/25">
                    <Icon name={icon} className="size-5" />
                  </span>
                  {text}
                </li>
              ))}
            </ul>
          </div>
          <div className="mt-auto pt-8">
            <LogisticsArt />
          </div>
        </aside>

        <main className="flex flex-1 items-center justify-center p-6 sm:p-10">
          <div className="w-full max-w-md">
            <div className="mb-8 lg:hidden">
              <Logo light={false} />
            </div>
            <form onSubmit={submit} noValidate className="rounded-2xl bg-white p-7 shadow-lg ring-1 ring-slate-200 sm:p-9">
              <div className="flex flex-col items-center text-center">
                <span className="flex size-16 items-center justify-center rounded-full bg-teal-50 text-teal-700 ring-8 ring-teal-50/60">
                  <Icon name="lock" className="size-7" />
                </span>
                <h2 className="mt-5 text-2xl font-semibold text-slate-900">Đăng nhập</h2>
                <p className="mt-1.5 text-sm text-slate-500">Sử dụng tài khoản được cấp để truy cập hệ thống.</p>
              </div>

              <label htmlFor="username" className="mb-1.5 mt-8 block text-sm font-medium text-slate-700">Tên đăng nhập</label>
              <div className="relative">
                <Icon name="user" className="pointer-events-none absolute left-3.5 top-1/2 size-5 -translate-y-1/2 text-slate-400" />
                <input id="username" className={`${INPUT} pr-4`} placeholder="Nhập tên đăng nhập" value={username} autoComplete="username" autoFocus onChange={(e) => setUsername(e.target.value)} />
              </div>

              <label htmlFor="password" className="mb-1.5 mt-5 block text-sm font-medium text-slate-700">Mật khẩu</label>
              <div className="relative">
                <Icon name="lock" className="pointer-events-none absolute left-3.5 top-1/2 size-5 -translate-y-1/2 text-slate-400" />
                <input id="password" type={showPassword ? "text" : "password"} className={`${INPUT} pr-12`} placeholder="Nhập mật khẩu" value={password} autoComplete="current-password" onChange={(e) => setPassword(e.target.value)} />
                <button type="button" onClick={() => setShowPassword((value) => !value)}
                  aria-label={showPassword ? "Ẩn mật khẩu" : "Hiện mật khẩu"} aria-pressed={showPassword}
                  className="absolute inset-y-0 right-0 flex items-center px-3.5 text-slate-500 hover:text-teal-700">
                  <Icon name={showPassword ? "eyeOff" : "eye"} className="size-5" />
                </button>
              </div>

              {error && <p role="alert" className="mt-5 flex items-start gap-2 rounded-lg bg-red-50 px-3 py-2.5 text-sm text-red-800"><Icon name="alert" className="mt-0.5 size-4" />{error}</p>}

              <button type="submit" disabled={login.isPending}
                className="mt-7 flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-teal-600 to-teal-700 py-3 text-base font-semibold text-white shadow-sm transition-colors hover:from-teal-700 hover:to-teal-800 focus:outline-none focus-visible:ring-4 focus-visible:ring-teal-600/30 disabled:opacity-60">
                {login.isPending ? "Đang đăng nhập..." : <><Icon name="arrowRight" className="size-5" />Đăng nhập</>}
              </button>

              <div className="mt-7 flex items-start gap-3 rounded-xl bg-slate-50 px-4 py-3.5 text-sm text-slate-600 ring-1 ring-slate-200">
                <Icon name="shield" className="mt-0.5 size-5 text-teal-700" />
                <p>Hệ thống quản lý vận chuyển và chuỗi lạnh. Mỗi vai trò chỉ truy cập đúng các chức năng được cấp quyền.</p>
              </div>
            </form>
          </div>
        </main>
      </div>
    </div>
  );
}
