# Kịch bản demo FreshTrack (MVP)

Tài liệu dành cho nhóm 38 khi trình diễn FreshTrack trước giảng viên. Toàn bộ demo chạy trên **CSDL demo riêng**, để dữ liệu mô phỏng (Warning/Critical) không ghi vào CSDL thật `database\freshtrack.db`.

Thời lượng dự kiến: 35–45 phút. Ba bước có thời gian chờ thật: Warning kéo dài 15 phút để lên Critical (BRULE05), Critical quá 10 phút để báo quá hạn (BRULE08), và từ 3 phút không nhận dữ liệu để chuyển No Data (BRULE06). Bước 0 hướng dẫn cách khởi động sớm để không phải chờ khi trình diễn.

*Cập nhật ngày 18/11/2026 (Bước 12.6): bổ sung FR04 (Bước 3), FR17 (Bước 5, 7), FR12 (Bước 9b) và FR14 (Bước 9c).*

## Bước 0 – Chuẩn bị (trước giờ demo khoảng 20 phút)

**Điều kiện:** máy đã cài đặt FreshTrack (Bước 0–10), và có trình duyệt Edge hoặc Chrome.

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 0.1 | `.\scripts\stop-dev.ps1 -Only backend` | Backend đang chạy với CSDL thật được dừng (nếu có) |
| 0.2 | `.\scripts\start-dev.ps1 -Demo -ResetDemo` | Dòng `CSDL DEMO đang dùng: ...\FreshTrack\demo\freshtrack-demo.db` và địa chỉ `https://localhost:5173` |
| 0.3 | `.\scripts\status-dev.ps1` | Backend và Frontend ở chế độ HTTPS; dòng `CSDL đang dùng: DEMO ...` |
| 0.4 | Mở `https://localhost:5173` | Trang đăng nhập. Nếu trình duyệt cảnh báo chứng chỉ, xem [HUONG-DAN-HTTPS.md](HUONG-DAN-HTTPS.md) mục 4.1 |
| 0.5 | Kiểm tra chuyến của **ngày demo** (xem Bước 5) | Có chuyến đã chốt cho hôm nay; nếu chưa có, làm Bước 5 trước khi chạy bộ mô phỏng |
| 0.6 | (Tùy chọn) Chạy sớm kịch bản Warning kéo dài: `.\scripts\demo-simulator.ps1 --interval 60 --vehicles XE02 --profile XE02=warming` trong một cửa sổ PowerShell riêng | XE02 lên Warning sau vài phút, và lên Critical sau 15 phút Warning liên tục |

> Bộ mô phỏng chỉ nhận dữ liệu cho xe **có chuyến đã chốt trong ngày hiện tại** (theo giờ Việt Nam). Bản sao CSDL lấy chuyến từ CSDL thật; nếu demo vào ngày chưa có chuyến, bản ghi sẽ bị loại với lý do "Xe không có chuyến trong ca".
>
> Khi backend demo khởi động lần đầu sau khi cập nhật mã nguồn, các bảng và cột mới (FR12, FR17) được tự động thêm vào **CSDL demo**; CSDL thật không bị thay đổi.

## Bước 1 – Đăng nhập theo vai trò (US16, FR18)

**Điều kiện:** đã xong Bước 0. Mật khẩu chung `FreshTrack@2026`.

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 1.1 | Mở `https://localhost:5173/du-lieu-phan-phoi` khi chưa đăng nhập | Bị chuyển về trang đăng nhập |
| 1.2 | Đăng nhập `quantri01` | Chỉ thấy Trang chủ, Dữ liệu phân phối, Quản lý tài khoản |
| 1.3 | Đăng nhập `taixe01` | Có menu **Chuyến của tôi**; không thấy menu Dashboard, Chuyến giao hàng, Giám sát nhiệt độ hay Cảnh báo |
| 1.4 | Trang chủ của mỗi vai trò | Bảng "Quyền theo vai trò" khớp BRD Bảng 18 |

## Bước 2 – Xem dữ liệu phân phối (US01, FR01)

