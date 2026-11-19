import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { api, ApiError } from "../lib/api";
import type { User } from "../lib/types";

type Props = {
  user: User | null;
  roles: string[];
  onClose: () => void;
  onSaved: (message: string) => void;
};

const INPUT =
  "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus:border-teal-600 focus:ring-2 focus:ring-teal-600/25 disabled:bg-slate-100 disabled:text-slate-500";
const LABEL = "mb-1 block text-sm font-medium text-slate-700";

function validate(username: string, displayName: string, password: string, isEdit: boolean): string | null {
  if (!isEdit && !/^[a-zA-Z0-9_.-]{3,50}$/.test(username)) {
    return "Tên đăng nhập gồm 3–50 ký tự: chữ không dấu, số, dấu chấm, gạch ngang hoặc gạch dưới.";
  }
  if (!displayName.trim()) return "Vui lòng nhập tên hiển thị.";
  if ((!isEdit || password) && password.length < 8) return "Mật khẩu phải có ít nhất 8 ký tự.";
  return null;
}

export default function UserDialog({ user, roles, onClose, onSaved }: Props) {
  const isEdit = user !== null;
  const dialogRef = useRef<HTMLDialogElement>(null);
  const queryClient = useQueryClient();
  const [username, setUsername] = useState(user?.username ?? "");
  const [displayName, setDisplayName] = useState(user?.display_name ?? "");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState(user?.role ?? roles[0] ?? "");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);

  const save = useMutation({
    mutationFn: () =>
      isEdit
        ? api<User>(`/users/${user.user_id}`, "PATCH", {
            display_name: displayName.trim(),
            role,
            ...(password ? { password } : {}),
          })
        : api<User>("/users", "POST", { username, display_name: displayName.trim(), password, role }),
    onSuccess: async (saved) => {
      await queryClient.invalidateQueries({ queryKey: ["users"] });
      await queryClient.invalidateQueries({ queryKey: ["session"] });
      onSaved(isEdit ? `Đã cập nhật tài khoản ${saved.username}.` : `Đã tạo tài khoản ${saved.username}.`);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Đã xảy ra lỗi. Vui lòng thử lại."),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    const problem = validate(username, displayName, password, isEdit);
    setError(problem);
    if (!problem) save.mutate();
  }

  return (
    <dialog
      ref={dialogRef}
      onClose={onClose}
      aria-labelledby="user-dialog-title"
      className="m-auto w-[calc(100%-2rem)] max-w-md rounded-xl bg-white p-0 shadow-xl"
    >
      <form onSubmit={submit} noValidate className="space-y-4 p-6">
        <h2 id="user-dialog-title" className="text-lg font-semibold text-slate-900">
          {isEdit ? "Sửa tài khoản" : "Thêm tài khoản"}
        </h2>

        <div>
          <label htmlFor="f-username" className={LABEL}>Tên đăng nhập</label>
          <input id="f-username" className={INPUT} value={username} disabled={isEdit} autoComplete="off" onChange={(e) => setUsername(e.target.value)} />
        </div>
        <div>
          <label htmlFor="f-display" className={LABEL}>Tên hiển thị</label>
          <input id="f-display" className={INPUT} value={displayName} autoComplete="off" onChange={(e) => setDisplayName(e.target.value)} />
          <p className="mt-1 text-xs text-slate-500">Chỉ dùng tên giả, không nhập họ tên thật.</p>
        </div>
        <div>
          <label htmlFor="f-role" className={LABEL}>Vai trò</label>
          <select id="f-role" className={INPUT} value={role} onChange={(e) => setRole(e.target.value)}>
            {roles.map((name) => (
              <option key={name} value={name}>{name}</option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="f-password" className={LABEL}>{isEdit ? "Mật khẩu mới" : "Mật khẩu"}</label>
          <input id="f-password" type="password" className={INPUT} value={password} autoComplete="new-password" onChange={(e) => setPassword(e.target.value)} />
          {isEdit && <p className="mt-1 text-xs text-slate-500">Để trống nếu không đổi mật khẩu.</p>}
        </div>

        {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}

        <div className="flex justify-end gap-2 pt-2">
          <button type="button" onClick={() => dialogRef.current?.close()} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100">
            Hủy
          </button>
          <button type="submit" disabled={save.isPending} className="rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60">
            {save.isPending ? "Đang lưu..." : "Lưu"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
