# Phiếu UAT – TC41 và TC42 (NFR05)

Phiếu dành cho nhóm 38 tổ chức kiểm thử chấp nhận với **ít nhất 3 người thử thật**. Phiếu để trống; **chỉ ghi kết quả thật** của người tham gia. Không điền thay, không giả lập người thử.

| Mã | Mục tiêu | Tiêu chí đạt (Backlog tr.20, BRD Bảng 16) |
|---|---|---|
| TC41 | Nhận biết xe và mức cảnh báo | Trạng thái phân biệt bằng **cả màu và nhãn chữ**; người thử xác định đúng xe và mức cảnh báo trong **≤ 10 giây** |
| TC42 | Tỷ lệ hoàn thành tác vụ | **≥ 90%** tác vụ chính hoàn thành mà **không cần hỏi thêm** |

> **Bốn trạng thái:** NFR05 nêu bốn trạng thái Normal/Warning/Critical/**No Data**. FR12 đã hoàn thành (Bước 11.2) nên trạng thái **○ No Data** hiển thị trên Dashboard. TC41 kiểm đủ bốn trạng thái: lượt L1–L4 cho Normal/Warning/Critical, lượt L5 cho No Data (mục 1, bước 7–8).
>
> *Cập nhật ngày 18/11/2026 (Bước 12.6): bỏ giới hạn "No Data chưa hiển thị", thêm chuẩn bị và lượt L5. TC42 không đổi.*

## 1. Chuẩn bị (người điều phối buổi UAT)

1. Chạy chế độ demo theo [KICH-BAN-DEMO.md](KICH-BAN-DEMO.md) Bước 0.
2. Bảo đảm hôm nay có chuyến đã chốt (thường 3 xe; ví dụ dưới đây dùng XE01, XE02, XE04, hãy thay bằng đúng các xe có chuyến hôm nay).
3. Tạo tình huống bằng bộ mô phỏng, ví dụ: `.\scripts\demo-simulator.ps1 --interval 5 --vehicles XE01,XE02,XE04 --profile XE02=warming --profile XE04=critical`.
4. Chờ đến khi Dashboard có ít nhất một xe Warning và một xe Critical.
5. Đăng nhập sẵn tài khoản phù hợp với vai trò người thử: `quanly01`, `giamsat01` hoặc `dieuphoi01`.
6. Chuẩn bị đồng hồ bấm giờ. Không hướng dẫn người thử ngoài câu đọc nhiệm vụ.
7. **Sau lượt L1–L4**, tạo trạng thái No Data cho một xe: dừng bộ mô phỏng (Ctrl+C) rồi chạy lại **không có xe đó**, ví dụ bỏ XE01: `.\scripts\demo-simulator.ps1 --interval 5 --vehicles XE02,XE04 --profile XE02=warming --profile XE04=critical`.
8. Chờ đến khi Dashboard hiện XE01 ở **○ No Data**: không nhận được bản ghi hợp lệ từ 3 phút trở lên (BRULE06); hệ thống kiểm tra mỗi 15 giây. Chỉ xe đã có bản ghi trong chuyến hôm nay mới chuyển No Data. Sau đó đọc lượt L5.

## 2. Thông tin người thử

Dùng mã người thử (NT1, NT2, …), **không ghi họ tên thật** (NFR04).

| Mã | Vai trò đóng | Đã từng dùng FreshTrack? | Ngày giờ thử | Người điều phối |
|---|---|---|---|---|
| NT1 | | ☐ Có ☐ Chưa | | |
| NT2 | | ☐ Có ☐ Chưa | | |
| NT3 | | ☐ Có ☐ Chưa | | |
| NT… | | ☐ Có ☐ Chưa | | |

## 3. TC41 – Nhận biết xe và mức cảnh báo

**Cách làm:** mở trang **Tổng quan vận chuyển**. Đọc câu hỏi, bấm giờ khi đọc xong, dừng khi người thử trả lời. Ghi câu trả lời và thời gian (giây).

| Lượt | Câu hỏi đọc cho người thử | Đáp án đúng (người điều phối điền trước) |
|---|---|---|
| L1 | "Xe nào đang ở mức nghiêm trọng nhất?" | |
| L2 | "Xe … đang ở trạng thái nhiệt độ nào?" | |
| L3 | "Có cảnh báo Critical nào chưa được xác nhận không? Của xe nào?" | |
| L4 | "Xe nào đang bình thường?" | |
| L5 | (sau bước chuẩn bị 7–8) "Xe nào đang không có dữ liệu nhiệt độ?" | |

| Người thử | L1: trả lời / giây | L2: trả lời / giây | L3: trả lời / giây | L4: trả lời / giây | L5: trả lời / giây | Số lượt đúng trong ≤ 10 giây |
|---|---|---|---|---|---|---|
| NT1 | / | / | / | / | / | /5 |
| NT2 | / | / | / | / | / | /5 |
| NT3 | / | / | / | / | / | /5 |

Kiểm tra trực quan (người điều phối đánh dấu):
- ☐ Normal, Warning, Critical, No Data đều có **nhãn chữ** kèm biểu tượng (●, ▲, ■, ○), không chỉ dựa vào màu.
- ☐ Mức cảnh báo (Warning/Critical) và trạng thái xử lý (Mới/Đã xác nhận/Đã xử lý) được phân biệt rõ.

**Kết luận TC41:** ☐ Đạt ☐ Không đạt. Tỷ lệ lượt đúng trong ≤ 10 giây: ……/…… (……%).
Ghi chú: ………………………………………………

## 4. TC42 – Tỷ lệ hoàn thành tác vụ chính

**Cách làm:** đọc từng tác vụ. Người thử tự làm; nếu người thử hỏi hoặc cần gợi ý thì ghi "Không" ở cột hoàn thành độc lập.

| # | Tác vụ chính | Vai trò gợi ý |
|---|---|---|
| T1 | Đăng nhập và mở trang Tổng quan vận chuyển | Quản lý vận hành |
| T2 | Chọn xe đang có cảnh báo trên bản đồ và đọc nhiệt độ hiện tại của chuyến | Quản lý vận hành |
| T3 | Đổi sang một ca khác rồi quay lại ca hôm nay | Quản lý vận hành |
| T4 | Tìm danh sách cảnh báo Critical quá hạn xác nhận | Quản lý vận hành |
| T5 | Xác nhận một cảnh báo đang ở trạng thái Mới | Giám sát chuỗi lạnh |
| T6 | Ghi kết quả xử lý và đóng một cảnh báo Critical | Giám sát chuỗi lạnh |
| T7 | Xem biểu đồ nhiệt độ của một chuyến trên trang Giám sát nhiệt độ | Giám sát chuỗi lạnh |
| T8 | Xem các tuyến của phương án tối ưu và tải của từng xe | Điều phối viên |

| Người thử | T1 | T2 | T3 | T4 | T5 | T6 | T7 | T8 | Hoàn thành độc lập |
|---|---|---|---|---|---|---|---|---|---|
| NT1 | | | | | | | | | /8 |
| NT2 | | | | | | | | | /8 |
| NT3 | | | | | | | | | /8 |

Ghi "C" (hoàn thành độc lập), "H" (hoàn thành nhưng phải hỏi) hoặc "K" (không hoàn thành).

**Tỷ lệ** = tổng số ô "C" / tổng số tác vụ đã giao = ……/…… = ……%.
**Kết luận TC42:** ☐ Đạt (≥ 90%) ☐ Không đạt.

## 5. Nhận xét của người thử

| Người thử | Điều dễ dùng | Điều khó hiểu hoặc cần sửa |
|---|---|---|
| NT1 | | |
| NT2 | | |
| NT3 | | |

## 6. Xác nhận

| Vai trò | Họ tên hoặc mã | Chữ ký | Ngày |
|---|---|---|---|
| Người điều phối UAT | | | |
| Đại diện nhóm 38 | | | |
