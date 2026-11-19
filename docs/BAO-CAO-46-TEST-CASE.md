# Báo cáo đối chiếu 46 test case – FreshTrack MVP

Báo cáo dành cho giảng viên và nhóm 38. Danh mục test case lấy từ Product Backlog (tr.17–20); mức ưu tiên lấy từ BRD và RTM.

Kết quả ghi nhận ngày **13/11/2026**, sau khi hoàn tất Bước 10.

**Cập nhật ngày 18/11/2026:** TC26 (FR14) chuyển sang ĐẠT sau khi đối chiếu bằng chứng có sẵn ở Bước 12.6, xem mục 11.3. TC08, TC09, TC10 chuyển sang ĐẠT trên môi trường thử (FR04, Bước 11.4; kiểm thử kỹ thuật, không phải UAT), xem mục 10. TC28 chuyển sang ĐẠT, TC29 đạt một phần (FR17, Bước 11.3), xem mục 9. TC21 và TC22 (FR12 Phase 1, Bước 11.2) chuyển sang ĐẠT, xem mục 6. TC43 và TC44 chuyển sang ĐẠT trên môi trường thử (FR12 Phase 2a), xem mục 7. Demo thực tế FR12 trên broker thật (sau bước 2b) với CSDL demo được ghi ở mục 8; mục này bổ sung bằng chứng, không đổi trạng thái test case nào. Các test case khác giữ nguyên trạng thái ngày 13/11/2026.

Một test case chỉ được xếp "đạt" khi **nội dung kiểm thử khớp mục tiêu của test case** và đã **chạy thực tế** cho kết quả đạt; việc có hàm kiểm thử mang mã TC là chưa đủ.

## 1. Tổng hợp

| Phân loại | Số TC | Mã |
|---|---|---|
| Đã kiểm thử tự động và đạt | **43** | TC01–TC28, TC30–TC40, TC43–TC46 |
| Đạt một phần (phần thông báo điều chỉnh tuyến chưa triển khai) | **1** | TC29 |
| Cần kiểm thử thủ công (UAT, chưa chạy) | **2** | TC41, TC42 |
| Chưa thực hiện | **0** | — |
| Hoãn theo phạm vi Bước 11 (FR mức Should) | **0** | — |
| **Tổng** | **46** | |

Mọi test case của **FR mức Must** và của các **NFR mức Must** (NFR01–NFR04) đều thuộc nhóm "đạt".

## 2. Bằng chứng chung

| Loại kiểm thử | Lệnh hoặc kịch bản | Kết quả |
|---|---|---|
| Kiểm thử backend tự động (pytest) | `.\.venv\Scripts\python.exe -m pytest tests` | **600 passed, 0 failed, 0 skipped** (9 phút 37 giây) |
| Kiểm tra kiểu và build giao diện | `npm run build` (gồm `tsc --noEmit`) | Đạt |
| Kiểm thử trình duyệt Bước 1–9 **qua HTTPS** | Edge chạy ẩn qua DevTools Protocol, xác minh chứng chỉ đầy đủ (CA cục bộ được tin trong Windows), trên CSDL thử riêng | **212/212 kiểm tra đạt**, 0 lỗi console ngoài 401/403/409 dự kiến |
| TC34/TC35 theo đúng quy trình | 10 lần tối ưu qua HTTPS trên bản sao CSDL, cấu hình mặc định | Xem mục TC34 |
| Toàn vẹn CSDL thật | Vân tay từng bảng trước và sau, `PRAGMA integrity_check`, `foreign_key_check` | Không đổi; `ok`; 0 vi phạm |

Môi trường: Windows 11 (10.0.26300), CPU AMD64 Family 23 Model 96, Python 3.13.7, OR-Tools 9.15.6755, Node, Edge.

Kịch bản trình duyệt theo bước, tất cả qua HTTPS:

| Bước | Kịch bản | Kiểm tra đạt |
|---|---|---|
| 1 | Đăng nhập, phân quyền | 18/18 |
| 2 | Dữ liệu phân phối | 27/27 |
| 3 | Tối ưu tuyến | 23/23 |
| 4 | Baseline và KPI | 21/21 |
| 5 | Chốt tuyến, tạo chuyến | 22/22 |
| 6 | Tiếp nhận nhiệt độ | 18/18 |
| 7 | Phân loại | 16/16 |
| 8 | Cảnh báo | 27/27 |
| 9 | Dashboard | 28/28 |
| — | Kiểm tra bảo mật HTTPS: stack thử, và stack thật ở chế độ chỉ đọc | 6/6 + 6/6 |

## 3. Chi tiết từng test case

Ký hiệu: **ĐẠT** đã kiểm thử tự động và đạt; **ĐẠT MỘT PHẦN** phần đã triển khai đạt, phần còn lại chưa triển khai; **TC** cần thủ công; **CHƯA** chưa thực hiện; **HOÃN** để Bước 11.

