# Kịch bản demo Point Cloud Explorer

Kịch bản dự kiến 13–15 phút, theo luồng đang có trên `dev`. Demo cần đăng nhập; ứng dụng chạy cục bộ bằng Docker Compose. Không khẳng định thời gian xử lý hay hiệu năng trước khi đo trên đúng máy và bộ tile sẽ trình bày.

## Mục tiêu và dữ liệu

| Mục | Giá trị chuẩn bị trước buổi demo |
|---|---|
| Project NSW | `DEMO-NSW-22-12` — ID đổi theo từng stack; lượt diễn tập 20/12 (xem nhật ký bên dưới) tạo trên stack thử, không dùng lại cho buổi demo |
| Tile NSW | `Sydney201304-LID1-C3-AHD_3386238_56_0002_0002.laz` (NSW Spatial Services, Sydney 04/2013), EPSG:28356 (GDA94 / MGA 56), 4.208.208 điểm, 12.524.061 byte (11,9 MiB), diện tích 4,00 km². Đã kiểm tra trên stack thật ngày 20/12. |
| Site NSW | `Demo site NSW`, khoảng 40% × 40% của tile ở góc tây nam. Ước lượng 696.193 điểm (`ok`); Build `ready` với 738.030 điểm. |
| Export NSW | LAZ 2.110.886 byte và LAS 25.093.446 byte, cùng 738.030 điểm; tải về và export viewer chỉ đọc đều mở được. |
| Project Auckland | `DEMO-AUCKLAND-22-12` — project riêng nếu CRS khác NSW |
| Tile Auckland | **Chưa có**: thư mục dữ liệu của nhóm (20/12) chỉ có tile NSW ở trên. Điền tên file, CRS, số điểm và kích thước sau khi có tile thật. |
| Site/Export Auckland | Ghi tên, ID và trạng thái sau khi chạy thử |
| Dữ liệu dự phòng | LAS tổng hợp tạo bằng `python3 scripts/generate-sample-las.py --grid 120 --output data/sample/demo.las` (14.400 điểm, EPSG:32648, lớp 2/5/6). Chỉ dùng để kiểm tra luồng và nút dự phòng, không thay cho kiểm thử NSW/Auckland. |

Hai tile có CRS khác nhau phải được kiểm tra trong các project riêng; không ghép chúng vào cùng một project. Không dùng tên file hoặc ID giả làm bằng chứng đã thử dữ liệu thật.

Trước ngày demo, bổ sung các ô còn thiếu bằng kết quả chạy thật. Nếu dữ liệu, thiết bị hoặc liên kết video/ảnh chưa có, báo rõ cho người trình bày thay vì tuyên bố đã kiểm tra.

## Phân công trong buổi demo

Đây là phân công phần trình bày cho buổi demo, không phải phân công trách nhiệm cố định của nhóm.

| Người | Phần trình bày |
|---|---|
| Duy | Chào mở đầu, nêu mục tiêu; trả lời câu hỏi về frontend/backend, tài khoản, vai trò và trang Admin. |
| Quang | Điều khiển bản đồ, xem footprint và tile; trình bày viewer 3D, camera, màu, class, đo và giới hạn WebGL. |
| Phúc | Điều khiển tạo site, Build, recipe, export, tải file; trả lời câu hỏi về PDAL, PotreeConverter, MinIO, giới hạn vận hành và sao lưu. |
| Cả ba | Diễn tập một lượt; người phụ trách câu trả lời mời người phù hợp bổ sung, không suy đoán khi chưa xác minh. |

## Chuẩn bị trước demo

### Dữ liệu và thao tác

- [ ] Chọn hai tile thật, một ở NSW và một ở Auckland; ghi nguồn nội bộ, tên file, CRS, kích thước và số điểm. Không đưa dữ liệu point cloud lớn vào Git.
- [ ] Kiểm tra header/footprint bằng luồng **Inspect** trước khi upload; lưu ảnh kết quả.
- [ ] Dùng project riêng khi CRS khác nhau. Tạo site, chạy Build, thử mở trang 3D và tạo một export cho từng tile.
- [ ] Xác nhận footprint hiển thị; viewer đổi point size/màu; ẩn/hiện class; đo, cắt, lọc và annotation hoạt động đúng với project/site đã chọn.
- [ ] Tải export LAS/LAZ xuống, kiểm tra file có thể mở bằng công cụ đọc LAS/LAZ sẵn có và mở trang export viewer chỉ đọc.
- [ ] Ghi project/site/export ID, thời gian Build/export, trình duyệt và kết quả. Chỉ đưa số liệu đo trên máy nhóm vào phần ghi chép.
- [ ] Chuẩn bị một project/site đã Build và export đã sẵn sàng làm đường lui. Không dùng sản phẩm mẫu để thay cho việc kiểm tra tile thật.