**Điều kiện:** đăng nhập `dieuphoi01`.

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 2.1 | Mở **Dữ liệu phân phối** | Kho KHO01, 18 cửa hàng CH01–CH18, 4 xe XE01–XE04, mỗi xe 1.000 kg |
| 2.2 | Xem tổng nhu cầu | 2.850 kg (nhỏ hơn tổng tải 4.000 kg) |

## Bước 3 – Tối ưu và điều chỉnh tuyến (US02/US03/US04, FR02–FR04)

**Điều kiện:** `dieuphoi01`. Việc điều chỉnh (3.3–3.7) chỉ làm được trên phương án **chưa chốt**, nên phải làm trước Bước 5.

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 3.1 | Mở **Lập tuyến**, bấm **Tối ưu tuyến** | Phương án mới trong ≤ 30 giây (NFR01); bản đồ OpenStreetMap hiện các tuyến từ kho |
| 3.2 | Xem từng tuyến | Thứ tự điểm giao, tải, quãng đường, thời gian; không tuyến nào vượt 1.000 kg. Dòng trạng thái ghi "phiên bản hiệu lực Đề xuất gốc" |
| 3.3 | Bấm **Điều chỉnh tuyến**; dùng nút ↑/↓ để đổi thứ tự một cửa hàng, rồi bấm **Xem trước** | Hệ thống tính lại tải, quãng đường, thời gian của từng xe; nút **Lưu bản điều chỉnh** được bật |
| 3.4 | Dùng ô chọn xe để chuyển nhiều cửa hàng sang một xe cho đến khi vượt 1.000 kg, rồi **Xem trước** | Cảnh báo "Xe … vượt tải"; nút Lưu bị khóa (FR04, BRULE01) |
| 3.5 | Bấm **Bỏ thay đổi chưa lưu**, làm một thay đổi hợp lệ (ví dụ chuyển một cửa hàng sang xe đang không dùng), **Xem trước**, **Lưu bản điều chỉnh**, xác nhận | Thông báo đã lưu; phiên bản hiệu lực là "Đã điều chỉnh"; mã tuyến mới dạng `PA….-DC01` |
| 3.6 | Xem khung **Phiên bản tuyến** | Bản Đề xuất gốc và bản Đã điều chỉnh đặt cạnh nhau theo từng xe; bản gốc không đổi (TC10) |
| 3.7 | (Tùy chọn) Đăng nhập `quanly01` mở **Lập tuyến** | Xem được hai phiên bản, không có nút Điều chỉnh tuyến |

## Bước 4 – So sánh phương án (US06/US07, FR06/FR07)

**Điều kiện:** `dieuphoi01` (hoặc `quanly01` để xem).

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 4.1 | Mở **Đánh giá hiệu quả**, chạy so sánh | Baseline (quy tắc BRULE03) và CVRP hiển thị cạnh nhau |
| 4.2 | Đọc KPI | % giảm tổng quãng đường và % giảm thời gian tuyến dài nhất, so với mục tiêu ≥ 10% và ≥ 15% (BRULE04). Đây là **số liệu thật**, không chỉnh để đạt mục tiêu. KPI luôn tính trên bản **Đề xuất gốc**, kể cả khi đã điều chỉnh ở Bước 3 |
| 4.3 | Xuất CSV | Tải được bảng so sánh |

## Bước 5 – Chốt tuyến và tạo chuyến (US05, FR05)

