# Kiến trúc Point Cloud Explorer

Point Cloud Explorer được xây thế nào: các thành phần, mô hình dữ liệu, pipeline xử lý, lưu trữ và frontend. Khi tài liệu này và code khác nhau, code đúng; hãy sửa tài liệu.

Liên quan: [OPERATIONS.md](OPERATIONS.md) (triển khai, cấu hình, sao lưu), [DEVELOPMENT.md](DEVELOPMENT.md) (phát triển và test), [workers.md](workers.md) (worker giải mã của Potree), [benchmarks.md](benchmarks.md) và [performance.md](performance.md) (số đo viewer), [`openapi/openapi.yaml`](../openapi/openapi.yaml) (hợp đồng HTTP).

## 1. Tổng quan

Point Cloud Explorer là ứng dụng web tự host cho tile LiDAR (LAS/LAZ, kể cả `.copc.laz` đọc như LAZ). Editor upload tile vào **project**, xem footprint trên bản đồ, vẽ **site** (polygon), chỉnh từng site trong 3D bằng một **recipe** không phá huỷ dữ liệu gốc, build site, **export** thành LAS/LAZ và đặt **annotation** (điểm, đường, polygon kèm số đo). Viewer xem mọi thứ và tải về nhưng không thay đổi gì. Một admin quản lý tài khoản.

```
Trình duyệt  (Vue 3 + TS, bản đồ Leaflet, Potree 1.8.2 dạng script toàn cục)
   |  cùng origin, cookie pce_session
   v
nginx  (container frontend, :80 -> máy chủ ${FRONTEND_PORT:-5173}; IP cố định trên mạng proxy)
   |  UI tĩnh;  /api/* và /health chuyển tiếp, không buffer request
   v
FastAPI  (container backend, MỘT tiến trình uvicorn, :8000 chỉ gắn vào 127.0.0.1)
   |-- SQLite  app.db (WAL)                    trên volume point-cloud-data
   |-- thư mục lưu trữ cục bộ (cache + work)   trên volume point-cloud-data
   |-- JobStore trong bộ nhớ + runner -> subprocess: pdal (2.10.2), PotreeConverter (2.1.1)
   v
MinIO  (S3 API :9000, chỉ trong mạng storage của compose; console 127.0.0.1:9101)  volume object-data
```

| Container | Image / build | Ghi chú |
| --- | --- | --- |
| `backend` | `backend/Dockerfile`: Python 3.12 slim; PotreeConverter 2.1.1 từ zip release (kiểm SHA-256); PDAL 2.10.2 từ conda-forge qua micromamba, bọc thành `/usr/local/bin/pdal`. Bước build chạy `test_pdal_crop.py` với PDAL thật. | `platform: linux/amd64` (PotreeConverter chỉ có bản x86-64). Giới hạn `BACKEND_MEMORY_LIMIT` (12g), `BACKEND_CPU_LIMIT` (8). Chạy bằng user `app`. Healthcheck `GET /health`. Khởi động khi MinIO healthy. |
| `frontend` | `frontend/Dockerfile`: tải Potree 1.8.2 bằng `scripts/fetch-potree.sh` (build context có tên `scripts`), `npm ci && npm run build`, phục vụ bằng `nginx:alpine` với `frontend/nginx.conf`. | Khởi động khi backend healthy. Có IP cố định `FRONTEND_PROXY_IP` (mặc định `172.30.255.10`) trên mạng `proxy`; backend chỉ tin header `X-Forwarded-For` từ IP này (`FORWARDED_ALLOW_IPS`). |
| `minio` | `cgr.dev/chainguard/minio` pin theo digest. | Giới hạn bộ nhớ `MINIO_MEMORY_LIMIT` (2g). Chỉ nằm trên mạng `storage` cùng backend; API không publish; console trên `127.0.0.1:${MINIO_CONSOLE_PORT:-9101}`. Healthcheck `/minio/health/ready`. |

nginx: SPA fallback về `index.html` (`no-cache`), `/assets/` có hash được cache một năm, `client_max_body_size 520m`, `proxy_request_buffering off` và `proxy_max_temp_file_size 0` trên `/api/` để upload, download và đọc octree được stream. Security header: `nosniff`, `X-Frame-Options DENY`, `Referrer-Policy`.

## 2. Kết nối backend và khởi động

`app.main:create_app` dựng mọi thứ; `uvicorn app.main:app` tạo ứng dụng lười ở lần truy cập đầu (module `__getattr__`), nên import module không tạo cơ sở dữ liệu.

Thứ tự khởi động:

1. Chạy các migration SQL chưa chạy (`backend/app/db/migrations/NNNN_name.sql`, theo thứ tự số, mỗi file một transaction, ghi vào `schema_migrations`; không bao giờ sửa file đã chạy).
2. `APP_AUTH_DISABLED=1`: bảo đảm có editor `dev` không mật khẩu. Tạo tài khoản từ `APP_USERS` (`tên:vai trò:mật khẩu,...`, vai trò `editor`|`viewer`; tên đã có thì giữ nguyên). Khi bật xác thực, `ensure_admin`: nếu chưa có admin, nâng user tên `admin` lên hoặc tạo mới với `APP_ADMIN_PASSWORD`.
3. `mark_interrupted`: mọi site còn `building` chuyển thành `failed` với lỗi `interrupted` (job nằm trong bộ nhớ).
4. Dựng `LocalDatasetStorage`; với `APP_STORAGE=s3` thì kết nối tới bucket (tạo bucket nếu chưa có, thử lại endpoint tối đa 30 giây; không kết nối được thì báo `OBJECT_STORE_UNAVAILABLE`).
5. `clean_leftovers`: xoá các thư mục staging `converted/.*` và mọi file `*.part` dưới thư mục lưu trữ.
6. Tạo `JobStore` và ba runner: `ConvertJobRunner` và `CropJobRunner` (route dataset đơn cũ) và `SiteJobRunner` (build, export, xem 3D export).
7. Error handler và middleware request id, middleware audit, router. Mọi router trừ `auth` có `Depends(current_user)`.

