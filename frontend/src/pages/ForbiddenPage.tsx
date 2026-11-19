import { Link } from "react-router-dom";

export default function ForbiddenPage() {
  return (
    <div className="mx-auto mt-16 max-w-md rounded-xl bg-white p-8 text-center shadow-sm ring-1 ring-slate-200">
      <p className="text-sm font-semibold text-red-700">Mã lỗi 403</p>
      <h1 className="mt-2 text-xl font-semibold text-slate-900">Không có quyền truy cập</h1>
      <p className="mt-2 text-sm text-slate-500">Vai trò của bạn không được cấp quyền sử dụng chức năng này.</p>
      <Link to="/" className="mt-6 inline-block rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800">
        Về trang chủ
      </Link>
    </div>
  );
}
