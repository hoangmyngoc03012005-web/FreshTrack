import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { api, ApiError } from "../../lib/api";
import type { Alert } from "../../lib/types";

const INPUT =
  "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus:border-teal-600 focus:ring-2 focus:ring-teal-600/25";

/** FR13 "Ghi kết quả xử lý": the action is always required; Critical also needs handling notes (BRULE08). */
export default function ResolveDialog({ alert, onClose, onDone }: { alert: Alert; onClose: () => void; onDone: () => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [action, setAction] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const critical = alert.level === "Critical";

  useEffect(() => {
    const dialog = dialogRef.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);

  const mutation = useMutation({
    mutationFn: () => api<Alert>(`/alerts/${alert.alert_code}/resolve`, "POST", { action_taken: action, handling_note: note || null }),
    onSuccess: () => { onDone(); dialogRef.current?.close(); },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Đã xảy ra lỗi. Vui lòng thử lại."),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    const problem = !action.trim()
      ? "Cần nhập hành động xử lý."
      : critical && !note.trim() ? "Cảnh báo Critical chỉ được đóng khi đã ghi nội dung xử lý (BRULE08)." : null;
    setError(problem);
    if (!problem) mutation.mutate();
  }

  return (
    <dialog ref={dialogRef} onClose={onClose} aria-labelledby="resolve-title" className="m-auto w-[calc(100%-2rem)] max-w-lg rounded-xl bg-white p-0 shadow-xl">
      <form onSubmit={submit} noValidate className="space-y-4 p-6">
        <div>
          <h2 id="resolve-title" className="text-lg font-semibold text-slate-900">Ghi kết quả xử lý {alert.alert_code}</h2>
          <p className="mt-1 text-sm text-slate-500">
            {alert.vehicle_code} · {alert.trip_code} · mức {alert.level}. Lưu xong, cảnh báo chuyển sang “Đã xử lý”.
          </p>
          {alert.trip_current_status && alert.trip_current_status !== "Normal" && (
            <p className="mt-2 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
              Lưu ý: nhiệt độ của chuyến hiện vẫn ở mức {alert.trip_current_status}.
            </p>
          )}
        </div>
        <div>
          <label htmlFor="resolve-action" className="mb-1 block text-sm font-medium text-slate-700">Hành động xử lý (bắt buộc)</label>
          <textarea id="resolve-action" rows={2} maxLength={2000} className={INPUT} value={action} onChange={(e) => setAction(e.target.value)} />
        </div>
        <div>
          <label htmlFor="resolve-note" className="mb-1 block text-sm font-medium text-slate-700">
            Nội dung xử lý {critical ? "(bắt buộc với Critical)" : "(không bắt buộc với Warning)"}
          </label>
          <textarea id="resolve-note" rows={3} maxLength={4000} className={INPUT} value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
        {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" onClick={() => dialogRef.current?.close()} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100">
            Hủy
          </button>
          <button type="submit" disabled={mutation.isPending} className="rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60">
            {mutation.isPending ? "Đang lưu..." : "Lưu và đóng cảnh báo"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