Cấu hình (`backend/app/core/config.py`, tất cả lấy từ biến môi trường):

| Biến | Mặc định | Dùng cho |
| --- | --- | --- |
| `APP_STORAGE_ROOT` | `./data/runtime` (compose: `/var/lib/point-cloud-explorer`) | Cơ sở dữ liệu, cache, thư mục làm việc |
| `APP_DB_PATH` | `<root>/app.db` | File SQLite |
| `APP_STORAGE` | `local` (compose: `s3`) | `local` hoặc `s3` |
| `APP_S3_ENDPOINT`, `APP_S3_BUCKET`, `APP_S3_ACCESS_KEY`, `APP_S3_SECRET_KEY`, `APP_S3_REGION` | –, `pce`, –, –, `us-east-1` | Object store (địa chỉ kiểu path-style) |
| `APP_CACHE_MAX_GB` | không có (compose: 20) | Giới hạn cache cục bộ cho upload và tile (chỉ với s3) |
| `APP_MAX_UPLOAD_BYTES` | 512 MiB | Mỗi file (tile và upload cũ) |
| `APP_JOB_TIMEOUT_SECONDS` | 600 | Mỗi bước xử lý (một lần chạy PDAL, một lần chạy PotreeConverter) |
| `APP_JOB_WORKERS` | 1 | Kích thước semaphore của mỗi runner |
| `APP_SITE_WARN_POINTS` / `APP_SITE_MAX_POINTS` | 50e6 / 150e6 | Ước lượng kích thước: cảnh báo / từ chối build |
| `APP_MIN_FREE_GB` | 5 | Dung lượng đĩa phải còn trống |
| `APP_SESSION_TTL_SECONDS` / `APP_LOCK_TTL_SECONDS` | 43200 / 600 | Thời hạn phiên và khoá project |
| `APP_AUTH_DISABLED`, `APP_USERS`, `APP_ADMIN_PASSWORD` | `0`, rỗng (compose: hai tài khoản demo), `admin` | Xem phần khởi động |
| `APP_PDAL_PATH`, `POTREE_CONVERTER_PATH` (hoặc `APP_POTREE_CONVERTER_PATH`) | đặt sẵn trong image | File thực thi |

## 3. Request, xác thực và nhật ký

### Envelope lỗi

Mọi lỗi có dạng `{"error": {"code", "message", "requestId", "details"}}`; mọi response mang `X-Request-ID`. Các mã (`core/errors.py`):

| Status | Mã | Khi nào |
| --- | --- | --- |
| 401 | `UNAUTHENTICATED`, `INVALID_CREDENTIALS` | Không có hoặc hết hạn phiên; đăng nhập sai |
| 403 | `FORBIDDEN`, `NOT_LOCK_HOLDER` | Vai trò không đủ hoặc không phải admin; heartbeat/trả khoá mà người khác đang giữ |
| 404 / 410 | `NOT_FOUND` / `GONE` | Id không tồn tại / bản ghi còn nhưng file đã mất |
| 409 | `CONFLICT`, `LOCKED`, `CRS_REQUIRED` | Xung đột trạng thái (site đang bận, trùng tên, đầy đĩa); không giữ khoá (`details.heldBy`, null khi không ai giữ); annotation cần CRS nhưng project chưa có |
| 413 / 415 | `FILE_TOO_LARGE` / `UNSUPPORTED_FILE_TYPE` | Giới hạn upload |
| 422 | `VALIDATION_ERROR`, `INVALID_POINT_CLOUD`, `CRS_REQUIRED` | `details.fields[].location` như `["body","recipe","ops","2","keep","0"]`; LAS không đọc được; tile không có CRS |
| 429 | `TOO_MANY_ATTEMPTS` | Giới hạn đăng nhập sai |
| 500 | `INTERNAL_ERROR` | Lỗi không xử lý (ghi log kèm request id) |
| 503 | `OBJECT_STORE_UNAVAILABLE` | MinIO/S3 không truy cập được hoặc từ chối yêu cầu lưu trữ |

### Phiên và vai trò

- Đăng nhập (`POST /api/auth/login`) kiểm tra hash argon2 (`pwdlib`; với user không tồn tại hoặc bị vô hiệu hoá vẫn kiểm một hash giả để thời gian phản hồi không lộ thông tin). Tạo token 256 bit, chỉ lưu SHA-256 của nó trong `sessions`, và đặt cookie `pce_session` (httpOnly, SameSite=Lax, path `/`, max-age = thời hạn phiên, không có cờ `Secure`). Dùng cookie vì Potree tự tải file octree.
- **Mỗi tài khoản một phiên**: đăng nhập sẽ xoá các phiên khác của tài khoản (và các phiên đã hết hạn).
- Giới hạn đăng nhập, trong bộ nhớ: 5 lần sai cho mỗi cặp (username viết thường, địa chỉ client) trong 5 phút thì trả 429 cho tới khi hết cửa sổ. Địa chỉ là của trình duyệt: uvicorn chạy với `--proxy-headers` và lấy nó từ `X-Forwarded-For` do nginx gửi (chỉ tin IP của nginx).
- Vai trò: `users.role` là `editor` hoặc `viewer`; `users.is_admin` đánh dấu admin duy nhất (một editor; API hiện vai trò `admin`). Một partial unique index (`0012_one_admin`) từ chối admin thứ hai. `require_editor` bảo vệ thao tác ghi; `require_admin` kiểm tra user thật đứng sau phiên.
- Tài khoản bị vô hiệu hoá không đăng nhập được và phiên của nó không còn hợp lệ. Khi admin đổi vai trò hoặc mật khẩu của tài khoản khác, vô hiệu hoá nó, hoặc gọi `DELETE /api/admin/users/{id}/sessions`, các phiên và khoá project của tài khoản đó bị xoá.
- **Hành động thay** (impersonation): `POST /api/admin/impersonate {username}` đặt `sessions.acting_as`. Từ đó request mang id và quyền của user được hành động thay (không bao giờ là admin), có `impersonator`; `GET /api/auth/me` trả cả hai. Không đổi mật khẩu được trong lúc hành động thay. Route admin vẫn chạy (chúng đọc admin thật). Khi dừng, khoá project của user kia để tự hết hạn.
- `APP_AUTH_DISABLED=1`: mọi request là editor `dev` (test và phát triển).

