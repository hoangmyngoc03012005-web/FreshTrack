import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import RoleBadge from "../components/RoleBadge";
import UserDialog from "../components/UserDialog";
import { api } from "../lib/api";
import type { User } from "../lib/types";

type DialogState = { open: false } | { open: true; user: User | null };

export default function UsersPage() {
  const users = useQuery({ queryKey: ["users"], queryFn: () => api<User[]>("/users") });
  const roles = useQuery({ queryKey: ["roles"], queryFn: () => api<string[]>("/users/roles") });
  const [dialog, setDialog] = useState<DialogState>({ open: false });
  const [notice, setNotice] = useState<string | null>(null);

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Quản lý tài khoản</h1>
          <p className="mt-1 text-sm text-slate-500">Cấp tài khoản và gán đúng một vai trò cho mỗi người dùng.</p>
        </div>
        <button
          type="button"
          disabled={!roles.data}
          onClick={() => { setNotice(null); setDialog({ open: true, user: null }); }}
          className="rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-teal-800 disabled:opacity-60"
        >
          Thêm tài khoản
        </button>
      </div>

      {notice && <p role="status" className="rounded-lg bg-emerald-50 px-4 py-3 text-sm font-medium text-emerald-800">{notice}</p>}

      <section className="overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-slate-200">
        {users.isPending && <p className="p-6 text-sm text-slate-500">Đang tải danh sách tài khoản...</p>}
        {users.isError && <p role="alert" className="p-6 text-sm text-red-800">{users.error.message}</p>}
        {users.data && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th scope="col" className="px-6 py-3 font-semibold">Mã</th>
                  <th scope="col" className="px-6 py-3 font-semibold">Tên đăng nhập</th>
                  <th scope="col" className="px-6 py-3 font-semibold">Tên hiển thị</th>
                  <th scope="col" className="px-6 py-3 font-semibold">Vai trò</th>
                  <th scope="col" className="px-6 py-3"><span className="sr-only">Thao tác</span></th>
                </tr>
              </thead>
              <tbody>
                {users.data.map((user) => (
                  <tr key={user.user_id} className="border-t border-slate-200">
                    <td className="px-6 py-3 font-medium text-slate-900">{user.user_id}</td>
                    <td className="px-6 py-3 text-slate-700">{user.username}</td>
                    <td className="px-6 py-3 text-slate-700">{user.display_name}</td>
                    <td className="px-6 py-3"><RoleBadge role={user.role} /></td>
                    <td className="px-6 py-3 text-right">
                      <button
                        type="button"
                        disabled={!roles.data}
                        aria-label={`Sửa tài khoản ${user.username}`}
                        onClick={() => { setNotice(null); setDialog({ open: true, user }); }}
                        className="rounded-lg px-3 py-1.5 text-sm font-medium text-teal-700 transition-colors hover:bg-teal-50 disabled:opacity-60"
                      >
                        Sửa
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {dialog.open && roles.data && (
        <UserDialog
          user={dialog.user}
          roles={roles.data}
          onClose={() => setDialog({ open: false })}
          onSaved={(message) => { setNotice(message); setDialog({ open: false }); }}
        />
      )}
    </div>
  );
}