### Máy chính và laptop dự phòng

- [ ] Máy chính: Docker Engine/Desktop và Docker Compose plugin đang chạy; trình duyệt desktop hỗ trợ WebGL; ổ đĩa còn đủ chỗ.
- [ ] Laptop dự phòng Ubuntu: Docker Engine và plugin Compose đã cài; đồng bộ commit demo, `.env`, image Docker và dữ liệu trước khi rời mạng.
- [ ] Đổi `MINIO_ROOT_PASSWORD`, `APP_ADMIN_PASSWORD` và mật khẩu tài khoản demo trong `.env`; không ghi các giá trị này vào tài liệu, video, ảnh hoặc chat.
- [ ] Khi còn mạng, chạy `docker compose up --build -d` để tải và build image, gồm backend, frontend, Potree và MinIO. Sau đó kiểm tra `docker compose ps` và `./scripts/smoke-test.sh`.
- [ ] Tắt mạng ngoài và thử lại `docker compose up -d`, đăng nhập, health, tile, site Build, 3D, export và Admin. Bản đồ không có ảnh nền Internet; footprint và các lớp ứng dụng vẫn cần kiểm tra.
- [ ] Ghi máy, phiên bản Ubuntu, Docker/Compose, trình duyệt, ngày kiểm tra và kết quả. Không ghi secret.
- [ ] Quay video ngắn theo đúng thứ tự demo; mở lại video để kiểm tra hình/âm thanh. Lưu ở nơi cả nhóm có quyền truy cập, rồi điền liên kết bên dưới.
- [ ] Chụp ảnh fallback: trang chủ/bản đồ, footprint NSW, footprint Auckland, viewer NSW, viewer Auckland, màu và lọc class, site, export, Admin. Lưu ở thư mục nhóm, không commit ảnh sinh tự động hoặc dữ liệu lớn.

### Chạy dự phòng offline trên Ubuntu

Thực hiện khi máy còn mạng; sau khi hoàn tất, kiểm tra lại với Wi-Fi/Ethernet ngoài đã tắt.

1. Cài Docker Engine và plugin Compose theo hướng dẫn phù hợp với bản Ubuntu. Đảm bảo người chạy có quyền dùng Docker.
2. Clone repository và chuyển tới commit `dev` đã chốt cho demo. Nếu máy không có mạng, chuyển source và dữ liệu qua phương tiện nội bộ đã được nhóm duyệt.
3. Tạo `.env` từ `.env.example`; đổi các secret demo trước lần khởi động đầu. Không đưa `.env` vào Git hoặc ảnh chụp.
4. Khi còn mạng, chạy `docker compose up --build -d`; chờ các dịch vụ healthy để cache đủ image và assets.
5. Đưa tile thật đã kiểm tra vào máy theo quy trình nội bộ. Không đặt tile vào Git. Nếu chưa có tile thật, sinh fixture tổng hợp bằng lệnh ở phần **Dữ liệu**.
6. Chạy `./scripts/smoke-test.sh`; xác nhận đăng nhập, tạo project tạm, upload fixture, tạo site, Build, đọc file 3D, export/tải xuống và dọn dữ liệu smoke test.
7. Tắt mạng ngoài, chạy `docker compose up -d` (không `--build`), rồi kiểm tra frontend, `/health`, đăng nhập, tile, footprint, site Build, viewer, màu/class, export, export viewer và Admin.
8. Ghi OS, máy, Docker/Compose, trình duyệt, ngày và kết quả; lưu kèm checklist nhưng không ghi secret.

Nếu cần kiểm tra API health trực tiếp trên máy chủ: `http://localhost:8000/health`. Giao diện mở tại `http://localhost:5173`. Trong Compose, backend và MinIO chỉ mở cổng trực tiếp trên loopback; máy khác nên truy cập giao diện qua mạng riêng đã cấu hình.

## Thứ tự demo (13–15 phút)

Mở sẵn màn hình đăng nhập và tắt thông báo hệ thống. Trình bày một project đã chuẩn bị; nếu cần thể hiện thao tác tạo project/upload/build trực tiếp, dùng một project dự phòng và chuyển sang project/site đã sẵn sàng khi thời gian xử lý vượt kế hoạch.