### Khoá project (quyền chỉnh sửa có thời hạn)

Mỗi lúc chỉ một editor được thay đổi một project. `project_locks` có một dòng cho mỗi project.

- `POST /api/projects/{id}/lock` lấy khoá hoặc gia hạn cho người đang giữ; khoá còn hạn của editor khác trả `409 LOCKED {heldBy, expiresAt}`. Khoá đã hết hạn thì lấy lại được. Không có mở khoá cưỡng bức (admin có thể kết thúc phiên của người giữ, làm khoá của họ mất theo).
- `POST .../lock/heartbeat` gia hạn khoá còn hạn mà người gọi đang giữ (nếu không thì `403 NOT_LOCK_HOLDER`); frontend gửi mỗi 60 giây. TTL `APP_LOCK_TTL_SECONDS` (600 giây).
- `DELETE .../lock` trả khoá (không lỗi khi không ai giữ).
- Cần khoá: PATCH/DELETE project; upload/xoá tile; tạo/PATCH/DELETE/build/export site; tạo/PATCH/DELETE annotation; PATCH/DELETE export khi project của nó còn tồn tại (sau đó chỉ cần vai trò editor). Editor không giữ khoá vẫn được tạo project, sắp xếp danh sách (`PUT /api/projects/order`) và đổi màu (`PUT /api/projects/{id}/appearance`).

### Presence

Mỗi trang đã đăng nhập gửi `POST /api/presence {view: map|3d|other, projectId?, siteId?}` mỗi 20 giây. Vị trí lưu trong bộ nhớ (`app.state.presence`), `users.last_seen_at` lưu trong cơ sở dữ liệu; một người được coi là online khi có tín hiệu trong vòng 65 giây. Khi hành động thay, presence ghi admin thật. `GET /api/presence` cho biết thêm ai đang giữ khoá project nào.

### Nhật ký (audit log)

`core/audit.py` là middleware HTTP ghi một dòng `audit_log` cho mỗi `POST/PUT/PATCH/DELETE` dưới `/api/`, dù thành công hay không (cột `status`), trừ `POST /api/presence`, heartbeat khoá, `POST /api/inspect` và `POST /api/exports/{id}/viewer`.

- Một bảng route tường minh ánh xạ method + path sang hành động (`"upload tile"`, `"build site"`, `"start acting as"`...), loại đối tượng và nhóm path nào chứa id đối tượng và id project. Thao tác ghi không có trong bảng nhận tên chung `"<verb> <phần cuối path>"`.
- Tên đối tượng được đọc **trước** khi request chạy, nên thao tác xoá vẫn giữ được tên. Với route tạo mới, id và tên lấy từ JSON response (body response được buffer và dựng lại).
- `actor` là user thật (admin khi đang hành động thay), `acting_as` là user được hành động thay; với đăng nhập là username đã gửi. `detail` là JSON body (≤ 64 KiB) bỏ các khoá chứa `password`, khoá `head`, và giá trị dài hơn 300 ký tự.
- Lỗi khi ghi nhật ký chỉ được log, không làm request thất bại. Request GET (tải về, xem) không được ghi.

## 4. Mô hình dữ liệu

SQLite (`connect`: WAL, bật foreign key, busy timeout 5 giây, mỗi request một kết nối). Id có dạng `<tiền tố>_<32 hex>`: `usr_`, `prj_`, `tile_`, `site_`, `exp_`, `ann_`, `pc_` (dataset), `job_`, `req_`. Thời gian là chuỗi ISO. Cột hình học lưu JSON.

| Bảng | Cột chính | Ghi chú |
| --- | --- | --- |
| `users` | `username` UNIQUE, `password_hash` (`!` = không có mật khẩu, user `dev`), `role` editor\|viewer, `is_admin`, `disabled`, `last_seen_at` | Xoá tài khoản thất bại (409) nếu nó đã tạo project, site, export hoặc annotation: hãy vô hiệu hoá thay vì xoá |
| `sessions` | `token_hash` PK, `user_id`, `expires_at`, `acting_as` (FK, SET NULL) | |
| `projects` | `name`, `crs` (= CRS của layer mặc định, null khi chưa có tile), `status` draft\|active\|paused, `color` (`#rrggbb` hoặc null), `sort_order`, `note`, `created_by`, `updated_at` | Thứ tự danh sách: `sort_order` (null xếp cuối), rồi thời điểm tạo |
| `project_locks` | `project_id` PK, `user_id`, `acquired_at`, `heartbeat_at`, `expires_at` | Xoá theo project và user |
| `tiles` | `filename`, `size_bytes`, `point_count`, `min/max_x/y/z`, `crs`, `footprint_wgs84`, `stored_path`, `crs_matches_project`, `overlaps` `[{id,fraction}]`, `survey_key`, `layer_id`, `layer_label` | UNIQUE (project, filename, size): upload trùng trả 409 |
| `sites` | `layer_id`, `name` (duy nhất trong project, NOCASE), `crs`, `polygon_wgs84`, `polygon_crs`, `recipe`, `dataset_id`, `status`, `error`, `point_count`, `bounds`, `tile_ids`, `note` | `point_count`, `bounds`, `tile_ids` mô tả dataset hiện tại |
| `exports` | `project_id`, `project_name`, `site_id`, `site_name` (bản sao, **không FK**), `filename`, `format` las\|laz, `size_bytes`, `point_count`, `bounds`, `crs`, `classes_kept`, `recipe_snapshot`, `note`, `hidden`, `polygon_wgs84`, `polygon_crs`, `layer_id`, `layer_label`, `extent_source` export\|site\|null | Bản chụp sống lâu hơn site và project |
| `annotations` | `site_id` (không FK), `kind` point\|line\|polygon, `x,y,z,crs`, `lon,lat`, `geometry`, `geometry_wgs84`, `measurements`, `title`, `note`, `attributes` | Xoá theo project; xoá site thì `site_id` về NULL |
| `audit_log` | `at`, `actor`, `acting_as`, `action`, `target_type/id/name`, `project_id`, `status`, `detail` | Index trên `at` |