**Điều kiện:** `dieuphoi01`. Nếu hôm nay đã có chuyến, chỉ cần mở **Chuyến giao hàng** để xem; mỗi xe tối đa 1 chuyến mỗi ca.

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 5.1 | **Lập tuyến**, chọn phương án, **Chốt** cho ngày hôm nay | Mỗi tuyến của **phiên bản hiệu lực** (bản đã điều chỉnh nếu có) có một mã chuyến `CX<ngày>-XE..`; khung Điều chỉnh tuyến báo phương án đã chốt, không thể điều chỉnh |
| 5.2 | Mở **Chuyến giao hàng** | Các chuyến hôm nay ở trạng thái "Đã chốt" |
| 5.3 | Thử chốt lại cùng ngày cho cùng xe | Bị chặn (mỗi xe một chuyến mỗi ca) |
| 5.4 | Trong **Chuyến giao hàng**, ở thẻ chuyến của xe sẽ chạy kịch bản Critical (Bước 6, ví dụ XE04): chọn "Tài xế Demo" ở **Giao cho tài xế**, bấm **Giao chuyến** (US15, FR17) | Thẻ chuyến hiện "Tài xế: Tài xế Demo"; không còn ô giao lại (mỗi chuyến giao một lần, đổi tài xế chưa được đặc tả) |
| 5.5 | Đăng nhập `taixe01`, mở **Chuyến của tôi** | Chỉ thấy chuyến được giao, có thứ tự điểm giao và thời gian dự kiến (TC28); mục thông báo "Chưa có thông báo" |

## Bước 6 – Giám sát nhiệt độ (US08/US09, FR09/FR10)

**Điều kiện:** có chuyến hôm nay; đăng nhập `giamsat01`. Mở một cửa sổ PowerShell mới cho bộ mô phỏng.

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 6.1 | `.\scripts\demo-simulator.ps1 --interval 5 --vehicles XE01,XE04 --profile XE04=critical` | Dòng `Backend đang dùng CSDL demo: ...`; mỗi 5 giây in "đã gửi" cho từng xe |
| 6.2 | Mở **Giám sát nhiệt độ** | Biểu đồ và lịch sử bản ghi cập nhật mỗi 5 giây; XE01 ở **● Normal** |
| 6.3 | Quan sát XE04 | Khoảng 15 giây sau thành **▲ Warning** (trên 5 °C); khoảng 45 giây sau thành **■ Critical** (trên 8 °C). Nhãn có cả màu và chữ |

> Nếu chạy `demo-simulator.ps1` khi backend đang dùng CSDL thật, script **từ chối chạy**. Đây là cơ chế bảo vệ.

## Bước 7 – Phát sinh Warning/Critical (US10, FR11)

**Điều kiện:** đang chạy bộ mô phỏng ở Bước 6.

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 7.1 | Mở **Cảnh báo nhiệt độ** | XE04 có cảnh báo Warning, sau đó thêm Critical được gộp chung một "đợt bất thường" (Warning → Critical), dòng "Nâng mức từ CB…" |
| 7.2 | Để XE04 tiếp tục Critical | Không sinh thêm cảnh báo trùng (trạng thái không đổi) |
| 7.3 | (Nếu đã làm 0.6) Xem XE02 | Warning, rồi Critical sau 15 phút Warning liên tục |
| 7.4 | Đăng nhập `taixe01`, mở **Chuyến của tôi** (xe của chuyến đã giao ở 5.4 đang Critical) | Có thông báo cảnh báo **Critical** của chuyến, kèm nút **Đã nhận thông báo**; không có thông báo Warning (BRULE08, FR17) |
| 7.5 | Bấm **Đã nhận thông báo**, rồi đăng nhập `giamsat01` mở **Cảnh báo nhiệt độ** | Tài xế thấy "Đã xác nhận lúc …"; Giám sát thấy dòng "Tài xế đã nhận thông báo: Tài xế Demo"; cảnh báo vẫn ở trạng thái "Mới" cho đến khi Giám sát xác nhận |

## Bước 8 – Xác nhận, xử lý và leo thang cảnh báo (US12, FR13)

**Điều kiện:** có cảnh báo ở Bước 7; đăng nhập `giamsat01`.

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 8.1 | Bấm **Xác nhận** trên cảnh báo Warning | Chuyển sang "Đã xác nhận", có tên người và thời điểm |
| 8.2 | **Ghi kết quả xử lý**, chỉ nhập hành động | Warning đóng được, chuyển sang "Đã xử lý" |
| 8.3 | Xác nhận cảnh báo Critical, ghi kết quả nhưng bỏ trống nội dung | Bị chặn: "Cảnh báo Critical chỉ được đóng khi đã ghi nội dung xử lý (BRULE08)" |
| 8.4 | Nhập nội dung xử lý rồi lưu | Critical chuyển sang "Đã xử lý"; xuất hiện ở tab "Đã xử lý" |
| 8.5 | Để một cảnh báo Critical khác ở "Mới" **hơn 10 phút**, rồi đăng nhập `quanly01` | Trang chủ báo "cảnh báo Critical quá hạn xác nhận"; trang Cảnh báo có mục **Critical quá hạn xác nhận** |

