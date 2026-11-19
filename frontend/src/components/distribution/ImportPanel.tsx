import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { apiUpload, ApiError } from "../../lib/api";
import type { ImportResult } from "../../lib/types";
import Icon from "../Icon";

export type ImportOption = { kind: string; label: string; columns: string; example: string };

export const IMPORT_OPTIONS: Record<string, ImportOption> = {
  "kho-cua-hang": {
    kind: "kho-cua-hang",
    label: "Kho và cửa hàng",
    columns: "loai, ma, vi_do, kinh_do",
    example: "kho,KHO01,10.0210,105.7480 hoặc cua_hang,CH01,10.0452,105.7768",
  },
  xe: { kind: "xe", label: "Phương tiện", columns: "ma_xe, tai_trong_kg", example: "XE01,1000" },
  "nhu-cau": { kind: "nhu-cau", label: "Nhu cầu cửa hàng", columns: "ma_cua_hang, nhu_cau_kg", example: "CH01,120" },
};

export default function ImportPanel({ kinds, onImported }: { kinds: string[]; onImported: () => void }) {
  const [kind, setKind] = useState(kinds[0]);
  const [file, setFile] = useState<File | null>(null);
  const [inputKey, setInputKey] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const upload = useMutation({
    mutationFn: () => apiUpload<ImportResult>(`/distribution/import/${kind}`, file as File),
    onSuccess: () => {
      onImported();
      setFile(null);
      setInputKey((key) => key + 1);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Đã xảy ra lỗi. Vui lòng thử lại."),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!file) {
      setError("Vui lòng chọn file CSV.");
      return;
    }
    setError(null);
    upload.reset();
    upload.mutate();
  }

  const option = IMPORT_OPTIONS[kind];
  const result = upload.data;

  return (
    <div className="space-y-6">
      <form onSubmit={submit} className="space-y-5 rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
        <fieldset>
          <legend className="mb-2 text-sm font-medium text-slate-700">Loại dữ liệu</legend>
          <div className="flex flex-wrap gap-2">
            {kinds.map((value) => (
              <label key={value} className={`cursor-pointer rounded-lg border px-4 py-2 text-sm font-medium ${kind === value ? "border-teal-600 bg-teal-50 text-teal-800" : "border-slate-300 text-slate-700 hover:bg-slate-50"}`}>
                <input type="radio" name="kind" value={value} checked={kind === value} onChange={() => { setKind(value); upload.reset(); setError(null); }} className="sr-only" />
                {IMPORT_OPTIONS[value].label}
              </label>
            ))}
          </div>
        </fieldset>

        <div className="rounded-lg bg-slate-50 p-4 text-sm text-slate-600">
          <p><span className="font-medium text-slate-800">Cột bắt buộc:</span> <code>{option.columns}</code></p>
          <p className="mt-1"><span className="font-medium text-slate-800">Ví dụ dòng dữ liệu:</span> <code>{option.example}</code></p>
          <p className="mt-1">File CSV mã hóa UTF-8. Bản ghi đã có mã trùng sẽ được cập nhật. File mẫu nằm trong thư mục <code>database/du_lieu_mau</code>.</p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-100 focus-within:ring-2 focus-within:ring-teal-600/25">
            <Icon name="upload" className="size-4" />
            Chọn file CSV
            <input key={inputKey} type="file" accept=".csv,text/csv" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setError(null); }} className="sr-only" />
          </label>
          <span className="min-w-0 truncate text-sm text-slate-600">{file ? file.name : "Chưa chọn file"}</span>
          <button type="submit" disabled={upload.isPending} className="rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60">
            {upload.isPending ? "Đang nạp..." : "Nạp dữ liệu"}
          </button>
        </div>
        {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
      </form>

      {result && (
        <section className="overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-slate-200" aria-live="polite">
          <div className="flex flex-wrap gap-3 px-5 pb-3 pt-4">
            <span className="rounded-full bg-emerald-100 px-3 py-1 text-sm font-semibold text-emerald-800">Đã lưu {result.saved} bản ghi</span>
            <span className={`rounded-full px-3 py-1 text-sm font-semibold ${result.rejected.length ? "bg-red-100 text-red-800" : "bg-slate-100 text-slate-700"}`}>
              Từ chối {result.rejected.length} bản ghi
            </span>
          </div>
          {result.rejected.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-y border-slate-200 bg-slate-50 text-xs uppercase tracking-wide text-slate-600">
                  <tr>
                    <th scope="col" className="px-5 py-3 font-semibold">Dòng</th>
                    <th scope="col" className="px-5 py-3 font-semibold">Lý do</th>
                    <th scope="col" className="px-5 py-3 font-semibold">Chi tiết</th>
                  </tr>
                </thead>
                <tbody>
                  {result.rejected.map((row) => (
                    <tr key={row.line} className="border-t border-slate-200 hover:bg-slate-50/70">
                      <td className="px-5 py-2.5 font-medium text-slate-900">{row.line}</td>
                      <td className="px-5 py-2.5"><span className="rounded-full bg-red-50 px-2.5 py-1 text-xs font-semibold text-red-800">{row.reason}</span></td>
                      <td className="px-5 py-2.5 text-slate-700">{row.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