`extent_source` là `export` khi job export ghi phạm vi, `site` khi migration 0007 điền lại từ site còn tồn tại, null khi không rõ.

Annotation luôn lưu cả hai vị trí: `x/y/z` theo `crs` của nó và `lon/lat`; server điền cặp còn thiếu bằng pyproj (`always_xy`). Đường và polygon giữ các đỉnh trong `geometry` (`[x,y,z|null]`, vòng polygon để hở) và `geometry_wgs84`; khi đó `x/y/z/lon/lat` là đỉnh đầu tiên. `measurements` (chiều dài 2D/3D, chênh cao, các đoạn, diện tích, chu vi, `unit`) do server tính trong CRS, CRS phải là hệ toạ độ phẳng.

### Survey layer (suy ra, không phải bảng)

Một layer là tập tile của một đợt khảo sát. `services/tile_layers.py` (hàm thuần) suy lại chúng từ toàn bộ tile của project sau mỗi lần upload hoặc xoá tile:

1. `survey_key`: tên file bỏ `.copc.laz`/`.laz`/`.las`, tách theo `_`, bỏ các token toàn chữ số ở cuối (`Kiama201103-LID1-C3-AHD_3026160_56_0002_0002` → `Kiama201103-LID1-C3-AHD`). Rỗng → `<crs>-<năm tạo trong header>`.
2. (CRS, key) khác nhau không bao giờ chung layer. Trong cùng một nhóm, theo thứ tự upload, một tile vào layer đầu tiên mà nó không chồng lên thành viên nào quá 20% (của footprint nhỏ hơn), nếu không thì mở layer mới. Nhãn = key, `#2`, `#3`... cho các layer sau của cùng key. Id layer = `layer_<hex của tile đầu tiên>`, nên đổi khi tile đó bị xoá.
3. `overlaps`: phần giao chính xác của footprint WGS84 tính theo tỉ lệ của tile nhỏ hơn, giữ khi trên 1%.
4. **Layer mặc định**: tổng diện tích footprint lớn nhất (chênh trong 0,1% coi là hoà), rồi nhiều điểm nhất, rồi sớm nhất. `projects.crs` = CRS của nó; `tiles.crs_matches_project` so với CRS này. Tile ở CRS khác vẫn được nhận và được đánh dấu (thư mục thật hay trộn GDA94 và GDA2020).

Footprint (`GET /api/projects/{id}/footprints`, GeoJSON) gồm các feature `tile`, `layer` (hình chữ nhật bao các tile của layer trong CRS của nó, đã chiếu lại) và `site`. `POST /api/inspect` chạy cùng phép suy ra trên header LAS do trình duyệt gửi (base64 phần đầu mỗi file, ≤ 1 MiB mỗi file, ≤ 2000 file) trước khi upload; không lưu gì.

## 5. Site, recipe và build

Một site thuộc về **một layer** (mặc định: layer mặc định của project) và làm việc trong CRS của layer đó (`sites.crs`). Khi tạo, vòng WGS84 từ bản đồ được chiếu sang CRS; cả hai vòng đều được lưu. Vòng không được tự cắt, phải có diện tích và phải chồng lên một tile của layer (422).

### Recipe

`{"version": 1, "ops": [...]}`, áp theo thứ tự lên các điểm trong polygon của site, mọi toạ độ theo CRS của site. Được kiểm tra bởi `services/recipe.py` (đúng các khoá, ≤ 50 op, số hữu hạn):

| Op | Trường | Stage PDAL |
| --- | --- | --- |
| `classFilter` | `keep` (không rỗng, 0–255), `excludeOverlap` | `filters.range` `Classification[a:a],Classification[b:b],...` (dấu phẩy = OR); thêm `Overlap[0:0]` khi `excludeOverlap` |
| `box` | `center[3]`, `size[3]` (> 0), `rotationZ` (rad, ngược chiều kim đồng hồ quanh tâm), `mode: "inside"` | 4 góc đã xoay thành polygon `inside` với khoảng z `cz ± sz/2` |
| `polygon` | `polygon` (3–1000 đỉnh, đơn, có diện tích), `mode` inside\|outside, `zRange {minZ,maxZ}` hoặc null | inside: `filters.crop` (+ `filters.range Z[min:max]`). outside không có z: `filters.crop outside:true`. outside có z: gộp (crop outside) và (crop inside → `Z![min:max]`) |

PDAL đọc lớp 12 của LAS 1.2 thành lớp 0 với `Overlap=1`; `excludeOverlap` lọc theo `Overlap`. `classes_kept` của một export là giao của mọi danh sách `keep` (null khi không có lọc lớp).

### Trạng thái

`empty | building | ready | stale | failed`:

| Sự kiện | Từ | Sang |
| --- | --- | --- |
| Tạo | – | `empty` |
| PATCH đổi `polygon` hoặc `recipe` | mọi trạng thái trừ `building` | `stale` nếu có dataset, ngược lại `empty`; xoá `error` |
| PATCH đổi `polygon` hoặc `recipe` | `building` | vẫn `building` (kết thúc ở `stale`, xem dưới) |
| Build được nhận | bất kỳ, nếu site không có build/export đang chạy | `building` |
| Build thành công | `building` | `ready`, hoặc `stale` khi recipe hay polygon đổi trong lúc build |
| Build lỗi | `building` | `failed` + `error`; `dataset_id` trước đó được giữ và vẫn xem được |
| Tile có trong `tile_ids` bị xoá | `ready` | `stale` |
| Tiến trình khởi động lại | `building` | `failed`, lỗi `interrupted` |

