# Tầm nhìn sản phẩm và kế hoạch (bản chốt 30/11/2026)

Tài liệu này là nguồn tham chiếu duy nhất cho hướng đi của Point Cloud Explorer. Backlog gồm tám lát cắt, SL1 đến SL8 ([#138](https://github.com/padoruqm/SE2026-T14/issues/138) đến [#145](https://github.com/padoruqm/SE2026-T14/issues/145)), và các issue con nằm dưới chúng.

## Đây là gì

Một **công cụ nội bộ cho đội khảo sát địa không gian** để xử lý nhanh dữ liệu LiDAR theo từng site trên trình duyệt: xem toàn bộ vùng dữ liệu trên bản đồ, khoanh các site, kiểm tra và cắt trong 3D, lọc theo phân loại, rồi xuất mỗi site thành một file LAZ mới cho đồng nghiệp xem và tải. Dữ liệu mẫu là các tile NSW Spatial Services (ELVIS), và quy trình tương tự dữ liệu LINZ.

Đây là điểm giữa CloudCompare và một Potree viewer: **không tái tạo CloudCompare**, chỉ mang những chức năng hữu ích nhất của quy trình xem nhanh vào trình duyệt. Điểm khác biệt chính: thấy **footprint của cả bộ dữ liệu trên bản đồ** mà không phải nạp tile nào.

## Quy mô dự kiến

Mỗi site là **một hình chữ nhật nhỏ, dưới khoảng 5 km²** (một bãi biển, một rặng đá, một đoạn bờ biển, một vịnh nhỏ), thường nằm trong một đến hai tile 2×2 km. Bộ NSW Kurnell đến Salmon Haul (14 tile, khoảng 56 km², khoảng 75 triệu điểm) là dữ liệu thử tải và benchmark, không phải quy mô thông thường.

## Quy trình và các màn hình

```
Đăng nhập → Danh sách dự án → Tạo dự án: tải lên thư mục tile
   → Bản đồ footprint (OSM / Esri) → khoanh các hình chữ nhật = site
   → Trình sửa 3D, mỗi site một tab → xuất LAZ → Trang bản xuất (xem, tải)
Phụ: Annotation viewer (chỉ xem)
```

Bảy màn hình: đăng nhập, danh sách dự án, tải thư mục, bản đồ, trình sửa 3D, trang bản xuất, annotation viewer. Ngoài các màn hình này không có trang hay tính năng lớn nào khác.

## Vai trò và quy tắc làm việc trên dữ liệu

| | Biên tập viên | Người xem |
|---|---|---|
| Tạo dự án, tải tile, tạo site | Có | Không |
| Sửa trong 3D, xuất, ẩn hoặc xóa bản xuất, xóa site | Có | Không |
| Xem footprint, 3D (chỉ đọc), annotation, tải bản xuất | Có | Có |

- **Khoá dự án:** một dự án chỉ có một biên tập viên đang làm việc tại một thời điểm, không có cộng tác thời gian thực hay ghi đè. Người khác chỉ vào làm tiếp khi người trước thoát phiên hoặc tạm dừng. Cơ chế là "thuê" có nhịp tim (khoảng 60 giây), tự hết hạn sau khoảng 10 phút không hoạt động, không có "ép mở khoá". Người xem không bao giờ bị chặn.
- **Tạm dừng và làm lại:** mỗi site lưu một **danh sách thao tác không phá hủy** (hình chữ nhật, bộ lọc class, box section, loại điểm bằng đa giác). Tạm dừng là lưu trạng thái; làm lại là sửa danh sách rồi xuất lại.
- **Bản xuất:** lưu hết theo mặc định, kèm tham số tạo ra nó và người xuất; biên tập viên quản lý (ẩn hoặc xóa).

## Kiến trúc

- **Server (Docker):** nginx phục vụ giao diện và chuyển tiếp `/api`; FastAPI một tiến trình; lưu bền vững bằng SQLite; hàng đợi xử lý chạy PotreeConverter và PDAL; thư mục tile gốc và các bản xuất nằm trên đĩa.
- **Trình duyệt:** Vue, Potree (vẽ WebGL, chọn mức chi tiết theo camera, giải mã trong Web Workers), bản đồ, các công cụ. Ngân sách điểm vẽ cố định 1 triệu, nên chi phí phía client không tăng theo kích thước site.
- **Triển khai demo:** máy chủ tại nhà, truy cập qua Tailscale, có đăng nhập; laptop Ubuntu là phương án dự phòng chạy cục bộ.
- **Điều kiện đã biết:** job hiện nằm trong bộ nhớ và backend chạy một tiến trình (cần chuyển job mới sang lưu bền vững); bản đồ nền tải từ internet nên nhà cung cấp biết vùng đang xem; mỗi dự án một CRS.

## Nguyên tắc

1. **Dùng lại trước khi tự viết:** thư viện có tài liệu tốt, còn được bảo trì (Potree, PotreeConverter, PDAL, FastAPI, Vue, pyproj, Leaflet hoặc OpenLayers). Chỉ tự viết khi không có gì phù hợp hoặc khi yêu cầu môn học đòi hỏi.
2. **Chức năng đến từ quy trình CloudCompare thực tế**, do người có kiến thức miền xác nhận bằng mắt.
3. **Yêu cầu môn học vẫn là ưu tiên:** LOD, orbit và fly, clipping, đo đạc, annotation, bảng FPS/bộ nhớ, benchmark, memory test, giao thức worker, mục tiêu hiệu năng có tài liệu.
4. **Ghi rõ những gì mượn** trong `docs/architecture.md` (issue #124).

## Các lát cắt

| Lát cắt | Nội dung | Mốc |
|---|---|---|
| [SL1 #138](https://github.com/padoruqm/SE2026-T14/issues/138) | Nền tảng: đăng nhập, vai trò, dự án, lưu trữ, khoá dự án | Sprint 4 (9/12) |
| [SL2 #139](https://github.com/padoruqm/SE2026-T14/issues/139) | Tải thư mục tile và bản đồ footprint | Sprint 4 (9/12) |
| [SL3 #140](https://github.com/padoruqm/SE2026-T14/issues/140) | Site từ bản đồ: hình chữ nhật, công thức, tạo site, lọc class | Sprint 5 (18/12) |
| [SL4 #141](https://github.com/padoruqm/SE2026-T14/issues/141) | Trình sửa 3D: tab theo site, camera, EDL, hotkey, scalar, box section, đa giác | Sprint 5 (18/12) |
| [SL5 #142](https://github.com/padoruqm/SE2026-T14/issues/142) | Xuất bản và trang bản xuất | Sprint 5 (18/12) |
| [SL6 #143](https://github.com/padoruqm/SE2026-T14/issues/143) | Annotation và annotation viewer, KML | Sprint 5 (18/12) |
| [SL7 #144](https://github.com/padoruqm/SE2026-T14/issues/144) | Cổng chất lượng: CI chạy test, hồi quy, smoke test | v1.0-demo (22/12) |
| [SL8 #145](https://github.com/padoruqm/SE2026-T14/issues/145) | Bằng chứng cho môn học và sẵn sàng demo | v1.0-demo (22/12) |

## Checkpoint

| Mốc | Ngày | Nội dung |
|---|---|---|
| CP0 | Thứ Tư 2/12 | Họp nhóm: chốt phạm vi, giao việc, cổng CI |
| CP1 | Thứ Tư 9/12 | Nền tảng: đăng nhập, dự án, tải tile, bản đồ footprint |
| CP2 | Thứ Tư 16/12 | Quy trình lõi chạy đầu-cuối (bản đồ, site, 3D, xuất, tải) |
| CP3 | Thứ Sáu 18/12 | Chốt tính năng; từ đây chỉ sửa lỗi |
| CP4 | Thứ Ba 22/12 | Sẵn sàng demo, diễn tập lần 1 |
| CP5 | Thứ Năm 24/12 | Diễn tập cuối có hỏi đáp bảo vệ |
| Hạn chót | Chủ nhật 27/12 | |

## Quy tắc làm việc

- Mỗi thay đổi có một issue; PR ghi `Closes #N`, nhánh `type/issue#-slug`, vào `dev`.
- Commit theo `type(scope): subject`; thay đổi giao diện kèm ảnh chụp.
- **PR cần một người khác duyệt** (ruleset "dev: PR + 1 approval"), mục tiêu duyệt trong vòng 24 giờ.
- Issue viết sẵn bối cảnh (file cần đọc, cách kiểm thử) để giao cho agent làm độc lập.