| TC | Yêu cầu | Trạng thái | Bằng chứng (tên kiểm thử) |
|---|---|---|---|
| TC01 | FR01 nhập dữ liệu hợp lệ | ĐẠT | `test_us01_distribution`: `test_tc01_valid_files_load_and_match_source` và 2 bài khác; trình duyệt Bước 2 |
| TC02 | FR01 loại dòng lỗi, báo số dòng và lý do | ĐẠT | `test_tc02_*` (7 bài); trình duyệt Bước 2 nạp file `nhu_cau_co_loi.csv` |
| TC03 | FR01 sửa dữ liệu | ĐẠT | `test_tc03_*` (7 bài); trình duyệt Bước 2 |
| TC04 | FR02 ràng buộc tải và điểm đầu/cuối | ĐẠT | `test_us02_us03_routing`: `test_tc04_*` (8 bài); trình duyệt Bước 3 |
| TC05 | FR02 dữ liệu vượt khả năng | ĐẠT | `test_tc05_*` (9 bài), gồm cả trường hợp chứng minh không thể xếp |
| TC06 | FR03 hiển thị thứ tự, tải, quãng đường, thời gian | ĐẠT | `test_tc06_each_route_shows_order_load_distance_and_time`; trình duyệt Bước 3 |
| TC07 | FR03 thời gian khớp tính tay | ĐẠT | `test_tc07_time_matches_manual_calculation`, `test_tc07_haversine_matches_known_distance` |
| TC08 | FR04 điều chỉnh tuyến (Should) | ĐẠT (18/11) | `test_us04_adjustment`: `test_tc08_*` (2 bài) cùng các bài Q2, Q5, Q6; E2E14 bước S3, S5–S7. Môi trường thử, xem mục 10 |
| TC09 | FR04 chặn chốt khi vượt tải (Should) | ĐẠT (18/11) | `test_tc09_*` (4 bài) và bài chốt sau điều chỉnh; E2E14 bước S4, S9. Môi trường thử, xem mục 10 |
| TC10 | FR04 đối chiếu hai phiên bản (Should) | ĐẠT (18/11) | `test_tc10_*` (2 bài); E2E14 bước S2, S6, S10. Môi trường thử, xem mục 10 |
| TC11 | FR05 chốt tuyến, tạo mã chuyến | ĐẠT | `test_us05_trips`: `test_tc11_*` (9 bài); trình duyệt Bước 5 |
| TC12 | FR05 không sửa tuyến đã chốt | ĐẠT | `test_tc12_*` (6 bài), gồm cả trigger khóa trong CSDL |
| TC13 | FR06 baseline theo BRULE03, ổn định | ĐẠT | `test_us06_us07_evaluation`: `test_tc13_*` (8 bài); trình duyệt Bước 4 |
| TC14 | FR07 % giảm quãng đường | ĐẠT | `test_tc14_total_distance_reduction_matches_manual` |
| TC15 | FR07 % giảm thời gian tuyến dài nhất | ĐẠT | `test_tc15_longest_route_time_reduction_matches_manual`; trình duyệt Bước 4 |
| TC16 | FR09 tiếp nhận bản ghi hợp lệ | ĐẠT | `test_us08_telemetry`: `test_tc16_*` (6 bài); trình duyệt Bước 6 qua HTTPS |
| TC17 | FR09 loại bản ghi lỗi và ghi log | ĐẠT | `test_tc17_*` (5 bài); trình duyệt Bước 6 (bản ghi lỗi bị 422, có lý do) |
| TC18 | FR10 phân loại mỗi bản ghi | ĐẠT | `test_us09_classification::test_tc18_each_valid_reading_is_classified_and_shown_by_the_api`; trình duyệt Bước 7 |
| TC19 | FR11 tạo cảnh báo Warning/Critical | ĐẠT | `test_us10_alerts`: `test_tc19_*` và các bài liên quan; trình duyệt Bước 8 |
| TC20 | FR11 không tạo khi Normal hoặc trùng | ĐẠT | `test_tc20_*` (10 bài, gồm chuỗi lặp, đến trễ, ghi đồng thời) |
| TC21 | FR12 phát hiện mất dữ liệu (Should) | ĐẠT (18/11) | `test_us11_no_data`: `test_tc21_*` (3 bài: chưa báo ở 2 phút 59 giây, báo đúng 3 phút, mọi màn hình hiện No Data) và các bài chống trùng; trình duyệt E2E12: XE02 chuyển No Data sau 189 giây không nhận dữ liệu. Xem mục 6 |
| TC22 | FR12 khôi phục dữ liệu (Should) | ĐẠT (18/11) | `test_tc22_*` (2 bài), `test_backlog_only_resumes_transport_but_keeps_no_data`; trình duyệt E2E12: dữ liệu gửi bù cũ không làm thoát No Data, bản ghi mới đưa XE02 về Normal. Xem mục 6 |
| TC23 | FR13 vòng đời Mới → Đã xác nhận → Đã xử lý | ĐẠT | `test_us12_alert_handling::test_tc23_full_lifecycle_through_the_api` và 3 bài khác; trình duyệt Bước 8 |
| TC24 | FR13 báo quá hạn Critical > 10 phút | ĐẠT | `test_tc24_escalation_boundary` (mốc 9:59, 10:00, 10:01) và 7 bài khác; trình duyệt Bước 8 |
| TC25 | FR13 chặn đóng Critical thiếu nội dung | ĐẠT | `test_tc25_critical_needs_handling_notes` và chặn ở mức CSDL; trình duyệt Bước 8 |
| TC26 | FR14 tra cứu lịch sử (Should) | ĐẠT (18/11, đối chiếu) | `test_us13_history`: `test_tc26_*` (5 bài) và `test_alert_history_filters_by_vehicle_trip_and_raised_time`; E2E11 28/28 (15/11) trên các ca đã qua. Xem mục 11.3 |
| TC27 | FR16 Dashboard 3 nhóm, chọn xe theo mã chuyến | ĐẠT | `test_us14_dashboard::test_tc27_three_groups_on_one_screen_matched_by_trip_code`; trình duyệt Bước 9 qua HTTPS (chọn tuyến bằng chuột trên bản đồ) |
| TC28 | FR17 tài xế xem tuyến (Should) | ĐẠT (18/11) | `test_us15_driver`: `test_tc28_*`, `test_ac15_3_*`; trình duyệt E2E13: tài xế chỉ thấy chuyến được giao (thứ tự điểm giao, thời gian dự kiến), chuyến khác trả 404. Xem mục 9 |
| TC29 | FR17 thông báo tài xế (Should) | ĐẠT MỘT PHẦN (18/11) | Phần cảnh báo nhiệt độ **Critical** đạt (`test_tc29_*`, E2E13). Phần thông báo **điều chỉnh tuyến** chưa triển khai vì phụ thuộc FR04/FR08. Xem mục 9 |
| TC30 | FR18 chưa đăng nhập bị chặn | ĐẠT | `test_us16_auth::test_tc30_protected_routes_reject_anonymous`; trình duyệt Bước 1 |
| TC31 | FR18 quyền đúng 5 vai trò | ĐẠT | `test_tc31_matrix_matches_document`, `test_tc31_tc32_guard_enforces_every_cell` |
| TC32 | FR18 chặn thao tác ngoài quyền | ĐẠT | `test_tc32_*` (5 bài, gồm token giả); trình duyệt các bước |
| TC33 | FR10 giá trị ranh giới và quy tắc 15 phút | ĐẠT | `test_tc33_*` (8 giá trị ranh giới qua hàm và qua HTTP) |
| TC34 | NFR01 thời gian trung bình ≤ 30 giây (10 lần) | ĐẠT | Chạy đúng quy trình (mục 4); pytest `test_tc34_tc35_*` chỉ kiểm 1 lần nên không dùng làm bằng chứng chính |
| TC35 | NFR01 lần chậm nhất ≤ 30 giây | ĐẠT | Cùng lượt chạy 10 lần ở mục 4: lớn nhất 10,08 giây |
| TC36 | NFR02 cảnh báo hiển thị ≤ 5 phút | ĐẠT | `test_tc36_alert_exists_as_soon_as_the_reading_is_stored`, `test_alert_shows_on_the_dashboard_as_soon_as_it_is_created` (độ trễ dưới 2 phút); giao diện tự làm mới mỗi 5 giây |
| TC37 | NFR03 100% kết nối Dashboard/API dùng HTTPS | ĐẠT | `test_nfr03_https` qua **TLS thật**: 40/40 thao tác API trả lời qua HTTPS, HTTP thường bị từ chối ở mọi endpoint, chứng chỉ CA khác bị từ chối, cookie `Secure`. Proxy Vite xác minh chứng chỉ (máy chủ giả mạo bị chặn với 502). Trình duyệt: mọi trang `secure`, 0 yêu cầu `http://`, 0 nội dung hỗn hợp |
| TC38 | NFR03 MQTT yêu cầu xác thực | ĐẠT | `test_tc38_real_broker_requires_credentials_and_delivers` chạy với broker thật (không bị bỏ qua) |
| TC39 | NFR03 mật khẩu lưu dạng băm | ĐẠT | `test_tc39_passwords_are_stored_as_argon2_hashes`, `test_tc39_created_and_reset_passwords_are_hashed` |
| TC40 | NFR04 không dùng dữ liệu cá nhân thật | ĐẠT | `test_tc40_user_table_has_only_the_five_d8_fields`, `test_tc40_demo_accounts_use_pseudonyms` |
| TC41 | NFR05 nhận biết xe và mức cảnh báo ≤ 10 giây (UAT) | TC | Cần ≥ 3 người thử thật; phiếu: [PHIEU-UAT-TC41-TC42.md](PHIEU-UAT-TC41-TC42.md). Phần "màu kèm nhãn" đã kiểm bằng trình duyệt. Từ FR12 Phase 1, Dashboard có thêm nhãn No Data (kiểm bằng E2E12 ngày 18/11). Phiếu UAT đã được cập nhật ngày 18/11 để kiểm đủ 4 trạng thái; UAT vẫn chưa chạy |
| TC42 | NFR05 ≥ 90% tác vụ tự hoàn thành (UAT) | TC | Cần ≥ 3 người thử thật; cùng phiếu UAT. Chưa chạy |
| TC43 | NFR06 hệ thống hoạt động khi mất dữ liệu nhiệt độ (Should) | ĐẠT (18/11, môi trường thử) | Ngắt luồng dữ liệu theo 3 kịch bản bổ sung K1–K3: tối ưu tuyến trả 201 (3 tuyến, khoảng 10 giây) và Dashboard trả 200 trong cả 3. Xem mục 7 |
| TC44 | NFR06 tiếp nhận lại ≤ 1 chu kỳ sau khi phục hồi (Should) | ĐẠT (18/11, môi trường thử) | Đo 12 pha (K1, K2) trên broker thử: lớn nhất **9,45 giây** (ngưỡng 60 giây). Broker thật được nâng cấp ở bước 2b ngày 18/11 nhưng TC44 chưa đo lại trên broker thật. Xem mục 7, 8 |
| TC45 | NFR07 định dạng dữ liệu chuẩn | ĐẠT | `test_tc45_tc46_one_pipeline_for_every_source` |
| TC46 | NFR07 chỉ thay lớp tiếp nhận | ĐẠT | Cùng kiểm thử trên: MQTT và HTTP dùng chung một luồng `ingest()` |