Đổi tên và ghi chú giữ nguyên trạng thái. Export cần `ready`.

### Ước lượng kích thước

`GET /api/sites/{id}/estimate`: với mỗi tile của layer có bounds giao polygon, lấy `point_count × (diện tích phần được phủ của hình chữ nhật bounds / diện tích hình chữ nhật)`, trước khi áp recipe. `level` là `ok`, `warn` (> `APP_SITE_WARN_POINTS`) hoặc `over` (> `APP_SITE_MAX_POINTS`). `start_build` từ chối `over` bằng 409.

### Pipeline build (`POST /api/sites/{id}/build`, job `site-build`)

```
start_build (request):  site rảnh? -> tile của layer (tìm lại qua tile_ids nếu id layer đổi)
                        -> các tile có bounds XY giao polygon (nếu không có: 409) -> ước lượng <= max
                        -> kiểm tra đĩa -> trạng thái building -> job vào hàng đợi
_build (slot worker):   file tile (kéo từ bucket nếu chưa có trong cache)
  1. pdal pipeline --stdin   tiến độ 1 -> 40
     r0..rN readers.las -> c0..cN filters.crop(WKT của site) -> filters.merge -> các op recipe
     -> writers.las (nén khi .laz, forward "all", scale = scale nhỏ nhất của đầu vào, offset "auto")
     0 điểm -> job lỗi EMPTY_RESULT
  2. PotreeConverter <laz> -o <staging>/viewer   tiến độ 40 -> 99
  3. đăng ký dataset pc_*: octree -> converted/, LAZ -> uploads/, bản ghi -> metadata/
  4. finish_build: dataset_id, point_count, bounds, tile_ids, layer_id; ready hoặc stale
  5. xoá dataset trước đó (nếu site đã bị xoá trong lúc build -> xoá dataset mới, job NOT_FOUND)
```

Scale writer tường minh và `offset: auto` là bắt buộc: các tile được gộp có offset khác nhau nên không forward được, và scale mịn có thể tràn int32. URL viewer của site là `/api/pointcloud/{datasetId}/viewer/metadata.json`. Bộ nhớ PDAL và PotreeConverter dùng cho mỗi site nằm trong [performance.md](performance.md).

### Xoá

| Xoá | Kết quả | Bị từ chối khi |
| --- | --- | --- |
| Tile | Dòng và file (cục bộ + bucket); chồng lấn, layer và CRS project được suy lại; site `ready` build từ tile này thành `stale` | có site nào của project đang build hoặc export (409) |
| Site | Dòng; annotation vẫn còn với `site_id = NULL`; dataset của site (upload, octree, bản ghi) bị xoá; export vẫn còn (orphan) | site đang build hoặc export (409) |
| Project | Các dòng tile, site, annotation, khoá (FK cascade); file tile dưới `projects/<id>/`; dataset của các site. Export và bản xem 3D của chúng vẫn còn | có site nào của project đang build hoặc export (409) |
| Export | Dòng, file, bản xem 3D đã chuẩn bị | – |

## 6. Export và file annotation

**Export site** (`POST /api/sites/{id}/exports {format, note?}`, job `export`): site phải `ready` và file dataset còn; kiểm tra đĩa với 8× kích thước file khi xuất LAS. Cùng định dạng: sao chép file thật; khác định dạng: `pdal pipeline` `readers.las → writers.las` (cùng quy tắc scale/offset). File được publish vào `exports/<exp>.<ext>`, dòng dữ liệu ghi metadata, bản chụp recipe, phạm vi và layer của site tại thời điểm export (`extent_source = export`). Tên file `<project>_<site>_<YYYYMMDD-HHMMSS UTC>.<ext>`, các chuỗi ký tự không phải chữ, số, `.`, `_`, `-` được thay bằng `-`.

- Export `hidden` không được liệt kê hay đọc với viewer; editor thấy chúng với `includeHidden=true`.
- **Orphan**: export có `projectDeleted` / `siteDeleted` (tính bằng `NOT EXISTS`) và vẫn dùng được: liệt kê, tải về, xem phạm vi trên bản đồ, xem 3D.
- `GET /api/exports/{id}/download`: attachment, hỗ trợ byte range. `GET /api/exports/archive?ids=a,b,...` (1–500): một file ZIP, các entry lưu nguyên (không nén deflate), ZIP64, stream.
- **Xem 3D export**: `POST /api/exports/{id}/viewer` (mọi user đã đăng nhập) chạy PotreeConverter trên chính file của export một lần (job `export-view`) vào `converted/<exp>/`; các lần gọi sau trả về job đã xong. File phục vụ qua `GET /api/exports/{id}/viewer/{path}`; `viewerUrl` được đặt khi đã chuẩn bị xong.

**File annotation** (`GET /api/projects/{id}/annotations/export?format=kml|csv`, cả hai vai trò) ghi đúng giá trị đã lưu, không chuyển đổi:

- **KML 2.2**: mỗi annotation một `Placemark` (`Point`, `LineString` hoặc `Polygon`, vòng ngược chiều kim đồng hồ), style theo loại, mô tả HTML, `ExtendedData` (id, kind, x, y, z, crs, site, tác giả, thời gian, số đo, thuộc tính). Độ cao: điểm có `z` là `absolute` với `extrude`; đường/polygon chỉ `absolute` khi mọi đỉnh có `z`; còn lại `clampToGround` (+ `tessellate`). Độ cao ghi như đã lưu (theo datum đứng của khảo sát như AHD, gần với mực nước biển trung bình mà Google Earth giả định).
- **CSV**: UTF-8 có BOM, quote theo RFC 4180. Các cột `id,title,note,lon,lat,x,y,z,crs,site_id,created_by,created_at,kind,unit,length_2d,length_3d,height_diff,area,perimeter,wkt`, rồi mỗi khoá thuộc tính một cột (sắp xếp; khoá trùng tên cột thành `attr_<key>`). `wkt` theo CRS của annotation (`POINT`, `LINESTRING`, `POLYGON`, chỉ có `Z` khi mọi đỉnh có z).

