# Changelog

Các thay đổi đáng chú ý. Phiên bản theo [semantic versioning](https://semver.org); migration cơ sở dữ liệu được liệt kê vì chúng tự chạy khi khởi động và không thể hoàn tác nếu không có bản sao lưu.

## 1.0.0 (2026-12-19)

Bản phát hành đầu tiên.

### Tính năng

- **Bản đồ chính** (`/`): mọi project trên một bản đồ OpenStreetMap hoặc ảnh vệ tinh Esri, xoay được (Shift + lăn chuột, hai ngón tay, la bàn), footprint tile kèm mã, survey (layer) suy ra từ tile kèm đánh dấu CRS, site theo trạng thái, annotation, phạm vi export, màu và thứ tự project, tìm kiếm trên mọi đối tượng, đối tượng đang xem nằm trong URL để nút Back và link hoạt động.
- **Project và tile:** tạo, đổi tên, đổi màu, sắp xếp, ghi chú, xoá; đọc header LAS/LAZ của cả thư mục trước khi upload (CRS, phạm vi, chồng lấn); upload có tiến độ từng file và giới hạn; xoá tile (site build từ tile đó chuyển sang cần build lại).
- **Site:** vẽ hình chữ nhật, tạo từ các tile đã chọn hoặc từ toạ độ; đổi tên, ghi chú, xoá; ước lượng kích thước có ngưỡng cảnh báo và ngưỡng chặn; recipe không phá huỷ dữ liệu gốc (lọc lớp kèm cờ overlap, hộp cắt, cắt polygon) do PDAL áp khi Build; trạng thái empty, building, ready, stale, failed (kèm "interrupted" sau khi khởi động lại).
- **Xem site trong 3D** (`/projects/:id/sites/:siteId`, Potree 1.8.2): camera orbit và fly, phối cảnh và trực giao, góc nhìn có sẵn và zoom vừa phạm vi, nhấp đúp để bay tới một điểm; tô màu theo RGB, độ cao (mười dải màu), cường độ hoặc phân loại; khoảng độ cao; eye-dome lighting; cỡ điểm và point budget từ 100 nghìn tới 8 triệu; năm kiểu nền; ẩn hiện lớp kèm chú giải; xem trước ngay kết quả cắt và lọc; hộp bao site; panel FPS và bộ nhớ; phím tắt cho hầu hết thao tác, bảng phím tắt và nhãn phản hồi.
- **Đo và ghi chú:** đo khoảng cách và diện tích trong 3D (ngang, 3D, chênh cao, độ dốc từng đoạn) lưu thành annotation; annotation điểm chọn trong 3D kèm độ cao, hiện cả trên bản đồ; ẩn hiện annotation và tên.
- **Xuất annotation:** KML 2.2 với độ cao tuyệt đối khi biết độ cao (điểm kéo xuống mặt đất) và CSV có WKT theo CRS của annotation; file tên `pce_<project>_annotations`.
- **Export:** bản chụp LAZ hoặc LAS kèm ghi chú, danh sách mọi export, tải từng file có hỗ trợ Range, ZIP nhiều file, xoá từ một dòng, export orphan (site hoặc project đã xoá) được giữ và đánh dấu, viewer export chỉ đọc (`/exports/:id`) chuyển đổi ở lần mở đầu tiên.
- **Tài khoản và làm việc nhóm:** vai trò viewer, editor và một admin; mỗi tài khoản một phiên; khoá chỉnh sửa cho từng project lấy bằng Edit (trước đó công cụ hiện ở trạng thái tắt kèm lý do); presence; tự đổi mật khẩu; giới hạn số lần đăng nhập sai.
- **Quản trị** (`/admin`): tài khoản (tạo, vai trò, mật khẩu, vô hiệu hoá, xoá, kết thúc phiên), hành động thay người dùng với mọi thay đổi ghi dưới tên admin, tải máy chủ, bộ nhớ, đĩa, job và dung lượng từng project, mọi file đã lưu kèm kích thước (đánh dấu file không gắn với bản ghi nào hoặc bị mất), nhật ký mọi thao tác ghi với tên hành động rõ ràng.
- Hộp **Limits** trên thanh ứng dụng: cỡ upload, ngưỡng kích thước site, thời gian tối đa mỗi bước, hàng đợi job, dung lượng đĩa trống, điều xảy ra khi khởi động lại.
- **Nhận diện:** logo Point Cloud Explorer (chín chấm, từ xanh nhạt tới xanh đậm), favicon và web app manifest.

### Vận hành

- Docker Compose: nginx (ứng dụng tĩnh, proxy `/api`, security header, gzip, cache asset), FastAPI (một tiến trình, API chỉ trên 127.0.0.1), MinIO (bản build Chainguard pin theo digest, console trên 127.0.0.1:9101).
- Lưu trữ trong bucket MinIO (`APP_STORAGE=s3`, mặc định của compose) với cache cục bộ cho tile và upload để PDAL và PotreeConverter dùng, hoặc chỉ trên đĩa (`local`); `python -m app.storage.migrate` chuyển kho trên đĩa vào bucket.
- Giới hạn tải công việc: kích thước site (cảnh báo 50 triệu, từ chối 150 triệu điểm), timeout mỗi bước (10 phút), mỗi lúc một job, dự trữ đĩa trống (5 GB), giới hạn bộ nhớ và CPU của container.
- Khi khởi động, dọn thư mục làm việc và file dở dang của tiến trình đã dừng; build đang chạy được đánh dấu interrupted.
- `scripts/backup.sh`, `scripts/restore.sh`, `scripts/smoke-test.sh`.
- CI: commit message, lint và test backend (có MinIO), lint frontend, format, kiểm tra client sinh từ OpenAPI, type check, unit test, build và Playwright, build Docker image.

### Migration cơ sở dữ liệu

`0001` nền tảng (users, sessions, projects, locks) · `0002` tiles · `0003` sites · `0004` exports · `0005` annotations · `0006` hình học annotation (đường, polygon, số đo) · `0007` phạm vi export · `0008` giao diện project (màu, thứ tự) · `0009` ghi chú và presence · `0010` tài khoản admin, hành động thay người dùng, nhật ký · `0011` tên hành động trong nhật ký rõ hơn · `0012` chỉ một tài khoản admin.

### Ghi chú cho người vận hành

- Lần khởi động đầu tạo tài khoản `admin` với `APP_ADMIN_PASSWORD` (mặc định `admin`); hãy đổi mật khẩu này.
- Compose tạo thêm hai tài khoản demo `editor` và `viewer` từ `APP_USERS`; đổi hoặc bỏ trước khi dùng ngoài máy cá nhân.
- Đặt `MINIO_ROOT_PASSWORD` trong `.env` trước lần khởi động đầu tiên.
- MinIO không còn phát hành image chính thức; xem [Vận hành](docs/OPERATIONS.md#minio).
