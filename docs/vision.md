# Tầm nhìn sản phẩm và kế hoạch lại (replan)

Tài liệu này ghi lại hướng đi của Point Cloud Explorer sau khi đánh giá lại dự án (30/11/2026). Các epic [#102](https://github.com/padoruqm/SE2026-T14/issues/102) đến [#106](https://github.com/padoruqm/SE2026-T14/issues/106) và các issue R01–R23 bám theo tài liệu này.

## Đây là gì

Một **công cụ nội bộ cho đội khảo sát địa không gian** để xem nhanh một khu vực (site) từ dữ liệu LiDAR trên trình duyệt: có cái nhìn tổng quan, lọc theo phân loại (classification), cắt vùng, đo đạc, đánh dấu vị trí, rồi xuất dữ liệu để xử lý tiếp. Dữ liệu mẫu chính là các tile của NSW Spatial Services.

Đây là điểm giữa CloudCompare và một Potree viewer: **không tái tạo CloudCompare**, chỉ mang vào những chức năng hữu ích nhất của quy trình xem nhanh, dựa trên công nghệ trình duyệt hiện đại.

## Quy mô dự kiến

Mỗi site là **một hình chữ nhật nhỏ, dưới khoảng 5 km²**: một bãi biển, một rặng đá, một đoạn bờ biển hoặc một vịnh nhỏ. Thường chỉ nằm trong một đến hai tile LiDAR 2×2 km (mỗi tile 4 km²), tức vài triệu đến khoảng 30 triệu điểm cho một dataset. Vì vậy MVP **không cần xem nhiều tile cùng lúc**; cắt một vùng chữ nhật từ tile để làm site là thao tác chính.

Bộ NSW Kurnell đến Salmon Haul (14 tile, khoảng 56 km², khoảng 75 triệu điểm) là dữ liệu thử tải và benchmark, không phải quy mô thông thường.
## Vì sao có server

Chuyển LAZ sang định dạng chia nhỏ của Potree và cắt bằng PDAL đều dùng chương trình native, trình duyệt không chạy được. Server cũng giữ dữ liệu của site trên máy của đội và phục vụ nhiều trình duyệt. Bản demo chạy trên một máy chủ tại nhà, truy cập qua Tailscale (tailnet), có đăng nhập.

## Nguyên tắc

1. **Dùng lại trước khi tự viết.** Ưu tiên thư viện có tài liệu tốt, còn được bảo trì, giấy phép phù hợp (Potree, PotreeConverter, PDAL, FastAPI, Vue). Chỉ tự viết khi không có gì phù hợp hoặc khi yêu cầu môn học đòi hỏi (bảng hiệu năng, benchmark, giao thức worker).
2. **Chức năng đến từ quy trình CloudCompare thực tế**, do người có kiến thức miền xác nhận bằng mắt.
3. **Ghi rõ những gì mình mượn** trong `docs/architecture.md` (issue #124): thư viện làm gì, vì sao chọn, code của mình chạm vào đâu.
4. **Yêu cầu môn học vẫn là ưu tiên**: LOD, camera orbit/fly, clipping, đo đạc, annotation, bảng FPS/bộ nhớ, benchmark, memory test, giao thức worker, mục tiêu hiệu năng có tài liệu.

## Phạm vi

| Có | Không làm (ngoài phạm vi) |
|---|---|
| Thư viện dataset, đổi file | Quản lý nhiều người dùng và phân quyền chi tiết |
| Màu theo RGB, độ cao, intensity, classification (có chú giải) | Tái tạo toàn bộ CloudCompare |
| Đo khoảng cách, cắt hộp, cắt đa giác (giữ trong hoặc ngoài) | Lưu trữ đám mây, HA, nhiều server |
| Annotation lưu theo dataset | Phân đoạn tự động tổng quát (chỉ là stretch) |
| Lọc theo classification và dải Z | Job bền vững qua restart (giới hạn đã biết) |
| Đăng nhập, triển khai qua tailnet | |

## Kế hoạch

| Mốc | Hạn | Nội dung |
|---|---|---|
| Sprint 4 | 14/12/2026 | Lõi có thể demo: thư viện, màu, bố cục, cắt đa giác, annotation, bảng hiệu năng, đăng nhập |
| Sprint 5 | 28/12/2026 | Đủ, ổn định, có tài liệu: bộ lọc, benchmark, memory test, giao thức worker, củng cố Docker, failsafe, tài liệu bảo vệ |

Công việc dự phòng (stretch, không thuộc sprint): ghép tile (#127), camera bay (#128), phân loại mặt đất tự động (#129).

## Năm epic

| Epic | Nội dung |
|---|---|
| [E1 #102](https://github.com/padoruqm/SE2026-T14/issues/102) | Xem dữ liệu lớn và hiệu năng |
| [E2 #103](https://github.com/padoruqm/SE2026-T14/issues/103) | Kiểm tra và chỉnh sửa (đo, cắt, annotation, lọc) |
| [E3 #104](https://github.com/padoruqm/SE2026-T14/issues/104) | Site và dữ liệu (thư viện, màu, bố cục, giới hạn upload) |
| [E4 #105](https://github.com/padoruqm/SE2026-T14/issues/105) | Truy cập và triển khai (đăng nhập, tailnet) |
| [E5 #106](https://github.com/padoruqm/SE2026-T14/issues/106) | Sẵn sàng demo (kiểm thử, failsafe, tài liệu, kiểm tra bằng mắt) |

## Quy tắc làm việc (không đổi)

- Mỗi thay đổi có một issue, PR ghi `Closes #N`, nhánh `type/issue#-slug`, PR vào `dev`.
- Commit theo `type(scope): subject`; PR cần người khác duyệt; thay đổi giao diện kèm ảnh chụp.
- Issue mới viết sẵn bối cảnh (file cần đọc, cách kiểm thử) để có thể giao cho agent làm độc lập.