Tên file tải về là `pce_<project>_annotations.kml|csv`.

## 7. Lưu trữ

`storage/local.py` (`LocalDatasetStorage`) quản lý mọi đường dẫn file; `storage/objects.py` là client S3 (boto3, path-style); `storage/responses.py` phục vụ file đã lưu.

```
<APP_STORAGE_ROOT>/                    Khoá S3 (APP_STORAGE=s3)       bản cục bộ khi dùng s3
  app.db, app.db-wal, app.db-shm       không bao giờ ở bucket          luôn có
  projects/<prj>/tiles/<tile>.las|laz  cùng đường dẫn                  cache (có dọn)
  uploads/<pc>.las|laz                 cùng đường dẫn                  cache (có dọn)   LAZ của site, upload cũ
  metadata/<pc>.json                   cùng đường dẫn                  giữ, kéo về nếu thiếu
  converted/<pc>/{metadata.json,hierarchy.bin,octree.bin,...}         cùng đường dẫn   xoá sau khi upload
  converted/<exp>/...                  cùng đường dẫn (xem 3D export)  xoá sau khi upload
  exports/<exp>.las|laz                cùng đường dẫn                  xoá sau khi upload
  converted/.<id>-*/                   –                               staging của job, xoá sau job
```

- **`APP_STORAGE=local`**: mọi thứ nằm trên volume.
- **`APP_STORAGE=s3`**: bucket là nguồn dữ liệu chính. Upload và tile được ghi cục bộ (đổi tên `.part` nguyên tử), đẩy lên bucket, và giữ làm cache cho PDAL/PotreeConverter; `tile_path`/`find` kéo về khi thiếu. `prune_cache` (sau mỗi upload/tile được lưu) xoá các bản cục bộ ít dùng nhất khi vượt `APP_CACHE_MAX_GB`, bỏ qua file đã dùng trong 30 phút gần nhất và file mà bucket không có với cùng kích thước. Octree và export được upload và xoá bản cục bộ; khoá cũ của octree bị thay được xoá.
- **Phục vụ file**: file cục bộ dùng Starlette `FileResponse`; file trong bucket dùng `stored_response`, đọc một `Range` duy nhất (206, 416 khi không thoả được) và stream `GetObject` theo khoảng đó. Potree đọc `octree.bin` và `hierarchy.bin` theo khoảng; tải về có thể tiếp tục.
- **Chuyển kho**: `python -m app.storage.migrate` (trong container backend, với `APP_STORAGE=s3`) upload mọi file được quản lý mà bucket chưa có (cùng khoá và kích thước thì bỏ qua). `--drop-served` sau đó xoá các octree và export cục bộ mà bucket đã có với cùng kích thước và dọn cache.
- **Kiểm tra đĩa**: `ensure_free(needed)` từ chối (409 `CONFLICT`) khi dung lượng trống trừ `needed` sẽ xuống dưới `APP_MIN_FREE_GB`: với upload cũ, upload tile, build site, export và xem 3D export. `/api/limits` báo dung lượng trống.
- **Trang admin**: `GET /api/admin/server` (CPU, tải, bộ nhớ, đĩa, dung lượng mỗi project từ danh sách bucket hoặc đĩa, cache 60 giây, job đang chạy). `GET /api/admin/assets` nhóm mọi khoá đã lưu thành tile, site (dataset của chúng), export (kèm trạng thái orphan và bản xem 3D), point cloud không gắn với bản ghi nào và file không rõ, đánh dấu file `missing`, và liệt kê cơ sở dữ liệu.

## 8. Job và giới hạn

| Khía cạnh | Hành vi |
| --- | --- |
| Store | `JobStore`: dict trong bộ nhớ. Trạng thái `queued → running → succeeded \| failed` (`cancelled` có nhưng runner không dùng). Giữ mọi job đang chạy và 500 job đã xong gần nhất; job cũ hơn bị loại khi tạo job mới. Mất khi khởi động lại. |
| Loại | `site-build`, `export`, `export-view` (`SiteJobRunner`); `convert`, `crop` (runner cũ). `point_cloud_id` chứa id site, export hoặc dataset. |
| Đồng thời | Mỗi runner có `asyncio.Semaphore(APP_JOB_WORKERS)` riêng (mặc định 1). Build và export khoá theo id site: mỗi site chỉ một build hoặc export một lúc (409). |
| Thực thi | Task asyncio chạy nền; PDAL và PotreeConverter chạy thành subprocess qua `run_in_executor`. |
| Timeout | `APP_JOB_TIMEOUT_SECONDS` mỗi bước: `subprocess.run(timeout=)` cho PDAL, vòng lặp deadline với `kill()` cho PotreeConverter. Job lỗi `TIMEOUT`. |
| Lỗi job | `EMPTY_RESULT`, `TIMEOUT`, `INVALID_POINT_CLOUD`, `NOT_FOUND`, `INTERNAL_ERROR` (`GET /api/job/{id}` → `error {code,message}`). |
| Tiến độ | Build: PDAL tới 40, chuyển đổi 40–99. Export: 80 sau khi ghi xong. |
| Polling | Frontend poll `GET /api/job/{id}` mỗi giây (build, export và xem 3D export dừng sau 30 phút). |
| Khởi động lại | Job đang chạy biến mất; site đang `building` thành `failed: interrupted`; thư mục staging và file `.part` bị xoá khi khởi động. |
| Bộ nhớ | Compose giới hạn container backend (mặc định 12 GB / 8 CPU) để job PDAL mất kiểm soát dừng ở đó. |

## 9. Frontend

