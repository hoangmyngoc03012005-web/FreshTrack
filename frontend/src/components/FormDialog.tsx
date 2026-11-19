import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { ApiError } from "../lib/api";

export type Field = { name: string; label: string; hint?: string; disabled?: boolean; decimal?: boolean };
type Values = Record<string, string>;

type Props = {
  title: string;
  fields: Field[];
  initial: Values;
  validate: (values: Values) => string | null;
  save: (values: Values) => Promise<string>;
  onClose: () => void;
  onSaved: (message: string) => void;
};

const INPUT =
  "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm outline-none focus:border-teal-600 focus:ring-2 focus:ring-teal-600/25 disabled:bg-slate-100 disabled:text-slate-500";

export default function FormDialog({ title, fields, initial, validate, save, onClose, onSaved }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [values, setValues] = useState<Values>(initial);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);

  const mutation = useMutation({
    mutationFn: () => save(values),
    onSuccess: onSaved,
    onError: (e) => setError(e instanceof ApiError ? e.message : "Đã xảy ra lỗi. Vui lòng thử lại."),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    const problem = validate(values);
    setError(problem);
    if (!problem) mutation.mutate();
  }

  return (
    <dialog ref={dialogRef} onClose={onClose} aria-labelledby="form-dialog-title" className="m-auto w-[calc(100%-2rem)] max-w-md rounded-xl bg-white p-0 shadow-xl">
      <form onSubmit={submit} noValidate className="space-y-4 p-6">
        <h2 id="form-dialog-title" className="text-lg font-semibold text-slate-900">{title}</h2>
        {fields.map((field) => (
          <div key={field.name}>
            <label htmlFor={`fd-${field.name}`} className="mb-1 block text-sm font-medium text-slate-700">{field.label}</label>
            <input
              id={`fd-${field.name}`}
              className={INPUT}
              value={values[field.name] ?? ""}
              disabled={field.disabled}
              inputMode={field.decimal ? "decimal" : undefined}
              autoComplete="off"
              onChange={(e) => setValues((current) => ({ ...current, [field.name]: e.target.value }))}
            />
            {field.hint && <p className="mt-1 text-xs text-slate-500">{field.hint}</p>}
          </div>
        ))}
        {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" onClick={() => dialogRef.current?.close()} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100">
            Hủy
          </button>
          <button type="submit" disabled={mutation.isPending} className="rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60">
            {mutation.isPending ? "Đang lưu..." : "Lưu"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