| Mốc | Thời lượng | Người | Thao tác và điều cần nói |
|---|---:|---|---|
| 0:00 | 0:45 | Duy | Giới thiệu Point Cloud Explorer: xem và xử lý point cloud LAS/LAZ trong trình duyệt; nêu hôm nay sẽ đi từ bản đồ tới export. |
| 0:45 | 0:45 | Duy | Mở trang chủ `/`, đăng nhập bằng tài khoản demo đã đổi mật khẩu. Nêu quyền editor/viewer khác nhau; không chiếu mật khẩu. |
| 1:30 | 1:00 | Quang | Trên bản đồ, xem danh sách project và footprint. Tạo project `DEMO-NSW-22-12` nếu chưa có; chọn project NSW. |
| 2:30 | 1:15 | Quang | Mở **Inspect**, chọn tile NSW, xem header/CRS/footprint và xác nhận trước upload. Upload tile; mở phần Auckland trong project riêng nếu CRS khác. Nêu file nào đang trình bày. |
| 3:45 | 1:00 | Phúc | Trên map, vẽ polygon site bên trong footprint, đặt tên `Demo site NSW`, lưu. Chỉ ra site nằm trên tile tương ứng. |
| 4:45 | 1:15 | Phúc | Bấm **Build**. Trong lúc chờ, nói ngắn gọn Build cắt tile theo polygon, áp recipe, tạo dữ liệu viewer. Nếu job chưa hoàn tất đúng nhịp, chuyển sang site `ready` đã chuẩn bị. |
| 6:00 | 3:00 | Quang | Mở trang 3D site. Xoay/pan/zoom và reset camera; đổi point size và màu (RGB/elevation/intensity nếu tile có thuộc tính); ẩn/hiện class; đo khoảng cách; thử box/polygon cut và class filter. Nêu rõ thay đổi hiển thị khác với recipe áp dụng khi Build. |
| 9:00 | 0:45 | Quang | Thêm hoặc mở annotation trong 3D; nếu đã tạo trước, mở danh sách và chỉ ra nội dung/vị trí. Không mất thời gian gõ ghi chú dài. |
| 9:45 | 1:30 | Phúc | Tạo export LAS hoặc LAZ từ site đã Build. Chờ trạng thái sẵn sàng; nếu chưa xong theo kế hoạch, mở export đã tạo trước đó. |
| 11:15 | 0:45 | Phúc | Tải file export; mở route export viewer chỉ đọc, chỉ ra thông tin metadata và point cloud. |
| 12:00 | 0:45 | Duy | Mở `/admin` nếu đang dùng tài khoản admin; chỉ xem giới hạn/tài khoản/nhật ký phù hợp. Không tạo, vô hiệu hoá hoặc giả danh người dùng ngoài kịch bản đã duyệt. |
| 12:45 | 0:45 | Quang | Trở lại bản đồ, mở footprint Auckland và site/export đã chuẩn bị; xác nhận đây là bộ dữ liệu riêng nếu CRS khác NSW. |
| 13:30 | 1:00 | Duy điều phối | Kết luận và nhận câu hỏi. Duy trả lời phiên/role/Admin; Quang viewer/WebGL; Phúc xử lý, storage và backup. |

Nếu hội đồng chỉ dành 10 phút, bỏ thao tác tạo mới và mở project/site/export đã chuẩn bị, nhưng vẫn trình bày đủ tile, viewer, recipe, export và giới hạn. Không bỏ bước kiểm thử trước buổi demo.

## Plan A, Plan B và xử lý lỗi

| Tình huống | Plan A | Plan B |
|---|---|---|
| Máy chính hoạt động | Demo trực tiếp bằng project và tile đã kiểm tra; chuyển project/site đã sẵn sàng nếu một job chậm. | Chuyển sang laptop Ubuntu đã thử offline. |
| Mất mạng ngoài | Tiếp tục qua `localhost`; ảnh nền OSM/Esri có thể không tải nhưng footprint và ứng dụng vẫn dùng được. | Dùng laptop offline đã cache image và assets; không phụ thuộc Internet. |
| Docker không chạy trên máy chính | Không cài/nâng cấp gấp trong buổi demo; chuyển sang laptop dự phòng. | Phát video đã quay; dùng ảnh để giải thích và trả lời câu hỏi. |
| Tile thiếu hoặc upload/Inspect lỗi | Dùng tile thật còn lại nếu đã được kiểm tra và có CRS tương thích với project. | Dùng fixture LAS tổng hợp để chứng minh UI/luồng cơ bản; nói rõ đây không phải tile NSW/Auckland. Sau đó trình bày ảnh/video đã ghi từ tile thật nếu có. |
| Build hoặc export chưa xong | Chờ trong giới hạn thời gian đã diễn tập, nêu trạng thái job. | Mở site/export `ready` tạo trước; không tuyên bố job vừa chạy đã thành công. |
| Viewer trắng hoặc WebGL lỗi | Thử trình duyệt đã kiểm tra, bật hardware acceleration nếu cấu hình cho phép, tải lại trang. | Mở video/ảnh viewer tương ứng; không tiếp tục bấm ngẫu nhiên trên máy. |
| Admin không truy cập được | Xác nhận đã đăng nhập bằng tài khoản admin demo được chuẩn bị. | Bỏ phần Admin, dùng ảnh đã chụp; không bật `APP_AUTH_DISABLED` trong demo. |
| Không có thiết bị dự phòng | Giữ máy chính ổn định, mở trước video và tài liệu cục bộ. | Phát video/ảnh từ ổ cục bộ; không phụ thuộc liên kết Internet. |