Vue 3 + TypeScript + Vite + Vue Router; Leaflet (với `leaflet-rotate`), `polygon-clipping`, icon `lucide-vue-next`; token CSS thuần trong `src/app/theme.css`. Test: Vitest, Playwright (`e2e/`), benchmark (`bench/`, xem [benchmarks.md](benchmarks.md)).

### Trang (`src/app/router.ts`)

| Route | Trang |
| --- | --- |
| `/` | `home/MapHome.vue`: bản đồ mọi project, các panel bên (project, tile/site/annotation/export của project, mọi export, inspect) |
| `/projects/:id/sites/:siteId` | `editor/EditorPage.vue`: trình chỉnh sửa 3D, mỗi site của project một tab |
| `/exports/:id` | `exports/ExportViewerPage.vue`: xem 3D chỉ đọc file của một export (cả orphan) |
| `/admin` | `admin/AdminPage.vue` |
| `/login` | `auth/LoginPage.vue` (route công khai duy nhất; `installAuth` bảo vệ các route khác) |

Route cũ chuyển hướng về `/`: `/projects`, `/projects/:id/map` → `?project=`, `/projects/:id/annotations` → `&tab=annotations`, `/exports` → tab exports, `/exports/:id/map` → `?focus=export:<id>`, `/upload` → tab inspect.

**Đối tượng đang xem trong URL**: `/?project=<id>&focus=site:<id>|tile:<id>|annotation:<id>|export:<id>` (cùng `tab`, `view`). Mỗi lần "Show" là một mục lịch sử, nên Back quay lại đối tượng trước và link có thể chia sẻ. Tuỳ chọn bản đồ (project ẩn, bản đồ nền, nhãn, bắt điểm) lưu trong `localStorage`.

### Thư mục tính năng (`src/features/`)

| Thư mục | Nội dung |
| --- | --- |
| `home` | Bản đồ chính, bộ nạp workspace (`useWorkspace`: project, footprint, annotation, export), quản lý project, panel export, panel inspect (đọc byte header của từng file ngay trên máy, `POST /api/inspect`) |
| `map` | `FootprintMap`, bản đồ nền (OpenStreetMap, Esri World Imagery; tile vẽ to hơn 1 px để che đường nối ở mức zoom lẻ), vẽ site và hình học, lớp phủ |
| `projects` | API project, `useProjectLock` (lấy, heartbeat 60 giây, trả), banner khoá |
| `editor` | Trang editor, panel bên, tab site, luồng build và export (`useSiteBuild`, `useSiteExport`), panel camera/hiển thị/thông tin, phím tắt, overlay hiệu năng, `siteViews` (trạng thái xem theo site), `tabLock` (công cụ đang dùng dở giữ tab) |
| `editor-tools` | Sửa recipe (`useRecipe`, `RecipePanel`, trạng thái lưu), hộp cắt dựa trên `BoxVolume` + `TransformationTool` của Potree, cắt polygon, lọc lớp, xem trước cắt bằng clip volume và polygon của Potree |
| `viewer` | `potreeViewer.ts` (nạp script, mount, cài đặt, dispose), `pickingService.ts` (mỗi lúc một chủ nhận click trên canvas), chế độ màu và dải màu, chú giải và ẩn hiện lớp, cấu hình thiết bị (point budget nhẹ hơn), `checkWebGL` |
| `measure` | Công cụ đo 3D (điểm, đường, polygon; chiều dài, chênh cao, diện tích), lưu thành annotation |
| `annotations` | API, marker/hình trên bản đồ và trong cảnh 3D, panel, hộp thoại, link KML/CSV |
| `exports` | API export và trang 3D |
| `admin` | Tài khoản, hành động thay (`useActing`), máy chủ, file đã lưu, nhật ký |
| `people` | Gửi presence (20 giây), menu người dùng online, ghi chú |
| `auth` | Đăng nhập, `useAuth`, router guard, menu người dùng |
| `help` | Popover giới hạn (`/api/limits`) |

`src/shared/` chứa `http.ts` (`apiFetch`, `ApiError` có `heldBy`), cấu hình (`VITE_API_BASE_URL`, rỗng trong compose = cùng origin), component dùng chung. `src/api/generated/` được sinh từ `openapi/openapi.yaml` bằng `@hey-api/openapi-ts` (`npm run api:generate`, client fetch); một số tính năng gọi client này, số khác dùng `apiFetch`. Cả hai báo 401 cho lớp xác thực, lớp này đưa người dùng về `/login`.

### Tích hợp Potree

- Potree 1.8.2 là classic script đặt `window.Potree` và tìm worker qua `document.currentScript`, nên không bundle được: `scripts/fetch-potree.sh` tải release (kiểm SHA-256) vào `frontend/public/potree/` (git-ignore), và `loadPotree()` chèn `libs/jquery`, `BinaryHeap`, `tween`, `proj4` và `potree.js` thành các thẻ script theo thứ tự, mỗi trang một lần.
- Potree giữ trạng thái **toàn cục** dùng chung cho mọi viewer: LRU cache node (`Potree.lru`), map transform của point cloud và pool worker giải mã (không bao giờ bị huỷ; xem [workers.md](workers.md)). `dispose()` dừng vòng render, ép mất WebGL context (chặn log `webglcontextlost` của Potree vốn giữ lại viewer), dispose các node của cloud khỏi LRU, xoá mục transform của nó và xoá `onmessage` của các worker đang rảnh.
- `checkWebGL` tạo một WebGL context tạm để kiểm tra hỗ trợ và giải phóng nó bằng `WEBGL_lose_context`.
- Editor mount **một** `ViewerCanvas` (tab site đang mở). Trạng thái xem của mỗi site (cài đặt, point budget, cỡ điểm, chế độ màu, camera, lớp đang hiện) được giữ trong một map trong bộ nhớ (`siteViews`) khi tab không mở; nền cảnh lưu trong `localStorage`.
- Công cụ không bao giờ nghe trực tiếp trên canvas: picking service của mỗi viewer giao click cho một chủ (đo, ghi chú, cắt polygon) và chọn điểm gần nhất trong kết quả `cloud.pick`.

