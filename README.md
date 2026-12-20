# Point Cloud Explorer

Ứng dụng web tự host cho một nhóm khảo sát nhỏ xử lý dữ liệu LiDAR theo từng site ngay trên trình duyệt. Upload thư mục tile LAS/LAZ, xem footprint trên bản đồ, khoanh site, kiểm tra và làm sạch từng site trong 3D, rồi xuất site thành file LAZ hoặc LAS mới để đồng nghiệp xem và tải về.

Point Cloud Explorer nằm giữa CloudCompare và một viewer Potree đơn thuần: không cố làm phần mềm chỉnh sửa trên máy tính, mà đưa phần việc xử lý nhanh (xem, cắt, lọc theo lớp, đo, ghi chú, xuất) tới cả nhóm, với toàn bộ dữ liệu hiện trên một bản đồ mà không phải tải tile nào.

```
Đăng nhập → bản đồ mọi project → project mới: upload một thư mục tile
  → footprint và survey trên bản đồ → vẽ site (hoặc chọn tile, hoặc nhập toạ độ)
  → xem site trong 3D: camera, màu, lớp, đo, ghi chú, hộp cắt, polygon, lọc lớp
  → Build (PDAL + PotreeConverter) → Export LAZ/LAS → danh sách export, viewer export chỉ đọc
Ngoài ra: annotation trên bản đồ và trong 3D, xuất KML/CSV; trang admin quản lý tài khoản và máy chủ
```

![Bản đồ chính: tile của một project trên ảnh vệ tinh Esri, hai site và panel project](docs/images/map.jpg)

| Site trong 3D, tô màu theo độ cao với dải Topo | Viewer export chỉ đọc, tô màu theo lớp |
|---|---|
| ![Site trong 3D](docs/images/site-3d-topo.jpg) | ![Viewer export](docs/images/export-viewer.jpg) |

Ảnh chụp dùng tile LiDAR Sydney 2013 của NSW Spatial Services (ELVIS, CC BY 4.0).

## Tính năng

- **Bản đồ chính.** Mọi project trên một bản đồ (OpenStreetMap hoặc ảnh vệ tinh Esri, xoay được): footprint tile kèm mã tile, survey tự tách, site theo trạng thái, annotation, phạm vi export. Tìm kiếm trên project, site, tile, annotation và export; mỗi đối tượng đang xem đều có link riêng.
- **Upload có xem trước.** Đọc header của cả thư mục ngay trong trình duyệt (CRS, phạm vi, survey, chồng lấn giữa các file) trước khi upload.
- **Site.** Vẽ hình chữ nhật (xoay theo bản đồ), tạo từ các tile đã chọn, hoặc nhập toạ độ. Mỗi site giữ một recipe không phá huỷ dữ liệu gốc (lọc lớp, hộp cắt, cắt polygon), PDAL áp recipe khi Build; ước lượng kích thước cảnh báo trước khi build quá lớn.
- **Xem 3D (Potree).** Camera orbit và fly, phối cảnh hoặc trực giao, các góc nhìn có sẵn; tô màu theo RGB, độ cao (mười dải màu: Viridis, Inferno, Turbo, Topo, ...), cường độ hoặc phân loại; eye-dome lighting; point budget từ 100 nghìn tới 8 triệu điểm; ẩn hiện lớp; xem trước ngay kết quả cắt và lọc; đo khoảng cách và diện tích; annotation có độ cao đã chọn; phím tắt cho gần như mọi thao tác, kèm nhãn phản hồi.
- **Export.** Bản chụp LAZ hoặc LAS của site, vẫn giữ khi site hoặc project bị xoá (đánh dấu orphan), tải từng file hoặc gộp ZIP, xem 3D chỉ đọc.
- **Annotation.** Điểm, đường và vùng kèm số đo, trên bản đồ và trong 3D, xuất KML (đúng độ cao cho Google Earth) và CSV có WKT.
- **Làm việc nhóm.** Vai trò (viewer, editor, một admin), khoá chỉnh sửa cho từng project lấy bằng nút Edit, presence (ai đang online và ở đâu), ghi chú trên project và site.
- **Quản trị.** Tài khoản, hành động thay người dùng (có ghi log), tải và dung lượng máy chủ, mọi file đã lưu kèm kích thước, và nhật ký mọi thay đổi.
- **Vận hành.** Docker Compose với nginx, FastAPI, SQLite và kho MinIO (S3); giới hạn tải công việc, sao lưu và khôi phục, smoke test, CI.

## Bắt đầu nhanh

Cần Docker có Compose plugin. Image backend là `linux/amd64` (PotreeConverter chỉ có bản x86-64); trên Apple Silicon Docker giả lập nên build và xử lý chậm hơn.

```bash
git clone https://github.com/padoruqm/SE2026-T14.git && cd SE2026-T14
cp .env.example .env        # đặt APP_ADMIN_PASSWORD và MINIO_ROOT_PASSWORD
docker compose up --build -d
```

Mở `http://localhost:5173`, đăng nhập bằng `admin` và tạo tài khoản cho nhóm ở trang Admin. Compose còn tạo sẵn hai tài khoản demo `editor` / `editor-demo` và `viewer` / `viewer-demo` (`APP_USERS`); đổi hoặc bỏ chúng trước khi dùng ngoài máy cá nhân. Mỗi tài khoản chỉ có một phiên: đăng nhập ở thiết bị khác sẽ kết thúc phiên trước.

## Tài liệu

| Tài liệu | Dành cho |
|---|---|
| [Hướng dẫn sử dụng](docs/USER-GUIDE.md) | Dùng ứng dụng: bản đồ, project, site, công cụ 3D, export, annotation, phím tắt, admin |
| [Vận hành](docs/OPERATIONS.md) | Triển khai, cấu hình, MinIO, sao lưu và khôi phục, nâng cấp, giới hạn |
| [Kiến trúc](docs/ARCHITECTURE.md) | Thành phần, mô hình dữ liệu, build, lưu trữ, job, tổng quan API |
| [Phát triển](docs/DEVELOPMENT.md) | Cài đặt local, test, quy ước, CI, phát hành |
| [Hiệu năng](docs/performance.md), [Benchmark](docs/benchmarks.md), [Worker](docs/workers.md) | Thời gian tải, tốc độ khung hình và bộ nhớ đo được; giao thức worker của Potree |
| [Kịch bản demo](docs/DEMO.md), [Câu hỏi bảo vệ](docs/QA.md) | Chuẩn bị và trình bày buổi demo |
| [Changelog](CHANGELOG.md) | Các bản phát hành |

Hợp đồng API là [`openapi/openapi.yaml`](openapi/openapi.yaml).

## Công nghệ

Vue 3, TypeScript và Vite; Leaflet với leaflet-rotate cho bản đồ; Potree 1.8.2 và three.js cho 3D. Python 3.12 và FastAPI; SQLite; PDAL 2.10 và PotreeConverter 2.1.1; pyproj; MinIO qua S3 API. nginx phục vụ ứng dụng và chuyển tiếp `/api`.

Không commit file point cloud; giữ dữ liệu thật ngoài repository.