## Bước 9 – Dashboard tổng hợp (US14, FR16)

**Điều kiện:** đăng nhập `quanly01` (hoặc `dieuphoi01`, `giamsat01`).

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 9.1 | Mở **Tổng quan vận chuyển** | Cùng một màn hình có bản đồ tuyến, thẻ nhiệt độ từng xe và danh sách cảnh báo đang mở (TC27) |
| 9.2 | Bấm tuyến XE04 trên bản đồ | Khung "Đang chọn" hiện XE04 kèm mã chuyến; danh sách cảnh báo lọc theo mã chuyến đó |
| 9.3 | Đổi ca bằng bộ chọn ca | Chỉ thấy chuyến của ca đó; cảnh báo của ca khác chỉ được nhắc "thuộc ca khác" |

## Bước 9b – Mất dữ liệu và phục hồi (US11, FR12)

**Điều kiện:** đang chạy bộ mô phỏng; đăng nhập `giamsat01`. Cần khoảng 4–5 phút.

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 9b.1 | Dừng bộ mô phỏng (Ctrl+C), chạy lại **không có một xe**, ví dụ bỏ XE01: `.\scripts\demo-simulator.ps1 --interval 5 --vehicles XE04 --profile XE04=critical` | XE01 ngừng nhận dữ liệu; các xe còn lại vẫn cập nhật |
| 9b.2 | Chờ từ 3 phút trở lên, mở **Giám sát nhiệt độ** và **Tổng quan vận chuyển** | XE01 chuyển **○ No Data** (BRULE06; hệ thống kiểm tra mỗi 15 giây) |
| 9b.3 | Mở **Cảnh báo nhiệt độ** | Có một cảnh báo **Mất kết nối** cho chuyến của XE01, ghi "No Data từ … · bản ghi cuối đo lúc …"; không sinh cảnh báo trùng khi vẫn mất dữ liệu |
| 9b.4 | Dừng rồi chạy lại bộ mô phỏng **có XE01** | XE01 có dữ liệu mới trở lại; trạng thái được tính lại theo nhiệt độ (BRULE05); cảnh báo Mất kết nối ghi "Có dữ liệu mới trở lại lúc …", không tự đóng |

## Bước 9c – Tra cứu lịch sử (US13, FR14)

**Điều kiện:** đăng nhập `giamsat01` (hoặc `quanly01`, `dieuphoi01`).

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 9c.1 | Mở **Tra cứu lịch sử**, lọc theo một xe | Chỉ bản ghi của xe đó, có thể thuộc nhiều chuyến (TC26) |
| 9c.2 | Lọc theo một chuyến và một khoảng thời gian | Chỉ bản ghi của chuyến đó trong khoảng thời gian đã chọn |
| 9c.3 | Mở biểu đồ của chuyến | Biểu đồ khớp bảng bản ghi cùng bộ lọc |
| 9c.4 | Xem phần lịch sử cảnh báo | Có liên kết Warning → Critical, người và thời điểm xác nhận, xử lý |

## Bước 10 – Kết thúc và quay về vận hành bình thường

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 10.1 | Bấm Ctrl+C trong cửa sổ bộ mô phỏng | "Đã dừng mô phỏng…" |
| 10.2 | `.\scripts\stop-dev.ps1 -Only backend` | Backend demo dừng |
| 10.3 | `.\scripts\start-dev.ps1` | `CSDL thật đang dùng: ...\database\freshtrack.db` |
| 10.4 | `.\scripts\status-dev.ps1` | `CSDL đang dùng: thật ...` |

CSDL demo được giữ lại cho lần sau. Lần demo mới nên dùng `-ResetDemo` để bắt đầu từ bản sao sạch của CSDL thật.