## 10. Tóm tắt API

Schema và mã trạng thái đầy đủ: [`openapi/openapi.yaml`](../openapi/openapi.yaml) (đầu vào của client sinh tự động; test hợp đồng trong `backend/tests/test_openapi_*.py` so sánh file với ứng dụng). Quyền: **P** công khai, **R** mọi user đã đăng nhập, **E** editor, **L** editor đang giữ khoá project, **A** admin.

| Khu vực | Route | Quyền |
| --- | --- | --- |
| Health | `GET /health` | P |
| Auth | `POST /api/auth/login` | P |
| | `POST /api/auth/logout`, `GET /api/auth/me`, `POST /api/auth/password`, `GET /api/limits` | R |
| Project | `GET /api/projects`, `GET /api/projects/{id}` (kèm layer, thống kê, thumbnail, khoá) | R |
| | `POST /api/projects`, `PUT /api/projects/order`, `PUT /api/projects/{id}/appearance` | E |
| | `PATCH`, `DELETE /api/projects/{id}` | L |
| | `POST`, `DELETE /api/projects/{id}/lock`, `POST .../lock/heartbeat` | E |
| Tile | `GET /api/projects/{id}/tiles`, `GET /api/projects/{id}/footprints`, `POST /api/inspect` | R |
| | `POST /api/projects/{id}/tiles` (multipart `file`), `DELETE /api/projects/{id}/tiles/{tileId}` | L |
| Site | `GET /api/projects/{id}/sites`, `GET /api/sites/{id}`, `GET /api/sites/{id}/estimate` | R |
| | `POST /api/projects/{id}/sites`, `PATCH`/`DELETE /api/sites/{id}`, `POST /api/sites/{id}/build`, `POST /api/sites/{id}/exports` | L |
| Export | `GET /api/exports`, `GET /api/exports/archive`, `GET /api/exports/{id}`, `GET .../download`, `POST .../viewer`, `GET .../viewer/{path}`* | R |
| | `PATCH`, `DELETE /api/exports/{id}` | L (E nếu project đã bị xoá) |
| Annotation | `GET /api/projects/{id}/annotations`, `GET .../annotations/export?format=kml\|csv` | R |
| | `POST /api/projects/{id}/annotations`, `PATCH`/`DELETE /api/annotations/{id}` | L |
| Job | `GET /api/job/{id}` | R |
| Dataset (cũ, dùng cho benchmark và test) | `GET /api/pointcloud`, `GET /api/pointcloud/{id}`, `GET .../download`, `GET .../viewer/{path}`* | R |
| | `POST /api/upload` (multipart), `POST .../convert`, `POST .../crop`, `DELETE /api/pointcloud/{id}` (409 với dataset của site) | E |
| Người dùng online | `GET`, `POST /api/presence` | R |
| Admin | `/api/admin/users` (GET, POST), `/users/{id}` (PATCH, DELETE), `/users/{id}/sessions` (DELETE), `/impersonate` (POST, DELETE), `/server`, `/assets`, `/audit` (GET) | A |

\* Route file viewer không có trong schema OpenAPI.

## 11. Giới hạn đã biết và quyết định thiết kế

- **Một tiến trình backend.** Job, presence và giới hạn đăng nhập nằm trong bộ nhớ tiến trình; không thêm worker uvicorn hay replica. SQLite ở chế độ WAL đủ cho một nhóm nhỏ.
- **Job trong bộ nhớ.** Không có hàng đợi nào sống qua lần khởi động lại; build bị gián đoạn được đánh dấu lỗi và phải chạy lại. Job đã xong bị loại sau 500 job.
- **Pool worker nhỏ.** `APP_JOB_WORKERS` (mặc định 1) cho mỗi runner: các job site (build, export, xem 3D export) dùng chung một pool; runner convert và crop cũ có pool riêng. Kích thước site bị chặn từ trước bằng ước lượng số điểm (`APP_SITE_MAX_POINTS`) và mỗi bước bằng `APP_JOB_TIMEOUT_SECONDS`; bộ nhớ đo được nằm trong [performance.md](performance.md).
- **Khoá chỉnh sửa, không gộp thay đổi.** Mỗi project một editor; người khác chờ trả khoá hoặc khoá hết hạn (10 phút không có heartbeat).
- **Bản chụp thay vì liên kết.** Export sao chép file và phạm vi của site, nên sống qua việc xoá site và project; build lại site thay dataset và chỉ xoá dataset cũ sau khi dataset mới đã được đăng ký.
- **Layer được suy ra, không lưu.** Id layer theo tile đầu tiên của layer, nên khi id đổi, site tìm lại layer qua `tile_ids` của lần build cuối, hoặc nếu chưa build lần nào thì qua survey trong CRS của site mà nó phủ nhiều nhất.
- **Image MinIO.** Image riêng của MinIO đã ngừng khi dự án được lưu trữ (2026); compose dùng bản build được duy trì của Chainguard, pin theo digest và chỉ cập nhật có chủ đích. S3 API chỉ truy cập được bên trong mạng `storage` của compose.
- **Potree 1.8.2 dạng script toàn cục.** Release được pin, không bundle, với cache và worker toàn trang mà Point Cloud Explorer dọn khi dispose. Mỗi trang editor một viewer. Potree giữ một WebGL context riêng cho cả trang (phép thử `Features` tạo khi `potree.js` nạp); số này không tăng theo thời gian dùng (xem [benchmarks.md](benchmarks.md)).
- **Bản đồ nền từ bên thứ ba.** Tile OpenStreetMap và Esri World Imagery do trình duyệt tải từ internet; không có bản đồ nền offline.
- **Image backend amd64.** PotreeConverter chỉ phát hành binary Linux x86-64; trên Apple Silicon Docker chạy giả lập.