## Video, ảnh và nhật ký chạy thử

- Video dự phòng: **chưa được quay/đưa lên nơi dùng chung** — điền liên kết nội bộ sau khi hoàn tất.
- Ảnh dự phòng: 12 ảnh chụp ngày 20/12 từ lượt diễn tập bên dưới (bản đồ NSW, site 3D theo lớp và theo độ cao, export viewer theo lớp, Admin tài khoản và Assets; mỗi ảnh có thêm bản chụp khi chặn mạng ngoài). Ảnh đang ở máy của Quang, chưa đưa lên thư mục nhóm: **điền liên kết sau khi chia sẻ**.
- Máy chính: đã ghi ở nhật ký 20/12 bên dưới (MacBook M1 Pro của Quang).
- Mất mạng ngoài: mới giả lập trong trình duyệt trên máy Mac (chặn mọi request không tới `127.0.0.1`). **Chưa tắt mạng thật và chưa chạy trên laptop Ubuntu.**
- Chuyển sang laptop Ubuntu trong dưới một phút: **chưa diễn tập**.
- NSW: đã kiểm tra trực tiếp (bảng Dữ liệu). Auckland: chưa có tile.

### Nhật ký diễn tập 20/12/2026 (máy Mac của Quang)

```text
Ngày, giờ: 20/12/2026, khoảng 15:10–15:25 (giờ Việt Nam)
Người tham gia: Quang
Commit: fca1f81 (dev), clone sạch từ GitHub
Máy / OS / Docker Engine / Compose: MacBook Pro Apple M1 Pro, 16 GB RAM, macOS 14.7.1 / Docker 29.6.2 / Compose 5.3.1
  Backend là image linux/amd64 chạy giả lập trên Apple Silicon.
Trình duyệt và phiên bản: Chromium 131.0.6778.33 (Playwright), GPU qua ANGLE Metal
Project, tile, CRS, kích thước, số điểm: DEMO-NSW-22-12; tile NSW ở bảng Dữ liệu
Site và trạng thái Build: Demo site NSW, ready, 738.030 điểm
Export, định dạng, trạng thái tải: LAZ 2,1 MB và LAS 25,1 MB, cùng 738.030 điểm; tải về được
Kết quả màu / class / đo / cut / filter / annotation: màu theo lớp và theo độ cao (Topo) hiển thị đúng; đo, cut, filter, annotation không thao tác trong lượt này
Thời gian từng phần (đo bằng script gọi API, không gồm thao tác tay):
  docker compose up --build -d: 16 giây (image đã có cache; lần build đầu lâu hơn nhiều)
  ./scripts/smoke-test.sh: qua tất cả bước
  upload tile 11,9 MiB: 0,3 giây
  Build site: 5,3 giây
  Export LAZ: 1,1 giây; export LAS: 2,1 giây; tải về: 0,1–0,2 giây
  Chuẩn bị export viewer: 3,1 giây
  Mở trang site 3D tới khi có canvas: khoảng 0,4 giây
Ảnh/video và vị trí nhóm: 12 ảnh ở máy Quang, chưa chia sẻ; chưa có video
Lỗi, bước dùng dự phòng: không có lỗi. Chặn mạng ngoài trong trình duyệt: 67 request bị chặn (ảnh nền bản đồ), không có lỗi trang; footprint, site, viewer 3D, export viewer và Admin vẫn dùng được, bản đồ không có ảnh nền.
```

Các số trên chỉ đúng cho máy và tile này; không dùng chúng để hứa thời gian trên laptop Ubuntu hay với bộ nhiều tile.

Mỗi lượt diễn tập ghi thêm:

```text
Ngày, giờ:
Người tham gia:
Commit:
Máy / OS / Docker Engine / Compose:
Trình duyệt và phiên bản:
Project, tile, CRS, kích thước, số điểm:
Site và trạng thái Build:
Export, định dạng, trạng thái tải:
Kết quả màu / class / đo / cut / filter / annotation:
Thời gian từng phần (đo thực tế):
Ảnh/video và vị trí nhóm:
Lỗi, bước dùng dự phòng:
```