## 4. TC34/TC35 – 10 lần tối ưu (NFR01)

- **Điều kiện:** backend HTTPS chạy riêng ở cổng 8006 trên bản sao CSDL (mỗi lần tối ưu tạo một phương án mới, nên không chạy trên CSDL thật). Bộ dữ liệu: 1 kho, 18 cửa hàng, 4 xe × 1.000 kg. Giới hạn solver mặc định 10 giây.
- **Kết quả 10 lần (giây):** 10,08 · 10,05 · 10,04 · 10,05 · 10,04 · 10,05 · 10,06 · 10,05 · 10,04 · 10,03.
- **Trung bình 10,05 giây; lớn nhất 10,08 giây**, đều ≤ 30 giây. **Đạt.**
- Mọi lần cho cùng kết quả 38,51 km với 3 tuyến.
- **Ghi chú trung thực:** bài pytest `test_tc34_tc35_optimisation_finishes_within_30_seconds` chỉ chạy 1 lần, với giới hạn solver 2 giây của môi trường kiểm thử. Bài này là kiểm tra nhanh, không thay cho quy trình 10 lần ở trên.

## 5. Ghi chú về phạm vi và giới hạn

- **TC41, TC42:** kết quả UAT phải do người thử thật tạo ra. Báo cáo này **không** điền kết quả UAT.
- **TC43, TC44:** đã chạy ngày 18/11/2026 trên môi trường thử, có số liệu thật (mục 7). Kết quả trên broker thật chỉ có sau bước 2b.
- **Kiểm thử trình duyệt e2e6:** chạy trên stack thử không nối broker MQTT thật, để không có dữ liệu thử đi vào backend thật. Bộ mô phỏng gửi qua HTTPS có xác minh chứng chỉ. Luồng MQTT được kiểm riêng bằng TC38 (broker thật) và lượt chạy chế độ demo của Bước 10.
- **Hai điểm kiểm tra của kịch bản trình duyệt được chỉnh cho đúng ý nghĩa** (không phải sửa lỗi chức năng):
  - e2e7: tooltip phải hiện tên trạng thái của điểm đang trỏ, thay vì luôn là "Critical".
  - Kiểm tra bảo mật: bỏ qua trạng thái của trang trống `about:blank` trước khi mở FreshTrack.

## 6. FR12 Phase 1 – kiểm thử ngày 18/11/2026 (Bước 11.2)

FR12 Phase 1 **đã đạt kiểm thử**, gồm kiểm thử backend và kịch bản trình duyệt E2E12. Kết quả này **không** có nghĩa toàn bộ FR12 hay toàn bộ dự án đã được nghiệm thu: FR12 Phase 2 chưa triển khai, và mã FR12 chưa được áp lên CSDL thật (xem mục 6.5).

### 6.1. Kịch bản trình duyệt E2E12

- **Ngày chạy:** 18/11/2026. **Phạm vi:** chỉ E2E12; không chạy các kịch bản trình duyệt khác.
- **Môi trường:** backend thử qua HTTPS ở cổng 8007, chạy trên bản sao CSDL đặt tại ổ F; giao diện qua Vite 5177. MQTT tắt. Bộ hẹn giờ No Data chạy mỗi 2 giây cho nhanh; ngưỡng 3 phút của BRULE06 giữ nguyên.
- **Kết quả: 19 PASS, 0 FAIL, 0 SKIP.**

