# Vận hành

Cách triển khai, cấu hình, sao lưu và bảo trì một máy chủ Point Cloud Explorer.

## Yêu cầu

- Linux x86-64 có Docker Engine và plugin Compose. PotreeConverter chỉ có bản x86-64; trên Apple Silicon Docker giả lập (chạy được, chậm hơn).
- Ổ đĩa: tile đã upload cộng các site đã build và export, gấp đôi khi dùng MinIO (bucket và bản cache tile trên volume của backend, giới hạn bởi `APP_CACHE_MAX_GB`). Luôn để trống ít nhất `APP_MIN_FREE_GB` (5 GB), nếu không upload và job bị từ chối.
- Bộ nhớ: từ 16 GB là thoải mái. Container backend mặc định bị chặn ở 12 GB và 8 CPU, MinIO ở 2 GB.
- Trình duyệt cần WebGL (trình duyệt desktop mới hoặc Chrome trên Android) và truy cập được ảnh nền bản đồ của OpenStreetMap và Esri trên internet (xem mục [Chạy không có internet](#chạy-không-có-internet)).

## Khởi động lần đầu

```bash
git clone <repository> && cd SE2026-T14
cp .env.example .env            # rồi đặt ít nhất mật khẩu MinIO bên dưới
docker compose up --build -d    # lần build đầu tải PDAL, PotreeConverter và Potree (vài phút)
```

Trong `.env`, đặt trước lần khởi động đầu:

| Biến | Vì sao |
|---|---|
| `MINIO_ROOT_PASSWORD` | Mật khẩu root của MinIO, cũng là secret S3 của backend (mặc định `pce-minio-dev`, ít nhất 8 ký tự). Đừng đổi sau khi bucket đã có dữ liệu nếu không đổi cả trong MinIO. |
| `APP_USERS` | Tài khoản tạo khi khởi động, `tên:vai trò:mật khẩu,...` (vai trò `editor`, `viewer`). Mặc định có `editor` / `editor-demo` và `viewer` / `viewer-demo`: **đổi hoặc xoá trước khi cho người khác truy cập**. |

Mở `http://<máy chủ>:5173` và đăng nhập. Mỗi tài khoản chỉ có một phiên tại một thời điểm: đăng nhập ở thiết bị khác thì phiên cũ kết thúc. API chỉ mở ở `127.0.0.1:8000` (cho script chạy trên máy chủ); trình duyệt gọi API qua nginx ở `/api` trên cổng giao diện.

Kiểm tra stack:

```bash
docker compose ps                    # backend và frontend "healthy", minio "Up"
./scripts/smoke-test.sh              # kiểm tra đầu cuối qua nginx (xem bên dưới)
```

## Truy cập qua mạng

Ứng dụng dành cho mạng riêng: không có HTTPS và cookie phiên không có cờ `Secure`. Chạy trong LAN hoặc VPN như Tailscale (tailnet), không chạy trên internet công cộng.

| Cổng | Gắn vào | Là gì |
|---|---|---|
| `FRONTEND_PORT` (5173) | mọi giao diện mạng | Ứng dụng (nginx: giao diện tĩnh, `/api`, `/health`) |
| `BACKEND_PORT` (8000) | 127.0.0.1 | API trực tiếp (script, smoke test) |
| `MINIO_CONSOLE_PORT` (9101) | 127.0.0.1 | Trang quản trị MinIO (duyệt object) |

Cổng S3 của MinIO (9000) không được mở ra ngoài: chỉ backend truy cập, trong mạng compose. Muốn giới hạn cổng giao diện vào một địa chỉ, đặt `FRONTEND_PORT=<địa chỉ>:5173`, ví dụ địa chỉ Tailscale của máy. Nếu máy có tường lửa, chỉ cho phép cổng giao diện trên interface VPN, ví dụ `sudo ufw allow in on tailscale0 to any port 5173 proto tcp`.

## Cấu hình

Compose đọc `.env` ở thư mục gốc repo. Biến không có trong các bảng dưới đây thì không được đọc.

### Tài khoản và phiên

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `APP_USERS` | `editor`, `viewer` demo | Tài khoản tạo khi khởi động, `tên:vai trò:mật khẩu,...`. Tài khoản đã có thì giữ nguyên |
| `APP_SESSION_TTL_SECONDS` | 43200 (12 giờ) | Thời hạn phiên |
| `APP_LOCK_TTL_SECONDS` | 600 | Khoá chỉnh sửa của dự án hết hạn sau chừng này kể từ nhịp (heartbeat) cuối; ứng dụng gửi một nhịp mỗi phút |
| `APP_AUTH_DISABLED` | 0 | `1` coi mọi request là editor `dev`. Chỉ dùng khi phát triển và test |

### Lưu trữ

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `APP_STORAGE` | `s3` trong compose, `local` ngoài compose | `s3`: file nằm trong bucket MinIO, volume của backend chỉ cache tile và upload. `local`: file chỉ nằm trên volume của backend |
| `APP_S3_BUCKET` | `pce` | Tên bucket (tự tạo khi khởi động) |
| `APP_CACHE_MAX_GB` | 20 | Bản sao cục bộ của tile và upload giữ để xử lý; bản cũ hơn bị xoá và tải lại khi cần |
| `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD` | `pce`, `pce-minio-dev` | Tài khoản root của MinIO, backend dùng làm khoá S3 |
| `APP_S3_ENDPOINT`, `APP_S3_ACCESS_KEY`, `APP_S3_SECRET_KEY`, `APP_S3_REGION` | compose tự đặt | Chỉ khi chạy backend ngoài compose với một máy chủ S3 |
| `APP_STORAGE_ROOT`, `APP_DB_PATH` | `/var/lib/point-cloud-explorer`, `<root>/app.db` | Trong container; giữ nguyên |
| `PROXY_NETWORK_SUBNET`, `FRONTEND_PROXY_IP` | `172.30.255.0/24`, `172.30.255.10` | Mạng nội bộ frontend/backend; chọn subnet không trùng LAN/VPN, IP nginx phải nằm trong subnet |

### Tải công việc

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `APP_MAX_UPLOAD_BYTES` | 536870912 (512 MiB) | File lớn nhất được nhận. nginx cho phép 520 MB (`client_max_body_size` trong `frontend/nginx.conf`); tăng cả hai cùng lúc |
| `APP_SITE_WARN_POINTS` | 50000000 | Ước lượng kích thước site vượt mức này thì Build hiện cảnh báo |
| `APP_SITE_MAX_POINTS` | 150000000 | Vượt mức này thì Build bị từ chối |
| `APP_JOB_TIMEOUT_SECONDS` | 600 | Mỗi bước xử lý (PDAL, PotreeConverter) bị dừng sau chừng này |
| `APP_JOB_WORKERS` | 1 | Số build, export và bản xem 3D chạy cùng lúc; phần còn lại xếp hàng |
| `APP_MIN_FREE_GB` | 5 | Upload và job bị từ chối khi ổ đĩa của volume backend sẽ còn ít hơn mức này |
| `BACKEND_MEMORY_LIMIT`, `BACKEND_CPU_LIMIT` | `12g`, `8` | Giới hạn của container, để một job lớn không làm cạn tài nguyên máy |
| `MINIO_MEMORY_LIMIT` | `2g` | Giới hạn của MinIO |

Người dùng thấy các giới hạn đang áp dụng qua `GET /api/limits`. Đổi giá trị trong `.env` rồi chạy `docker compose up -d` (backend khởi động lại; xem [Khởi động lại và sự cố](#khởi-động-lại-và-sự-cố)).

## MinIO

MinIO lưu tile, site đã build (file LAS và octree 3D), export và bản xem 3D của chúng. Khoá đối tượng giống cấu trúc thư mục cũ (`projects/<dự án>/tiles/<tile>.laz`, `converted/<dataset>/octree.bin`, `exports/<export>.laz`, ...).

- **Image.** Image cộng đồng của MinIO đã bị gỡ khi dự án được lưu trữ (archive) năm 2026. Compose chạy bản dựng Chainguard còn được bảo trì, ghim theo digest trong `compose.yaml`. Để cập nhật: pull `cgr.dev/chainguard/minio:latest`, kiểm tra chạy được rồi ghim digest mới. Máy chủ tương thích S3 nào cũng dùng được vì backend chỉ gọi các lệnh S3 chuẩn.
- **Console.** `http://127.0.0.1:9101` trên máy chủ (hoặc qua SSH tunnel), đăng nhập bằng `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD`. Chỉ để xem, không sửa: cơ sở dữ liệu của ứng dụng phải khớp với bucket.

### Chuyển kho dữ liệu trên đĩa sang MinIO

Hệ thống từng chạy với `APP_STORAGE=local` giữ file trên volume của backend. Sau khi chuyển sang `s3`:

```bash
docker compose exec backend python -m app.storage.migrate                 # chép những gì bucket còn thiếu
docker compose exec backend python -m app.storage.migrate --drop-served   # rồi giải phóng bản sao đã phục vụ từ bucket
```

Lệnh đầu chạy lại được an toàn (file đã có trong bucket với cùng kích thước thì bỏ qua). `--drop-served` chỉ xoá bản sao cục bộ của bản xem 3D và export sau khi bucket đã có chúng, rồi dọn cache tile.

## Sao lưu và khôi phục

```bash
./scripts/backup.sh ~/pce-backups
```

ghi ra `~/pce-backups/pce-<thời gian>/` gồm `app.db` (bản sao lưu SQLite) và `object-data.tar.gz` (volume của MinIO). Script tạm dừng backend, frontend và MinIO trong lúc chụp cả hai để chúng thuộc cùng một trạng thái; stack tự khởi động lại sau khi backup, kể cả khi có lỗi. Dự kiến sẽ có thời gian gián đoạn ngắn. Hãy chạy trước khi nâng cấp và theo lịch (cron), rồi chép thư mục đó ra khỏi máy.

```bash
./scripts/restore.sh ~/pce-backups/pce-20261203-003956
```

dừng stack, thay bucket và cơ sở dữ liệu bằng bản sao lưu rồi khởi động lại; hỏi xác nhận trước (đặt `RESTORE_YES=1` để bỏ qua câu hỏi). Script kiểm tra archive và integrity của SQLite trước khi dừng dịch vụ. Nếu có lỗi trong lúc restore, script báo lỗi và cố khởi động lại stack; hãy xác minh dữ liệu trước khi tiếp tục sử dụng. Mọi thứ lưu sau bản sao lưu sẽ mất. Đặt `COMPOSE_PROJECT_NAME` cho cả hai script khi stack không chạy với tên project `se2026-t14` (tên mặc định của compose theo thư mục repo).

## Nâng cấp

```bash
./scripts/backup.sh ~/pce-backups
git pull                        # hoặc checkout một tag phát hành
docker compose up --build -d
```

Migration cơ sở dữ liệu chạy khi khởi động và không bao giờ được sửa sau khi đã phát hành.

## Khởi động lại và sự cố

| Sự kiện | Hệ quả |
|---|---|
| Backend khởi động lại (nâng cấp, sập, đổi `.env`) | Job nằm trong bộ nhớ: build đang chạy thất bại với "interrupted" (bản xem 3D trước đó vẫn còn; bấm Rebuild), export hoặc bản xem 3D của export đang chạy bị mất (bắt đầu lại). Phiên, khoá và dữ liệu được giữ. Thư mục làm việc và file dở dang của tiến trình đã dừng bị dọn khi khởi động |
| Máy khởi động lại | Các container tự chạy lại (`restart: unless-stopped`) |
| MinIO ngừng | Bản xem 3D, tải về và build thất bại (503 `OBJECT_STORE_UNAVAILABLE`) cho tới khi MinIO chạy lại; không mất dữ liệu. Backend chờ MinIO tối đa vài chục giây khi khởi động |
| Ổ đĩa gần đầy | Upload và job bị từ chối kèm thông báo nêu dung lượng còn trống; xoá export hoặc site, hoặc thêm đĩa |
| Một job chạy quá lâu | Dừng ở `APP_JOB_TIMEOUT_SECONDS` với thông báo "took too long"; vẽ site nhỏ hơn hoặc tăng giới hạn |

## Giám sát

Log container: `docker compose logs -f backend`. `GET /api/limits` cho biết giới hạn đang áp dụng và dung lượng đĩa còn trống.

## Chạy không có internet

Toàn bộ ứng dụng chạy cục bộ; chỉ **ảnh nền bản đồ** (OpenStreetMap, Esri) lấy từ internet. Không có mạng thì bản đồ vẫn hiện footprint, mã tile, survey và site trên nền tối, trang 3D không bị ảnh hưởng. Để chạy demo không có mạng:

1. Khi còn internet, build trước: `docker compose up --build -d` (lần build tải PDAL, PotreeConverter, Potree, npm và image MinIO).
2. Khi không có mạng, chạy `docker compose up -d` (không `--build`); các image đã nằm trên máy.
3. Mở bằng `localhost`; thiết bị khác truy cập qua mạng LAN hoặc điểm phát Wi-Fi của chính máy đó (không cần internet).

## Smoke test

```bash
./scripts/smoke-test.sh [http://localhost:5173]
```

đăng nhập (`SMOKE_USER` / `SMOKE_PASSWORD`, mặc định `editor` / `editor-demo`), tạo một dự án tạm, upload một tile sinh sẵn, vẽ và build một site, mở file 3D của nó bằng một byte range, export, tải export về rồi xoá mọi thứ đã tạo. Chạy sau khi cài đặt hoặc nâng cấp. Script đăng nhập tài khoản đó nên phiên khác của tài khoản này sẽ kết thúc.
