import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import RoleBadge from "../components/RoleBadge";
import UserDialog from "../components/UserDialog";
import { api } from "../lib/api";
import type { User } from "../lib/types";
import Icon, { PageHeading } from "../components/Icon";
import { personName } from "../lib/format";

type DialogState = { open: false } | { open: true; user: User | null };

export default function UsersPage() {
  const users = useQuery({ queryKey: ["users"], queryFn: () => api<User[]>("/users") });
  const roles = useQuery({ queryKey: ["roles"], queryFn: () => api<string[]>("/users/roles") });
  const [dialog, setDialog] = useState<DialogState>({ open: false });
  const [notice, setNotice] = useState<string | null>(null);

  return (
    <div className="mx-auto max-w-360 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <PageHeading icon="users" title={<>Quản lý tài khoản</>}>
          Cấp tài khoản và gán đúng một vai trò cho mỗi người dùng.
        </PageHeading>
        <button
          type="button"
          disabled={!roles.data}
          onClick={() => { setNotice(null); setDialog({ open: true, user: null }); }}
          className="inline-flex items-center gap-2 rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-teal-800 disabled:opacity-60"
        >
          <Icon name="plus" className="size-4" />
          Thêm tài khoản
        </button>
      </div>

      {notice && <p role="status" className="rounded-lg bg-emerald-50 px-4 py-3 text-sm font-medium text-emerald-800">{notice}</p>}

      <section className="overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-slate-200">
        {users.isPending && <p className="p-5 text-sm text-slate-500">Đang tải danh sách tài khoản...</p>}
        {users.isError && <p role="alert" className="p-5 text-sm text-red-800">{users.error.message}</p>}
        {users.data && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-y border-slate-200 bg-slate-50 text-xs uppercase tracking-wide text-slate-600">
                <tr>
                  <th scope="col" className="px-5 py-3 font-semibold">Mã</th>
                  <th scope="col" className="px-5 py-3 font-semibold">Tên đăng nhập</th>
                  <th scope="col" className="px-5 py-3 font-semibold">Tên hiển thị</th>
                  <th scope="col" className="px-5 py-3 font-semibold">Vai trò</th>
                  <th scope="col" className="px-5 py-2.5"><span className="sr-only">Thao tác</span></th>
                </tr>
              </thead>
              <tbody>
                {users.data.map((user) => (
                  <tr key={user.user_id} className="border-t border-slate-200 hover:bg-slate-50/70">
                    <td className="px-5 py-2.5 font-medium text-slate-900">{user.user_id}</td>
                    <td className="px-5 py-2.5 text-slate-700">{user.username}</td>
                    <td className="px-5 py-2.5 text-slate-700">{personName(user.display_name)}</td>
                    <td className="px-5 py-2.5"><RoleBadge role={user.role} /></td>
                    <td className="px-5 py-2.5 text-right">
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