| Nội dung kiểm tra | Kết quả |
|---|---|
| TC21: XE02 ngừng gửi dữ liệu | Chuyển sang No Data sau **189 giây** không nhận dữ liệu (yêu cầu 180–200 giây); thẻ xe, ô đếm, cảnh báo đang mở, trang Giám sát nhiệt độ và trang Cảnh báo đều hiện đúng |
| XE01, XE04 vẫn gửi đều | Không chuyển No Data |
| Cảnh báo Mất kết nối | Không có mức (`level` = null), trạng thái Mới, không có hạn xác nhận 10 phút |
| Chỉ nhận dữ liệu gửi bù cũ | XE02 **vẫn** No Data, hiện "Đã nhận lại dữ liệu gửi bù" |
| TC22: nhận bản ghi mới | XE02 thoát No Data, trở về Normal |
| Cảnh báo sau khi có dữ liệu lại | Vẫn mở, không tự động đóng |
| Vòng đời và lịch sử | Xác nhận và xử lý được (không bắt buộc nội dung xử lý); lịch sử FR14 có thông tin đợt No Data |
| Lỗi console | Không có |

Bằng chứng: `F:\FreshTrack-kiem-thu\https-regression\20261118-101258` gồm `out\e2e12 (stack B).txt`, `backend-stackB_e12.log`, `protected_before.json`, `protected_after.json` và 4 ảnh chụp trong `out\e12\`.

### 6.2. Kiểm thử backend cùng ngày

Chạy trên CSDL thử độc lập; bằng chứng tại `F:\FreshTrack-kiem-thu\retest-20261118`.

- `tests/test_us11_no_data.py`: **48 passed, 0 failed, 0 skipped**.
- Hồi quy 14 nhóm (mỗi file một tiến trình): **627 passed, 0 failed, 0 skipped**. TC38 không chạy trong lượt này vì cần broker thật cổng 1884; kết quả TC38 ở mục 3 là kết quả cũ.
- Kiểm tra kiểu và build giao diện: đạt.

### 6.3. Bằng chứng an toàn dữ liệu của lượt E2E12

- 9 file được đối chiếu trước và sau khi chạy (SHA-256, kích thước, thời gian sửa đổi) và **không thay đổi**: `freshtrack.db`, `-wal`, `-shm` và 6 file trong `database/backups`.
- Cấu hình MQTT thật (`mosquitto.conf`, `acl`, `passwords`, `mqtt/credentials.env`) không thay đổi.
- 128 file mã nguồn và kiểm thử không thay đổi.
- E2E12 chỉ dùng bản sao CSDL trên ổ F. Bản sao lưu được chép thô sang ổ F; SQLite không mở file gốc.
- Không dùng broker thật cổng 1884.

### 6.4. Giới hạn đã biết của FR12 Phase 1

| Mã | Giới hạn | Có kiểm thử khẳng định |
|---|---|---|
| G1 | Xe về kho, cảm biến tắt trong ngày: hệ thống không biết chuyến đã kết thúc nên tạo đúng 1 cảnh báo Mất kết nối | Có |
| G2 | Chuyến chạy qua 0:00: chỉ được giám sát đến hết ngày của ca (ca = một ngày, giả định từ Bước 5) | Có (chuyến ngày khác không bị xét) |
| G3 | Qua 0:00 khi xe đã có chuyến ngày hôm sau: bản ghi được gắn vào chuyến ngày hôm sau theo quy tắc FR09 hiện có | Chưa |
| G4 | Chuyến đã chốt nhưng cảm biến chưa từng gửi: không được giám sát, chỉ hiện "Chưa có dữ liệu" | Có |
| G5 | Backend khởi động lại vào ngày sau: không xét chuyến của ngày cũ, nên không có cảnh báo giả cho chuyến lịch sử | Có |
| G6 | Dừng bộ mô phỏng khi kết thúc demo: mỗi xe đang chạy có 1 cảnh báo Mất kết nối (như G1) | Chưa có bài riêng |
| G7 | Đồng hồ cảm biến chậm từ 3 phút trở lên: không vào No Data khi vẫn nhận dữ liệu; nếu đã vào No Data thì không thoát | Có |

Tài liệu gốc không định nghĩa thời điểm kết thúc chuyến; các giới hạn trên được ghi nhận, không khắc phục trong Phase 1.

### 6.5. Các việc còn lại

- **FR12 Phase 2 (M1–M4, MQTT):** bước 2a (mã nguồn, kiểm thử trên môi trường thử) và bước 2b (nâng cấp broker thật) đã xong ngày 18/11/2026, xem mục 7 và 8.
- **TC43, TC44:** đạt trên môi trường thử (mục 7).
- **Áp mã FR12 lên CSDL thật** (thêm bảng `no_data_periods`, cột `received_at`, chỉ mục): chưa thực hiện, cần phê duyệt và sao lưu trước.
- **FR17 (TC28, TC29):** đã triển khai trên môi trường thử ngày 18/11/2026 (mục 9), trừ thông báo điều chỉnh tuyến (phụ thuộc FR04/FR08). Áp lên CSDL thật cần phê duyệt riêng.
- **FR04 (TC08–TC10):** đạt trên môi trường thử ngày 18/11/2026 (mục 10). Kiểm thử chấp nhận người dùng (UAT) chưa thực hiện.
- **Bước 12, kiểm thử tích hợp và UAT (TC41, TC42):** đang thực hiện; các bước 12.1–12.6 đã xong (mục 11). UAT chưa chạy.

## 7. FR12 Phase 2a – MQTT, TC43, TC44 (ngày 18/11/2026)

Phase 2a chỉ chạy trên **môi trường thử**: broker Mosquitto thử ở cổng 1885 (có mật khẩu, ACL, lưu ra đĩa), backend thử HTTPS ở cổng 8007 trên bản sao CSDL ở ổ F. Broker thật (cổng 1884), cấu hình, ACL, mật khẩu và CSDL thật không thay đổi trong bước 2a. Việc nâng cấp broker thật là **bước 2b**, thực hiện sau đó cùng ngày (mục 8.1).

### 7.1. Nội dung M1–M4

| Mục | Nội dung |
|---|---|
| M1 | Backend dùng phiên MQTT lưu lại (tin QoS 1 chờ ở broker khi backend tạm ngắt). Dữ liệu thật và demo dùng chủ đề và mã client riêng (`freshtrack/temperature/`, `freshtrack-backend-real`; `freshtrack-demo/temperature/`, `freshtrack-backend-demo`), nên hai bên không nhận tin của nhau |
| M2 | Broker lưu ra đĩa: `persistence true`, `autosave_interval 60`, `persistent_client_expiration 1d`, `max_queued_messages 2000`; ACL thêm chủ đề demo. Áp vào broker đang có bằng `scripts/upgrade-mqtt-config.ps1` (mặc định chỉ xem trước, có sao lưu, không tạo lại mật khẩu) |
| M3 | Thời gian chờ kết nối lại tối đa 10 giây (backend và bộ mô phỏng) |
| M4 | Bộ mô phỏng gửi bù ngay khi có lại kết nối; nhịp lấy mẫu 60 giây không đổi |

### 7.2. Kết quả kiểm thử

- `tests/test_fr12_phase2_mqtt.py`: **15/15 đạt**.
- Hồi quy liên quan (`test_simulator_resilience`, `test_us08_telemetry`, `test_us11_no_data`): **117 passed, 0 failed, 1 deselected** (TC38, vì cần broker thật cổng 1884).

### 7.3. TC44 và TC43

K1–K3 là **kịch bản kiểm thử bổ sung do nhóm xây dựng**, không phải danh sách nguyên văn của tài liệu gốc. Bộ mô phỏng chạy chu kỳ 60 giây thật. Thời gian đo từ lúc kết nối được khôi phục đến khi bản ghi đầu tiên được hệ thống nhận (`received_at`).

| Pha (giây sau nhịp gửi) | K1: cắt đường thiết bị → broker | K2: broker dừng rồi chạy lại |
|---|---|---|
| 0 | 3,04 giây | 2,64 giây |
| 10 | 5,12 giây | 4,81 giây |
| 20 | 7,24 giây | 6,94 giây |
| 30 | 9,45 giây | 9,02 giây |
| 45 | 6,38 giây | 6,19 giây |
| 55 | 8,01 giây | 7,68 giây |

- **TC44: đạt 12/12 pha**, lớn nhất **9,45 giây** (ngưỡng ≤ 1 chu kỳ = 60 giây). Mỗi lần mất kết nối kéo dài 115–170 giây.
- **TC43:** trong lúc mất kết nối ở K1, K2 và K3 (cắt kênh HTTP), tối ưu tuyến trả 201 (3 tuyến, khoảng 10 giây) và Dashboard trả 200. K3 chỉ dùng cho TC43, không tính vào TC44.
- Kiểm thử độ bền riêng (không tính vào TC44): backend tạm tắt 150 giây, 9/9 bản ghi gửi trong thời gian đó được lưu khi backend chạy lại.
- Toàn bộ lượt chạy MQTT: 135 bản ghi tạo ra, 135 bản ghi được lưu, không mất, không trùng.

Bằng chứng: `F:\FreshTrack-kiem-thu\fr12-phase2\tc44-20261118-105507\` (`results.json`, `run.log`, `backend.log`, `protected_before.json`, `protected_after.json`).

### 7.4. Giới hạn đã xác định

- **Bộ mô phỏng mặc định gửi vào chủ đề demo.** Muốn gửi dữ liệu thật phải chỉ định rõ `--topic-prefix freshtrack/temperature/`. Trước bước 2b, ACL của broker thật chưa có chủ đề demo, nên chế độ demo qua MQTT chưa dùng được trên broker thật (kênh HTTP vẫn dùng được); từ bước 2b (mục 8.1), ACL đã có chủ đề demo. Bộ mô phỏng chạy không có `--vehicles` sẽ đọc CSDL thật để lấy danh sách xe, vì vậy khi demo luôn chỉ định `--vehicles`.
- **Broker mất điện hoặc bị tắt đột ngột** có thể mất tối đa khoảng 60 giây tin đang chờ chưa kịp ghi ra đĩa (`autosave_interval 60`). Các lần dừng broker trong kiểm thử đều có kiểm soát.
- **Nếu xử lý tiếp nhận gặp lỗi hệ thống**, xác nhận MQTT (ACK) vẫn được gửi dù bản ghi chưa được lưu vào CSDL (chỉ ghi vào `telemetry_errors.jsonl`). Vì vậy không khẳng định "không mất dữ liệu" tuyệt đối.

## 8. FR12 trên broker thật – bước 2b và demo thực tế (ngày 18/11/2026)

### 8.1. Bước 2b – nâng cấp broker thật cổng 1884

- Chạy `scripts/upgrade-mqtt-config.ps1 -Apply` cho broker thật: bật `persistence true` (cùng các tham số ở mục 7.1) và thêm quyền chủ đề demo vào ACL. Mật khẩu và `mqtt/credentials.env` không đổi (so từng byte với bản sao lưu).
- Kiểm tra mức broker bằng tài khoản hiện có, trước và sau khi khởi động lại: sai mật khẩu bị từ chối; thiết bị gửi được vào chủ đề thật và chủ đề demo; chủ đề ngoài ACL không ai nhận; dừng có kiểm soát thì file lưu trữ `mosquitto.db` được ghi.
- Sao lưu: `%LOCALAPPDATA%\FreshTrack\mqtt\backup-20261118-122457` và `F:\FreshTrack-kiem-thu\fr12-phase2b\backup\`.

### 8.2. Demo thực tế No Data và phục hồi kết nối

**Môi trường:** `scripts/start-dev.ps1 -Demo`: broker thật 1884, backend demo dùng **CSDL demo** (`%LOCALAPPDATA%\FreshTrack\demo\freshtrack-demo.db`, có migration FR12), chủ đề `freshtrack-demo/temperature/`, mã client `freshtrack-backend-demo`. CSDL thật không được dùng và không bị migration. Người dùng thao tác trên giao diện.

| Nội dung | Kết quả ghi nhận |
|---|---|
| Ngừng nhận dữ liệu | XE01, XE02, XE04 đều chuyển No Data; **No Data từ 12:52:19**, bản ghi cuối đo lúc **12:49:19** |
| Cảnh báo Mất kết nối | Tạo 3 cảnh báo **CB00004** (XE01), **CB00005** (XE02), **CB00006** (XE04), thời điểm phát sinh 12:52:32 |
| Dữ liệu trở lại | Cả 3 xe có dữ liệu mới lúc **13:08:55**; trang Giám sát nhiệt độ hiện "MQTT đã kết nối" |
| Trạng thái sau phục hồi | XE01, XE02 trở về Normal. XE04 phân loại theo nhiệt độ thực tế (Warning lúc 13:09, Critical lúc 13:12 theo kịch bản nhiệt độ của bộ mô phỏng), không phải do mất kết nối |
| Xử lý cảnh báo | 3 cảnh báo được xác nhận lúc 13:11:51–13:11:54 (ảnh 131202); việc ghi kết quả xử lý theo xác nhận của người dùng (ảnh 131354 là hộp thoại ghi kết quả CB00006) |

**Ảnh bằng chứng** (thư mục `%USERPROFILE%\Pictures\Screenshots\`, tên `Screenshot 2026-11-18 <giờ>.png`):

- `125716`: menu Cảnh báo nhiệt độ có 6 cảnh báo đang mở.
- `130612`: trang Cảnh báo nhiệt độ, các cảnh báo Mất kết nối CB00005, CB00006 ở trạng thái Mới, "No Data từ 12:52:19 · bản ghi cuối đo lúc 12:49:19", nhiệt độ chuyến hiện tại No Data.
- `130919`: trang Giám sát nhiệt độ sau phục hồi, XE01, XE02 Normal "từ 13:08:55", "MQTT đã kết nối".
- `131202`: 3 cảnh báo CB00004–CB00006 "Đã xác nhận", kèm "Có dữ liệu mới trở lại lúc 13:08:55".
- `131354`: hộp thoại ghi kết quả xử lý CB00006.
- Các ảnh khác cùng buổi (từ `124422` đến `131132`) được lưu cùng thư mục.

**Đối chiếu test case:** kết quả này là bằng chứng bổ sung cho TC21, TC22 (đã ĐẠT ở mục 6) trên broker thật và CSDL demo; không thay đổi trạng thái test case nào. TC41, TC42 (UAT) vẫn chưa chạy. TC44 không được đo trong buổi demo.

**Ghi nhận thêm (chưa sửa):** hộp thoại ghi kết quả xử lý của cảnh báo Mất kết nối hiển thị "mức ." (mức để trống) và nhãn "Nội dung xử lý (không bắt buộc với Warning)"; với cảnh báo Mất kết nối, nội dung xử lý cũng không bắt buộc. Đây là lỗi hiển thị chữ, không ảnh hưởng việc xử lý.

## 9. FR17 / US15 – Tuyến và thông báo cho tài xế (ngày 18/11/2026, Bước 11.3)

Triển khai và kiểm thử chỉ trên **CSDL thử và bản sao CSDL ở ổ F**. CSDL thật, CSDL demo và broker thật không được dùng; CSDL thật chưa được thêm các bảng, cột của FR17.

### 9.1. Phạm vi đã triển khai và cách diễn giải tài liệu

| Nội dung | Triển khai |
|---|---|
| Giao chuyến cho tài xế (P2.6) | Điều phối viên chọn tài khoản có vai trò Tài xế cho chuyến đã chốt (trang Chuyến giao hàng). Mỗi chuyến giao **một lần**; chuyến đã có tài xế trả HTTP 409 vì việc đổi tài xế chưa được đặc tả. Không giới hạn số chuyến của một tài xế |
| Tài xế xem tuyến (AC 15-1) | Trang "Chuyến của tôi": thứ tự điểm giao và thời gian dự kiến của chuyến được giao |
| Phân quyền (AC 15-3) | Tài xế chỉ thấy chuyến của mình; chuyến khác trả 404 (không tiết lộ chuyến tồn tại). API chung về chuyến, cảnh báo, Dashboard, giám sát vẫn chặn tài xế (403) |
| Thông báo (AC 15-2, phần nhiệt độ) | **Chỉ cảnh báo Critical** của chuyến được giao, có nút "Đã nhận thông báo". Diễn giải theo BRULE08 ("Khi xe có cảnh báo Critical, tài xế được thông báo") và Từ điển dữ liệu mục 5.2.5 d (Warning, Mất kết nối không thông báo tài xế), dù BRD FR17 và US15 ghi "cảnh báo nhiệt độ" |
| Xác nhận của tài xế | Lưu trên cảnh báo trong D7 (người xác nhận, thời điểm; "Xác nhận đã nhận" = Có khi có thời điểm), mỗi cảnh báo một lần; không thay đổi vòng đời Mới → Đã xác nhận → Đã xử lý của Giám sát chuỗi lạnh. Giám sát thấy dòng "Tài xế đã nhận thông báo" |
| Kênh thông báo | Hiển thị trên giao diện web, tự làm mới mỗi 5 giây; không SMS, email hay dịch vụ trả phí |

### 9.2. Kết quả kiểm thử

- `tests/test_us15_driver.py`: **23/23 đạt** (giao chuyến, TC28, AC 15-3, TC29 phần Critical, phân quyền 5 vai trò, ràng buộc CSDL, migration).
- Hồi quy trực tiếp: `test_us05_trips` 57, `test_us10_alerts` 28, `test_us12_alert_handling` 31, `test_us16_auth` 132: **248 passed, 0 failed, 0 skipped**.
- Kịch bản trình duyệt **E2E13 qua HTTPS: 17/17 đạt**, không lỗi console. Bằng chứng: `F:\FreshTrack-kiem-thu\https-regression\20261118-143807\` (`out\e2e13 (stack B).txt`, 5 ảnh trong `out\e13\`); các file sao lưu và CSDL thật được đối chiếu trước và sau, không đổi.
- Kiểm thử đã nghiệm thu được cập nhật theo phê duyệt: `test_d7_table_shape` thêm 2 cột xác nhận của tài xế vào danh sách cột D7.

### 9.3. Giới hạn còn lại

- **Thông báo điều chỉnh tuyến (F-2.6-3, F-2.6-4) chưa triển khai:** sau khi chốt, tuyến bị khóa (FR05). FR04 (mục 10) chỉ điều chỉnh phương án **chưa chốt**, tức là trước khi có tài xế được giao; chức năng mở lại chuyến đã chốt và FR08 không thuộc phạm vi (quyết định Q7). Vì vậy AC 15-2 và TC29 chỉ **đạt một phần**.
- **Đổi tài xế** chưa được đặc tả nên chưa có.
- Không làm chức năng xem nhiệt độ xe của tài xế (F4 "Xem xe của mình").
- Dữ liệu mẫu chỉ có 1 tài khoản tài xế; khi cần thêm, Quản trị tạo qua chức năng quản lý tài khoản (FR18).
- Bài kiểm thử `test_step8_scope_has_no_no_data_alerts_and_no_driver_notifications` được cập nhật theo phê duyệt: bỏ điều kiện cấm route FR17 và đọc danh sách route từ lược đồ OpenAPI (với FastAPI 0.162, `app.routes` không lộ đường dẫn của router con nên cách kiểm tra cũ không có tác dụng).

## 10. FR04 / US04 – Điều chỉnh tuyến (ngày 18/11/2026, Bước 11.4)

Triển khai và kiểm thử chỉ trên **CSDL thử** (CSDL tạm của pytest, và một CSDL mới, trống ở ổ F cho E2E14). CSDL thật, CSDL demo và broker thật không được dùng. FR04 không thêm bảng hay cột, không cần migration riêng.

### 10.1. Phạm vi đã triển khai (quyết định Q1–Q7 đã được phê duyệt)

| Nội dung | Triển khai |
|---|---|
| Điều chỉnh (AC 04-1) | Điều phối viên đổi thứ tự điểm giao hoặc chuyển cửa hàng giữa các xe trên phương án **chưa chốt**; hệ thống tính lại tải, quãng đường, thời gian theo BRULE02 |
| Xem trước | `POST /api/routing/plans/{id}/adjustment/preview`: tính lại, **không lưu**. Bố trí vượt tải chỉ tồn tại trong kết quả xem trước (Q1) |
| Lưu | `PUT /api/routing/plans/{id}/adjustment`: lưu thành bản "Đã điều chỉnh". Vượt tải hoặc sai cấu trúc (thiếu, trùng, lạ cửa hàng hay xe) trả 422; phương án đã chốt trả 409 |
| Phiên bản (AC 04-3) | Mỗi phương án có một bản "Đề xuất gốc" (không bao giờ bị sửa) và tối đa một bản "Đã điều chỉnh"; lần lưu sau thay thế bản điều chỉnh trước (Q2). `GET /api/routing/plans/{id}/versions` trả cả hai bản và phiên bản hiệu lực |
| Chốt (AC 04-2) | Chốt dùng **phiên bản hiệu lực** (bản đã điều chỉnh nếu có). API chốt tự kiểm tra lại BRULE01, gồm tải trọng và việc mọi cửa hàng đều có xe phục vụ |
| KPI | FR07 vẫn tính trên bản đề xuất gốc (Q4, Từ điển dữ liệu 5.1.5) |
| Không thuộc phạm vi | Lưu người và thời điểm điều chỉnh, lịch sử điều chỉnh (Q3); chức năng hoàn tác riêng (Q6); thông báo điều chỉnh tuyến cho tài xế, mở lại chuyến đã chốt, FR08 (Q7) |
| Phân quyền | Chỉ Điều phối viên (F2 "Sửa") được điều chỉnh. Quản lý vận hành và Giám sát chuỗi lạnh chỉ xem hai phiên bản; Tài xế và Quản trị bị chặn (403); chưa đăng nhập trả 401 |

### 10.2. Kết quả kiểm thử

| Loại | Kết quả | Bằng chứng |
|---|---|---|
| Backend: `tests/test_us04_adjustment.py` | **29/29 đạt** | `F:\FreshTrack-kiem-thu\fr04\us04-run3.txt` |
| Kiểm thử đột biến (cài lỗi bằng monkeypatch, không sửa mã nguồn) | **6/6 lỗi cài vào đều bị phát hiện** | `F:\FreshTrack-kiem-thu\fr04\mutants.txt` |
| Giao diện trên API giả trong bộ nhớ (Edge chạy ẩn, không backend, không CSDL) | **46/46 đạt** | `F:\FreshTrack-kiem-thu\fr04\fe04-run2.txt`, ảnh trong `fe04-run2\` |
| Build giao diện (`tsc --noEmit`, `vite build`) | Đạt (Vite cảnh báo có chunk lớn hơn 500 kB) | `F:\FreshTrack-kiem-thu\fr04\frontend-build-1.txt` |
| **E2E14** qua HTTPS: giao diện và backend thật trên CSDL mới, trống | **68/68 đạt**, không lỗi console ngoài các phản hồi 4xx cố ý tạo ra | `F:\FreshTrack-kiem-thu\https-regression\20261118-213801\out\e2e14 FR04 (CSDL moi).txt`; 5 ảnh, `network.json`, `g.json`, `final.json` trong `out\e14\` |
| Kiểm tra chỉ đọc CSDL thử sau E2E14 | **9/9 đạt**, `PRAGMA integrity_check` = ok | `…\20261118-213801\out\e2e14 DB (chi doc).txt` |
| Hồi quy liên quan (`test_us02_us03_routing`, `test_us05_trips`, `test_us06_us07_evaluation`, `test_us14_dashboard`, `test_us15_driver`, `test_us16_auth`) | **311/312 đạt, 1 lỗi** (không phải toàn bộ đạt) | `F:\FreshTrack-kiem-thu\fr04\regression.txt` |

**Bài hồi quy bị lỗi:** `test_us05_trips.py::test_failure_during_save_leaves_no_partial_data` (FR05).
- Lỗi `StopIteration` ở dòng 228, trong bước dựng dữ liệu, trước khi gọi API chốt: phương án tạo lần thứ hai không có tuyến cho chiếc xe cuối của phương án thứ nhất.
- Chạy riêng 5 lần đều đạt (`F:\FreshTrack-kiem-thu\fr04\us05-flaky-recheck.txt`).
- Giả thuyết: solver với giới hạn thời gian không luôn chọn cùng một xe. Giả thuyết này **chưa được xác minh** bằng log, nên bài này vẫn được ghi là lỗi trong lượt hồi quy.

**E2E14 theo từng bước:**

| Bước | Nội dung | Kết quả |
|---|---|---|
| S1–S2 | Tối ưu trên CSDL mới; xem bản gốc, ghi mốc G | Đạt (TC10) |
| S3 | Đổi thứ tự, xem trước; giao diện hiển thị đúng số liệu backend trả về | Đạt (TC08) |
| S4 | Bố trí vượt tải: có cảnh báo, nút Lưu bị khóa, PUT gọi thẳng trả 422, không có gì được lưu | Đạt (TC09) |
| S5–S6 | Đổi thứ tự kèm chuyển cửa hàng, lưu, tải lại trang; bản gốc trùng mốc G | Đạt (TC08, TC10) |
| S7 | Điều chỉnh lần 2 thay thế lần 1; bản gốc vẫn trùng mốc G | Đạt (Q2) |
| S8 | KPI và trang Đánh giá hiệu quả dùng bản gốc | Đạt (Q4) |
| S9–S10 | Chốt bằng `POST …/confirm`: mọi chuyến trỏ tới tuyến đã điều chỉnh; sau chốt, xem trước và lưu đều trả 409; vẫn xem được hai phiên bản | Đạt (TC09, TC10) |
| S11 | Phân quyền 4 vai trò và người chưa đăng nhập | Đạt |

**An toàn dữ liệu của lượt E2E14:**
- CSDL thử `stackA_e14.db` được tạo mới trong `F:\FreshTrack-kiem-thu\https-regression\20261118-213801\`.
- Trước khi khởi động backend, bộ khung chạy kiểm tra đường dẫn CSDL, khóa JWT dùng một lần, device key thử, việc tắt MQTT và vị trí log; bất kỳ điểm nào sai thì backend không được khởi động.
- 27 tệp được bảo vệ (CSDL thật cùng WAL/SHM, CSDL demo, các bản sao lưu, `.jwt_secret`, `.device_key`, `credentials.env`, cấu hình Mosquitto, ACL, tệp mật khẩu) được đối chiếu trước và sau: **không đổi**, và không có tệp mới trong `database/` (`protected_before.json`, `protected_after.json`).
- Không chạy simulator, không gửi telemetry.

### 10.3. Giới hạn còn lại

- Kiểm thử chấp nhận người dùng (UAT) cho FR04 chưa thực hiện; kết quả ở trên là kiểm thử kỹ thuật.
- Bài hồi quy FR05 lỗi chập chờn (mục 10.2): đã điều tra và sửa bước dựng dữ liệu của bài kiểm thử ở Bước 12.2 (mục 11.1).
- Hai người điều chỉnh cùng lúc thì lần lưu sau ghi đè lần trước. Mỗi lần lưu là một bố trí đầy đủ và hợp lệ, nên BRULE01 vẫn được bảo đảm.
- Bản đã điều chỉnh lưu tuyến của mọi xe được dùng, kể cả xe không thay đổi gì.
- Giao diện chưa hỗ trợ kéo thả; thao tác bằng nút ↑/↓ và ô chọn xe.
- Thông báo điều chỉnh tuyến cho tài xế không thuộc FR04 (Q7); TC29 vẫn **đạt một phần** (mục 9.3).
- CSDL thật chưa có schema FR12, FR17. Đưa FR04 lên môi trường thật đi kèm với việc áp các thay đổi đó và cần phê duyệt riêng.
- Tồn đọng của bộ khung kiểm thử (không thuộc mã nguồn dự án): bộ khung từng ép device key thử cho mọi stack, làm E2E6 lỗi nếu chạy. Đã xử lý ở Bước 12.3 (mục 11.1).

## 11. Bước 12 – Kiểm thử tích hợp (ngày 18/11/2026)

Mọi bước chạy trên **môi trường thử** (CSDL tạm của pytest, CSDL thử ở ổ F, broker thử cổng 1885). Ở mỗi bước, các tệp được bảo vệ (CSDL thật cùng WAL/SHM, CSDL demo, `.jwt_secret`, `.device_key`, `credentials.env`, cấu hình, ACL, mật khẩu của broker thật) được đối chiếu SHA-256, kích thước, thời gian sửa trước và sau: **không đổi**. Broker thật cổng 1884 không được khởi động.

### 11.1. Kết quả từng bước

| Bước | Nội dung | Kết quả | Bằng chứng |
|---|---|---|---|
| 12.1 | Toàn bộ pytest backend (mốc tích hợp sau FR12 Phase 2, FR17, FR04) | **742 đạt, 1 bỏ qua, 0 lỗi** (16 phút 3 giây). Bài bị bỏ qua không được ghi tên trong log (chạy `-q`); theo điều kiện trong mã, đó là bài cần broker thật 1884 (TC38), khi cổng 1884 đang tắt | `F:\FreshTrack-kiem-thu\buoc-12\pytest-full.txt` |
| 12.2 | Bài FR05 lỗi chập chờn `test_failure_during_save_leaves_no_partial_data` | Nguyên nhân rất có khả năng: bước dựng dữ liệu giả định hai phương án dùng chung chiếc xe của tuyến cuối, trong khi 4 xe giống nhau và solver có thể để trống xe khác. Theo phê duyệt, chỉ sửa cách chọn xe (chọn xe có trong cả hai phương án). Sau khi sửa: bài riêng 1/1, `test_us05_trips` **57/57** | `buoc-12\fr05-investigation.txt`, `test_us05_trips.diff`, `us05-fix-file.txt` |
| 12.3 | Bộ khung E2E: device key | Stack A dùng `database/.device_key` có sẵn (chỉ đọc, có kiểm tra tệp không đổi); stack B và E2E14 dùng khóa thử. E2E6 chấp nhận từ 3 chuyến trở lên. **E2E5 22/22, E2E6 18/18** | `buoc-12\run.py.12.3-total.diff`; `F:\FreshTrack-kiem-thu\https-regression\20261118-225717\` |
| 12.4 | E2E bị ảnh hưởng trực tiếp bởi FR12 Phase 2, FR17, FR04 | **E2E3 23/23, E2E4 21/21, E2E8 27/27, E2E12 19/19, E2E13 17/17** (107/107) | `F:\FreshTrack-kiem-thu\https-regression\20261118-230451\` |

Trên mã nguồn hiện tại đã có kết quả E2E3, 4, 5, 6, 8, 12, 13, 14. E2E1, 2, 7, 9, 11 và kiểm tra bảo mật trên stack thử đạt lần cuối ngày 15/11, trước FR17 và FR04 (chỉ bị ảnh hưởng gián tiếp); chưa chạy lại.

### 11.2. Đồng bộ tài liệu (Bước 12.6)

- Phiếu UAT TC41 kiểm đủ 4 trạng thái Normal, Warning, Critical, No Data (thêm lượt L5 về No Data); TC42 giữ nguyên mục tiêu của NFR05.
- Kịch bản demo bổ sung FR04 (điều chỉnh tuyến), FR17 (giao chuyến, tài xế nhận thông báo), FR12 (No Data, phục hồi) và FR14 (tra cứu lịch sử).

### 11.3. Đối chiếu TC26 (FR14)

| Tiêu chí (Backlog US13, TC26) | Bằng chứng |
|---|---|
| AC 13-1: lọc **nhiệt độ** theo xe, chuyến, khoảng thời gian | `test_tc26_search_by_vehicle_returns_every_trip_of_that_vehicle_only`, `test_tc26_search_by_trip_never_mixes_trips_of_the_same_vehicle`, `test_tc26_time_range_is_half_open_and_uses_the_time_zone`, `test_tc26_combined_filters` |
| AC 13-1: lọc **cảnh báo** theo xe, chuyến, thời gian | `test_alert_history_filters_by_vehicle_trip_and_raised_time` |
| AC 13-2: biểu đồ khớp dữ liệu đã tiếp nhận | `test_tc26_chart_series_is_exactly_the_table_of_the_same_filter` (so với bản ghi trong D6) |
| "Sau khi chuyến kết thúc" | E2E11 (28/28, ngày 15/11, `https-regression\20261115-171705`) tra cứu chuyến của ca 12/11 và 13/11, tức các ca đã qua. Tài liệu gốc không định nghĩa thời điểm kết thúc chuyến; ca được hiểu là một ngày (giả định của FR09) |
| Chạy trên mã hiện tại | `test_us13_history` nằm trong lượt pytest toàn bộ 742 đạt (mục 11.1) |

E2E11 chạy trước khi có FR17 (thêm cột xác nhận của tài xế vào cảnh báo); phần API tương ứng được kiểm bằng pytest trên mã hiện tại.
