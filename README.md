# SE2026-T14 — Point Cloud Explorer

MVP đi theo luồng Upload → 3D Viewer → Measure → Crop → Export; Filter cơ bản là P1.

## Công nghệ 

- Frontend: Vue 3 + TypeScript + Vite.
- Viewer: Potree/Three.js.
- Backend: Python + FastAPI.
- Processing: PDAL + PotreeConverter.
- Runtime: Docker Compose; MinIO/S3 làm kho file trong Compose, filesystem cho phát triển local.

Việc tích hợp viewer Potree/Vite, PDAL và hỗ trợ LAZ vẫn cần spike; không xem đó là cam kết về khả năng hoặc phiên bản đã kiểm chứng.

## Trạng thái repository

Backend có nền tảng upload và adapter xử lý LAS qua PotreeConverter. API `POST /api/pointcloud/{id}/convert` chạy adapter này qua job nền; frontend vẫn là Vue 3 shell có route upload và viewer rỗng.

## Chạy bằng Docker Compose

Cần Docker Engine với Docker Compose plugin. Từ thư mục gốc repository:

```bash
docker compose up --build
./scripts/smoke-test.sh     # khi stack đã lên: upload → convert → viewer files → PDAL
```

Backend chạy ở `linux/amd64` vì PotreeConverter chỉ có bản x86-64; trên Apple Silicon Docker giả lập nên build chậm hơn nhưng convert chạy được. Image frontend tải Potree bằng `scripts/fetch-potree.sh` (qua build context `scripts` trong `compose.yaml`), nên cần Docker Compose ≥ 2.17. Kết quả chạy trên bản clone sạch nằm ở [scripts/clean-machine-test.md](scripts/clean-machine-test.md).

Cấu hình, sao lưu, khôi phục và nâng cấp: [docs/OPERATIONS.md](docs/OPERATIONS.md).

Mở frontend tại `http://localhost:5173`; health endpoint backend là `http://localhost:8000/health`. Frontend chuyển tiếp `/api/` tới backend, nên không cần đặt URL backend trong trình duyệt. SQLite và cache cục bộ nằm trong named volume `point-cloud-data`; file bền vững nằm trong bucket MinIO ở volume `object-data`. Dừng dịch vụ bằng `docker compose down` (không dùng `-v` nếu muốn giữ dữ liệu). Các cổng và giới hạn upload có thể đổi qua `FRONTEND_PORT`, `BACKEND_PORT` và `APP_MAX_UPLOAD_BYTES`; không cần tạo hoặc commit `.env`.

`APP_STORAGE=s3` dùng bucket S3/MinIO làm nguồn dữ liệu; máy chủ giữ cache giới hạn bởi `APP_CACHE_MAX_GB` (mặc định 20 GiB). `APP_MIN_FREE_GB` (mặc định 5 GiB) là dung lượng trống tối thiểu cần giữ trên đĩa. Compose khởi động MinIO và chờ endpoint sẵn sàng; nếu object store không truy cập được, backend báo lỗi `OBJECT_STORE_UNAVAILABLE` thay vì chờ vô hạn. Đổi `MINIO_ROOT_USER` và `MINIO_ROOT_PASSWORD` khỏi giá trị phát triển trước khi dùng ngoài máy cá nhân.

Để giữ chế độ filesystem khi chạy backend trực tiếp, đặt `APP_STORAGE=local`. Nếu chuyển dữ liệu local hiện có sang MinIO, cấu hình S3 trước rồi chạy `docker compose exec backend python -m app.storage.migrate`; thêm `--drop-served` chỉ sau khi xác nhận bản sao bucket đã có đủ dữ liệu và muốn xoá cache kết quả đã phục vụ.

### Đăng nhập, vai trò và khoá dự án

- Mọi route `/api/*` trừ `POST /api/auth/login` (và `/health`) cần phiên đăng nhập: cookie `pce_session` (httpOnly, SameSite=Lax). Không có phiên thì trả 401 `UNAUTHENTICATED`.
- Hai vai trò: `editor` tạo, sửa, xoá; `viewer` chỉ đọc, gọi route ghi bị 403 `FORBIDDEN`.
- Tài khoản tạo khi khởi động từ `APP_USERS` (`tên:vai trò:mật khẩu,...`); compose mặc định có `editor` / `editor-demo` và `viewer` / `viewer-demo`, chỉ dùng trong mạng nội bộ. Người dùng đổi mật khẩu của mình bằng `POST /api/auth/password`.
- Mỗi tài khoản một phiên: đăng nhập ở trình duyệt khác thì phiên cũ kết thúc. Sai mật khẩu 5 lần trong 5 phút thì bị chặn 5 phút (429 `TOO_MANY_ATTEMPTS`).
- Dự án: `GET/POST /api/projects`, `GET/PATCH/DELETE /api/projects/{id}`. Muốn sửa một dự án, editor lấy khoá `POST /api/projects/{id}/lock`, giữ bằng `POST .../lock/heartbeat`, trả bằng `DELETE .../lock`. Khoá hết hạn sau `APP_LOCK_TTL_SECONDS` (mặc định 600 s) không có heartbeat. Người không giữ khoá gọi route ghi nhận 409 `LOCKED`, `details.heldBy` là người đang giữ.
- Tiles: `POST /api/inspect` chỉ gửi header LAS/LAZ để kiểm tra CRS, footprint WGS84 và survey layers trước upload. Editor đang giữ khoá dự án dùng `POST /api/projects/{id}/tiles` để tải tile, `GET .../tiles` để liệt kê, `DELETE .../tiles/{tileId}` để xoá; `GET /api/projects/{id}/footprints` trả GeoJSON. Tệp cần khai báo CRS (422 `CRS_REQUIRED`); tên trùng trong một dự án trả 409 `DUPLICATE_TILE`. Giới hạn backend mặc định là 512 MiB (`APP_MAX_UPLOAD_BYTES`); Nginx nhận tối đa 520 MiB để phần multipart không bị chặn trước backend.
- Sites: editor đang giữ khoá dự án tạo vùng bằng `POST /api/projects/{id}/sites`, chỉ định survey layer hoặc dùng layer mặc định. `PATCH /api/sites/{siteId}` đổi tên, polygon hoặc recipe; `GET .../estimate` ước lượng số điểm và mức `ok`/`warn`/`over`; `POST .../build` tạo dataset Potree từ các tile cắt theo polygon rồi áp recipe. Build trên `APP_SITE_MAX_POINTS` bị từ chối; mặc định cảnh báo ở 50 triệu và giới hạn ở 150 triệu điểm. Build lỗi giữ dataset thành công gần nhất để vẫn xem được; đổi polygon/recipe hoặc xoá tile đã dùng sẽ đánh dấu site `stale`.
- **Site exports (#162):** editor giữ khoá dự án gọi `POST /api/sites/{siteId}/exports` với `{"format":"las"}` hoặc `{"format":"laz"}` để xếp hàng một job. Export lấy dữ liệu site đã build và tạo dataset độc lập; đổi recipe hoặc xoá site sau khi hoàn tất không làm thay đổi file đã xuất. `GET /api/projects/{projectId}/exports` liệt kê export; `GET /api/exports/{exportId}` xem trạng thái; `GET .../download` tải LAS/LAZ (hỗ trợ HTTP Range); `POST /api/projects/{projectId}/exports/zip` tạo ZIP từ ít nhất hai export đã sẵn sàng; và `DELETE /api/exports/{exportId}` xoá một export (cần quyền editor và khoá dự án nếu export vẫn thuộc dự án đó). Site hoặc project bị xoá sẽ tách liên kết nhưng giữ metadata snapshot và file export; export đang chạy sẽ chặn thao tác xoá liên quan. Frontend có tab Exports trên project, hộp thoại Export trong editor site, và route `/exports/{exportId}` cho viewer 3D chỉ đọc.
- Dữ liệu nằm trong SQLite `<APP_STORAGE_ROOT>/app.db` (đổi bằng `APP_DB_PATH`). Migration đánh số trong `backend/app/db/migrations/` tự chạy khi khởi động; không sửa file migration đã merge, thay đổi mới là một file số tiếp theo.
- `APP_AUTH_DISABLED=1`: mọi request là editor `dev` (chỉ để phát triển và test). `scripts/smoke-test.sh` đăng nhập bằng `SMOKE_USER` / `SMOKE_PASSWORD` (mặc định tài khoản editor demo).

Backend image có binary Linux chính thức PotreeConverter 2.1.1, được pin bằng SHA-256 và gọi qua processing adapter. Image cũng cài PDAL 2.10.2 từ conda-forge để processor crop xử lý LAS/LAZ và xuất LAS/LAZ; phiên bản được pin trong `backend/Dockerfile`, nơi build chạy integration test crop fixture với cả hai định dạng. Test chuyển đổi Potree LAS dùng fixture nhỏ tự sinh; hỗ trợ LAZ của PotreeConverter vẫn chờ spike #14.

Compose build backend image có PotreeConverter 2.1.1 và PDAL 2.10.2. API convert gọi PotreeConverter qua job nền. Spike #14 đã xác nhận riêng converter trên Linux đọc được LAZ: container dùng Dockerfile converter đã chuyển đổi fixture `simple.laz` (1.065 điểm, SHA-256 `87ac5d2e8edb6cd3c63f1dd1b982d76b1b3c23ca634658ac6c658e1a70e73e71`) và tạo `metadata.json`. Adapter nhận cả LAS và LAZ (#32): upload LAZ convert được, đã chạy với binary thật trong image. PotreeConverter không nén output thành LAZ. Crop dùng PDAL qua API `POST /api/pointcloud/{id}/crop` (xem phần Crop API bên dưới).

Hướng dẫn demo kèm lời thoại, chuẩn bị và phương án dự phòng: [scripts/demo.md](scripts/demo.md).

## Chạy backend foundation

Yêu cầu Python 3.11 trở lên. Từ thư mục gốc repository:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e './backend[dev]'
make lint
make test
make dev
```

Thử upload một tệp mẫu:

```bash
curl --request POST http://127.0.0.1:8000/api/upload \
  --form 'file=@sample.las'
```

Phản hồi `201 Created` chứa point-cloud resource (`id`, `filename`, `status: "uploaded"`, `metadata`). Server kiểm tra phần mở rộng `.las`/`.laz` và chữ ký `LASF` ở đầu tệp.

Mọi lỗi dùng chung một schema:

```json
{"error": {"code": "INVALID_POINT_CLOUD", "message": "...", "requestId": "req_...", "details": {}}}
```

| Status | `error.code` | Khi nào |
|---|---|---|
| 413 | `FILE_TOO_LARGE` | Vượt `APP_MAX_UPLOAD_BYTES` |
| 415 | `UNSUPPORTED_FILE_TYPE` | Không phải `.las`/`.laz` |
| 422 | `INVALID_POINT_CLOUD` | Sai chữ ký LAS, tệp rỗng hoặc quá ngắn |
| 422 | `VALIDATION_ERROR` | Thiếu field `file` hoặc request sai định dạng |
| 500 | `INTERNAL_ERROR` | Lỗi không dự đoán; không lộ chi tiết nội bộ |
| 503 | `OBJECT_STORE_UNAVAILABLE` | MinIO/S3 không truy cập được hoặc từ chối yêu cầu lưu trữ |

Sau khi upload, gọi `POST /api/pointcloud/{id}/convert` để tạo job convert (`202`, trả `Job` ở trạng thái `queued`) rồi poll `GET /api/job/{id}` tới khi `state` là `succeeded` hoặc `failed`. Job chạy nền trong tiến trình backend và lưu trong bộ nhớ nên mất khi restart; job cũng không bị xoá nên bộ nhớ tăng dần (chấp nhận được ở MVP). Kết quả ghi vào `<APP_STORAGE_ROOT>/converted/<id>/`. Gọi lại convert khi đã có kết quả hoặc job đang chạy trả `409 CONFLICT`, trừ khi gửi `{"force": true}`.

`GET /api/pointcloud/{id}` trả tên file gốc (đã bỏ đường dẫn), metadata đọc từ header LAS (`pointCount`, `bounds`, `crs`) và `status`: `converting` khi có job convert đang chạy, `ready` khi đã có kết quả, `failed` khi job gần nhất lỗi và chưa có kết quả, còn lại là `uploaded`. Khi `ready`, `viewerUrl` trỏ tới `/api/pointcloud/{id}/viewer/metadata.json`; mọi file trong kết quả convert được phục vụ dưới `/api/pointcloud/{id}/viewer/…` (hỗ trợ Range cho octree). Đường dẫn thoát khỏi thư mục kết quả hoặc đi qua symlink trả `404`. Tên file và metadata được lưu ở `<APP_STORAGE_ROOT>/metadata/<id>.json`, nên còn sau khi backend restart; file upload từ trước khi có bản ghi này trả `404`.

`GET /api/pointcloud/{id}/download` stream file LAS/LAZ với tên gốc trong `Content-Disposition` và `application/octet-stream`; chỉ point cloud `ready` mới tải được. Trả `409 CONFLICT` nếu chưa sẵn sàng, `404 NOT_FOUND` nếu không tồn tại và `410 GONE` nếu file đã mất.

Converter là PotreeConverter chạy qua `PotreeConverterProcessor`; mặc định dùng `POTREE_CONVERTER_PATH` (đã đặt trong image), có thể ghi đè bằng `APP_POTREE_CONVERTER_PATH`; dùng `APP_JOB_TIMEOUT_SECONDS` (mặc định 600) và `APP_JOB_WORKERS` (mặc định 1) để chỉnh timeout và số job chạy song song. `PdalCropProcessor` dùng `APP_PDAL_PATH` (trong image trỏ tới wrapper cấu hình thư viện PDAL). Lỗi của chính converter (crash, timeout, thiếu binary) kết thúc job `failed` với `INTERNAL_ERROR`; file đầu vào bị từ chối kết thúc với `INVALID_POINT_CLOUD`.

**Dataset kết quả (S3-Q2).** Kết quả của một job dẫn xuất (ví dụ crop) là dataset riêng: có ID `pc_…` mới, có bản ghi metadata riêng, và `sourceId` trỏ về dataset gốc (dataset upload có `sourceId: null`). `DatasetService.create_result(source_id, filename, metadata, converted)` tạo nó từ thư mục viewer-ready; ID mới được cấp ở đây, nên job crop chỉ cần trả ID này làm `resultId`. Lỗi khi truy cập:

| Tình huống | Detail và file viewer |
|---|---|
| ID chưa từng có | `404 NOT_FOUND` |
| Có bản ghi nhưng dữ liệu đã mất: kết quả không còn thư mục viewer, hoặc upload chưa convert mà file gốc đã bị xoá | `410 GONE` |
| Upload chưa convert (còn file gốc) | detail `200` với `status: uploaded`; file viewer `404` |
| File không có trong kết quả còn nguyên | `404 NOT_FOUND` |

Frontend coi `GONE` như "không tìm thấy" (kind `notFound`) với thông báo riêng.

PotreeConverter báo phần trăm tiến độ trong lúc xử lý; backend đưa giá trị đó vào `Job.progress` để UI polling hiển thị. Giá trị `100` chỉ xuất hiện khi kết quả đã được publish thành công; `null` vẫn được dùng nếu processor không cung cấp tiến độ đo được.

Có thể xem tài liệu tương tác tại `http://127.0.0.1:8000/docs`.

## Chạy frontend

Yêu cầu Node.js `^22.18.0` hoặc `>=24.12.0`. Từ thư mục `frontend/`:

```bash
npm install
npm run dev        # http://localhost:5173, route /upload và /viewer/:id
npm run lint
npx prettier --check src e2e/*.ts
npm run api:generate
git diff --exit-code -- src/api/generated
npm run typecheck
npm test
npm run build
```

Đặt `VITE_API_BASE_URL` (xem `.env.example`) để trỏ tới backend; mặc định `http://127.0.0.1:8000`.

**Đăng nhập:** mọi trang trừ `/login` cần đăng nhập. Chưa đăng nhập thì ứng dụng chuyển tới `/login?next=<trang đang mở>` và quay lại đúng trang đó sau khi đăng nhập; chỉ nhận `next` là đường dẫn trong cùng site. Khi một request bị trả 401 (phiên hết hạn hoặc tài khoản đăng nhập ở nơi khác) ứng dụng cũng chuyển tới trang đăng nhập (`ended=1`). Ở môi trường dev, `npm run dev` chuyển tiếp `/api` tới `http://127.0.0.1:8000` nên cookie phiên đi cùng; chạy với `VITE_API_BASE_URL=` (rỗng) để dùng đường này. `useProjectLock(projectId)` giữ khoá dự án (heartbeat mỗi 60 giây, tự trả khi rời trang); viewer chỉ đọc nên không gọi API khoá.

## Test E2E (S2-D4, #22)

`frontend/e2e/measure.spec.ts` chạy trên Chromium thật: upload `.las` → chờ convert → mở `/viewer/:id` → bật Measure, chọn hai điểm trên point cloud → kiểm tra X/Y/Z, Distance/Horizontal/Vertical khớp với From/To → xoá phép đo và xác nhận không có request ghi nào.

```bash
cd frontend
../scripts/fetch-potree.sh                       # một lần: Potree vào public/potree
npx playwright install chromium                 # một lần: tải trình duyệt
npm run test:e2e                                # tự chạy Vite dev server
```

CI chạy các bước backend `make lint` và `make test`; frontend chạy lint, Prettier,
kiểm tra client sinh từ OpenAPI, typecheck, unit test, build và Playwright. Workflow
build riêng hai Docker image; kiểm tra commit message và cấu trúc repo vẫn do
`repository-policy.yml` đảm nhiệm.

- **Backend được mock**, không cần Docker hay PotreeConverter: Playwright chặn `/api/*` và trả metadata, job và các file viewer. Test kiểm tra hành vi của trình duyệt, không kiểm tra converter (đã có test backend riêng).
- **Octree fixture** (`frontend/e2e/fixtures/potree/`, khoảng 32 KB) là lưới 40 × 40 điểm trên mặt phẳng dốc 0,1 m/m, sinh bằng `python scripts/generate-potree-fixture.py`. Khi đổi script, sinh lại và commit ba file.
- WebGL chạy bằng SwiftShader nên không cần GPU. Vitest bỏ qua thư mục `e2e/`.
- Chưa có workflow CI cho frontend, nên test này chưa chạy tự động trên PR.

## Spike #6: Potree trong Vue/Vite

**Kết luận: tiếp tục với Potree 1.8.2.** Adapter mount/dispose chạy được trong Vite dev và production build. Viewer render được cả output PotreeConverter 2.x (`metadata.json`) lẫn định dạng 1.x (`cloud.js`).

- **Ref Potree:** release chính thức [1.8.2](https://github.com/potree/potree/releases/tag/1.8.2), file `Potree_1.8.2.zip`, SHA-256 `c140a8bce0ce129de762fbc0fd3ba7c21120ffd36d423dd2755abb39f32aebe5`.
- **Cách build:** Potree không có package npm chính thức. `potree.js` là classic script: nó gán `window.Potree` và tìm `workers/` qua `document.currentScript`, nên không bundle bằng Vite được. Chạy `./scripts/fetch-potree.sh` từ thư mục gốc. Script tải release đã pin checksum và copy phần cần thiết (khoảng 22 MB) vào `frontend/public/potree/`. Thư mục này nằm trong `.gitignore` và ESLint bỏ qua nó. Vite phục vụ thư mục này ở `/potree/` khi dev và copy nguyên vào `dist/` khi build. `potree.js` cần các global jQuery, BinaryHeap, TWEEN và proj4. Bản release có sẵn các thư viện này, và script copy chúng vào `public/potree/libs/`.
- **Adapter:** `frontend/src/features/viewer/potreeViewer.ts`.
  - `loadPotree()` chèn các script theo đúng thứ tự, mỗi script chỉ một lần.
  - `mountPotreeViewer(element, url)` tạo `Potree.Viewer` trong `element`, nạp point cloud rồi `fitToScreen()`.
  - `dispose()` dừng render loop (`setAnimationLoop(null)`), gọi `dispose()` và `forceContextLoss()` trên renderer, rồi xoá DOM mà Potree đã thêm vào. Potree 1.8.2 không tự có bước dispose này. Nếu point cloud nạp xong sau khi đã dispose thì adapter bỏ qua.
  - Component Vue gọi mount trong `onMounted` và gọi dispose trong `onBeforeUnmount`. Việc gắn adapter vào `ViewerPage` thuộc #15 (S2-Q1).
- **Bằng chứng:**
  - Ba unit test cho adapter (`__tests__/potreeViewer.spec.ts`).
  - Chạy thử trên Chromium 131 headless (Playwright, WebGL qua SwiftShader), nạp hai nguồn:
    - Mẫu `lion_takanawa` (định dạng 1.x) có trong release.
    - Output PotreeConverter 2.1.1 Linux của một file LAS 135 KB.
  - Cả hai đều render ra point cloud sau khoảng 4 giây.
  - Sau 6 lần mount/dispose: không còn canvas nào, 6/6 WebGL context của viewer đã bị huỷ, không còn `requestAnimationFrame` nào chạy, script Potree chỉ được nạp một lần và console không có lỗi.
- **Hạn chế cần xử lý ở các task sau:**
  - `Potree.loadPointCloud` không reject khi URL sai (chỉ `console.error`), nên phía gọi cần timeout hoặc kiểm tra URL trước.
  - Potree dựa vào global (`window.Potree`, `$`).
  - `frontend/Dockerfile` đã chạy `fetch-potree.sh` (S3-Q4), nên viewer dùng được trong Compose.
- **Khi nào đổi hướng:** nếu sau này phải bỏ global hoặc Potree 1.8.2 gặp lỗi không sửa được thì cân nhắc [`potree-core`](https://www.npmjs.com/package/potree-core) (ESM, bundle được bằng Vite). Đổi lại, nhóm phải tự làm công cụ đo và cắt mà Potree 1.8.2 đã có sẵn cho S2/S3.

## Spike #25: Tọa độ viewer → world

**Kết luận:** với output PotreeConverter 2.1.1 và Potree 1.8.2, điểm trong octree ở local frame; transform `matrixWorld` của point cloud đưa điểm về world frame. `Potree.Utils.getMousePointCloudIntersection()` trả `location` đã được chuyển sang world frame, vì vậy không cộng offset lần nữa vào kết quả pick.

Với một điểm LAS có tọa độ nguyên `r`, scale `s` và header offset `h`:

```text
p_las   = r * s + h
p_local = p_las - o
p_world = M_cloud_world * (p_local, 1)
```

`o` là `offset` trong `metadata.json` của PotreeConverter, không nhất thiết bằng LAS header offset. Với point cloud chỉ có translation và không có parent transform, công thức tương đương `p_world = p_local + o`.

- **CRS:** fixture dùng GeoTIFF VLR (record 34735) khai báo `EPSG:32648` — WGS 84 / UTM zone 48N, đơn vị mét. Backend đọc CRS này từ LAS upload metadata. `metadata.json` do converter tạo có `projection` rỗng, kể cả khi chạy với `--projection`; viewer không tự reprojection và không thể lấy CRS từ output Potree này. Giữ CRS từ metadata dataset riêng, không suy ra CRS chỉ từ tọa độ.
- **Ví dụ kiểm chứng:** fixture có scale `(0.01, 0.01, 0.01)`, LAS header offset `(500000, 2000000, 100)` và hai điểm nguyên `(125, 250, 75)`, `(425, 650, 1275)`. Tọa độ LAS/world lần lượt là `(500001.25, 2000002.5, 100.75)` và `(500004.25, 2000006.5, 112.75)`. Converter ghi `offset = (500001.25, 2000002.5, 100.75)`; Potree nạp hai điểm local `(0, 0, 0)` và `(3, 4, 12)`, đặt translation của `matrixWorld` bằng offset đó, rồi pick trả tọa độ world như trên. Khoảng cách là `13 m` (ngang `5 m`, đứng `12 m`).
- **Cách xác minh:** chuyển fixture bằng PotreeConverter 2.1.1, nạp `metadata.json` bằng Potree 1.8.2 trong Vite, rồi so sánh `pointcloud.position`/`matrixWorld` và các position trong octree với tọa độ đã biết. `measurement.spec.ts` kiểm tra phép cộng/trừ offset và tính bất biến của khoảng cách; `test_las_metadata.py` kiểm tra việc đọc EPSG từ GeoTIFF VLR.
- **Lưu ý:** converter metadata có thể pad `boundingBox`; không dùng góc bounding box để kết luận tọa độ điểm cực đại. Ví dụ trên lấy vị trí thực từ position attribute của octree.

## Điều khiển viewer (S2-Q1)

Trang `/viewer/:id` mount viewer Potree qua `ViewerCanvas.vue` và có thanh điều khiển `ViewerControls.vue`:

- Camera: kéo chuột trái để xoay, chuột phải để pan, lăn chuột để zoom (orbit controls mặc định của Potree); nút **Reset view** đưa camera về toàn bộ point cloud.
- **Point size** và **Color** (RGB, Elevation, Intensity, Classification) chỉ đổi material của point cloud đã nạp, không convert hay tải lại dữ liệu.
- Màu mặc định: RGB nếu file có màu thật (giá trị `rgb` > 0); nếu không (ví dụ LiDAR NSW, `rgb` toàn 0) thì dùng Classification khi có thuộc tính `classification` thay đổi, còn lại dùng Elevation, và tuỳ chọn RGB bị vô hiệu. Chế độ Classification hiển thị chú giải các lớp ASPRS chuẩn với màu mặc định của Potree.
- Viewer nạp `/api/pointcloud/:id/viewer/metadata.json`; cần chạy `./scripts/fetch-potree.sh` một lần để có `frontend/public/potree/`.

## Công cụ Measure (S2-D1)

Trang `/viewer/:id` có nút **Measure**. Khi bật, con trỏ trên viewer thành chữ thập và một cú **click** (không kéo) chọn điểm point cloud dưới con trỏ; kéo chuột vẫn xoay/pan camera như bình thường.

- Chọn **1 điểm**: panel hiển thị tọa độ world X/Y/Z.
- Chọn **2 điểm**: panel hiển thị khoảng cách, phần ngang (XY) và phần đứng (Z), cùng tọa độ hai điểm; viewer vẽ marker, đường nối và nhãn. Điểm thứ 3 bắt đầu phép đo mới.
- **Clear measurement** luôn hỏi xác nhận (**Delete** / **Keep**; focus bàn phím vào **Keep**). Trong lúc hỏi, click trên viewer bị bỏ qua. Công cụ chỉ đọc dữ liệu: không có request ghi nào được gửi.
- Đơn vị lấy từ CRS của dataset: `m` cho UTM/Web Mercator, `units` nếu CRS không rõ. Với CRS địa lý (ví dụ EPSG:4326) tọa độ là độ nên panel từ chối hiển thị khoảng cách thẳng.

Cách hoạt động: `potreeViewer.ts` là chỗ duy nhất gọi Potree. `enableMeasure` dùng `Potree.Utils.getMousePointCloudIntersection`; vị trí trả về đã nhân `matrixWorld` của point cloud nên là tọa độ world theo công thức ở phần spike #25. Phép tính khoảng cách nằm trong `features/measure/measurement.ts`; marker được chiếu về pixel bằng `projectToScreen` (tính bằng double, không qua buffer 32-bit) và đặt lại sau mỗi frame. Chỉ chọn điểm trên điểm point cloud, không nội suy giữa các điểm, nên độ chính xác phụ thuộc mật độ điểm và point budget.

Checklist thủ công cho viewer và Measure (kèm mẫu bản ghi bằng chứng) nằm ở [frontend/MANUAL_CHECKLIST.md](frontend/MANUAL_CHECKLIST.md).

## Tải Point Cloud (S3-P4)

Trong panel **Metadata** ở trang `/viewer/:id`, bấm **Download LAS/LAZ** để tải file gốc bằng tên file đã upload. Nút chỉ bật khi point cloud ở trạng thái `ready`; nếu tải thất bại do mạng, trạng thái hoặc lỗi trình duyệt, panel hiện thông báo lỗi thay vì báo thành công.

## Chọn vùng Crop (S3-Q1)

Trang `/viewer/:id` có panel **Crop region**. Bấm **Pick region**, click hai góc đối diện của vùng trong viewer (dùng cùng cơ chế chọn điểm với Measure, nên Measure và Crop không bật cùng lúc), hoặc gõ sáu giá trị Min/Max X/Y/Z. Kết quả là `{minX, minY, minZ, maxX, maxY, maxZ}` theo **tọa độ world**, đúng schema `Bounds` trong `openapi.yaml`, hiển thị trong panel và vẽ thành hộp 3D trên viewer. Nút **Clear** xoá vùng.

- Hai điểm chọn nằm trên bề mặt point cloud nên chiều cao (Z) lấy từ `metadata.bounds` của dataset; có thể sửa tay.
- `features/crop/cropBounds.ts` là các hàm thuần: `normalizeBounds` (đảo min/max khi kéo ngược), `isEmpty` (vùng không có diện tích X hoặc Y; chiều cao 0 vẫn hợp lệ vì dataset phẳng), `clampToDatasetBounds` (cắt vào `metadata.bounds`; chỉ chạm cạnh không tính là giao), `resolveCropBounds` (gộp các bước trên, trả `INVALID`, `EMPTY` hoặc `OUTSIDE_DATASET`). Crop API và UI nên dùng chung các hàm này.
- Giá trị `bounds` đầu ra là `useCropSelection().bounds` (null khi chưa có vùng hợp lệ); #31 đọc giá trị này.
- Giả định theo kết luận #25: điểm chọn đã là world (đã cộng offset), và `metadata.bounds` từ header LAS cũng là world nên so sánh trực tiếp. Đã xác minh trên Potree 1.8.2 thật với fixture E2E (offset UTM 500000/2000000, #86): hai điểm chọn cho X/Y của vùng crop khớp đúng tọa độ Measure đọc được, Z lấy theo dải của dataset, và chọn góc theo thứ tự ngược cho cùng một hộp.
- Chưa kéo thả hộp trực tiếp trong viewer; chọn bằng hai click hoặc nhập số.

## Crop API (S3-D2)

`POST /api/pointcloud/{id}/crop` với body `{"bounds": {minX..maxZ}, "outputFormat": "laz"}` (tọa độ world, `outputFormat` là `las` hoặc `laz`, mặc định `laz`) trả `202` và một job `crop`. Poll `GET /api/job/{id}` như convert.

- **Kiểm tra trước khi tạo job** (không job, không file nào được tạo nếu bị từ chối): `404` nếu không có point cloud, `410` nếu dữ liệu đã mất, `409` nếu point cloud không có file để crop, `422 VALIDATION_ERROR` nếu min lớn hơn max, vùng không có diện tích X/Y (cho phép chiều cao 0), vùng không chạm point cloud (chỉ chạm cạnh không tính), giá trị không phải số hữu hạn (`NaN`, `Infinity`, boolean, chuỗi) hoặc có trường lạ. Luật giống viewer (`cropBounds.ts`), nằm ở `app/services/crop_bounds.py`.
- **Job:** PDAL crop file gốc → nếu không còn điểm nào thì job `failed` với `EMPTY_RESULT` → PotreeConverter convert file đã crop cho viewer → tạo point cloud mới (`resultId`) có `sourceId` trỏ về bản gốc, tên `<tên gốc>-crop.<định dạng>`, metadata đọc từ file đã crop. File LAS/LAZ đã crop được lưu cùng kết quả nên có thể tải về (#37) hoặc crop tiếp. Bản gốc không bị đổi.
- **Lỗi:** `INVALID_POINT_CLOUD` (file đầu vào bị từ chối), `INTERNAL_ERROR` (PDAL/converter lỗi hoặc timeout; output của tiến trình được ghi log, không trả cho client), `EMPTY_RESULT`. Job lỗi không để lại upload, record hay file viewer nào.
- **Progress:** tới 40 trong lúc crop, phần còn lại theo tiến độ convert; `100` chỉ khi kết quả đã được đăng ký. Timeout dùng chung `APP_JOB_TIMEOUT_SECONDS`.

## Gửi yêu cầu crop (S3-D1)

Sau khi chọn vùng trong panel **Crop region**, panel **Crop** gửi vùng đó tới `POST /api/pointcloud/{id}/crop`:

- Chọn định dạng đầu ra **LAZ** (mặc định, có nén) hoặc **LAS**, rồi bấm **Crop point cloud**. Nút bị khoá cho tới khi có vùng hợp lệ; vùng rỗng hoặc nằm ngoài point cloud hiện lỗi và không được gửi.
- `bounds` gửi đi là tọa độ world, đúng hộp hiển thị ở panel (đã sắp lại min/max và cắt theo point cloud).
- Panel theo dõi job (`queued`, `running` kèm %, `succeeded`, `failed`). Khi xong có link mở point cloud mới (`resultId`); point cloud gốc không đổi.
- Thông báo lỗi lấy theo `error.code` cố định, không hiển thị text từ server. **Try again** chỉ hiện khi thử lại có ích (lỗi mạng hoặc lỗi server), không hiện cho `409` (point cloud chưa sẵn sàng) hay `422` (vùng không hợp lệ).

## Mở kết quả crop trong viewer (S3-Q3)

Link **Open the cropped point cloud** mở `/viewer/<resultId>`. Kết quả là point cloud bình thường (đã convert, `status: ready`), nên viewer, Metadata, Measure, Crop và Download dùng được như với file upload, kể cả crop tiếp.

- Vue Router dùng lại cùng trang viewer khi chỉ đổi `id`, nên khi đổi point cloud trang xoá vùng crop, các góc đang chọn và phép đo của point cloud trước; nếu không, hộp crop cũ sẽ được vẽ và gửi đi trên kết quả.
- Panel **Metadata** của kết quả có dòng **Cropped from** với link về point cloud gốc (`sourceId`); file upload không có dòng này.

## API contract và mock

`openapi/openapi.yaml` là nguồn sự thật cho API (upload, metadata, convert, job và schema lỗi dùng chung). Mock server và client TypeScript đều được sinh từ file này. Từ thư mục `frontend/`:

```bash
npm run mock          # mock server http://127.0.0.1:4010, trả về các example trong spec
npm run lint:openapi  # kiểm tra spec hợp lệ
npm run api:generate  # sinh lại client vào src/api/generated (không sửa tay)
```

Muốn xem response lỗi từ mock, gửi header `Prefer: code=404` (hoặc mã khác có trong spec). Đổi API thì sửa spec trước, chạy `api:generate` và commit cả file sinh ra; test backend sẽ báo lỗi nếu route upload lệch khỏi spec.

## Làm việc với Git

1. Tạo issue có acceptance criteria và estimate.
2. Tạo branch ngắn hạn: `feat/<issue#>-<short-desc>`.
3. Cài hook local theo [hướng dẫn hook](scripts/README.md), rồi tạo commit Conventional Commit nhỏ.
4. Mở Draft PR sớm, tự review diff, chờ CI và một approval.

## Dữ liệu point cloud mẫu

Tạo fixture LAS tổng hợp để thử upload/viewer mà không tải dữ liệu ngoài hoặc commit file point cloud:

```bash
python scripts/generate-sample-las.py
```

File `data/sample/demo.las` có 5 điểm, CRS EPSG:32648 và kích thước dưới 1 KB; dùng `--output <path>` để chọn đường dẫn khác. File LAS/LAZ được Git-ignore. Xem [scripts/README.md](scripts/README.md) để biết cách kiểm tra fixture.

## Cấu trúc

```text
frontend/     Vue 3 + TypeScript + Vite shell
backend/      FastAPI upload foundation
openapi/      OpenAPI contract (nguồn sự thật cho mock và client)
data/sample/  Chỉ dữ liệu mẫu nhỏ, đã được phép phân phối
scripts/      Validation, bootstrap và automation an toàn
.github/      Template và CI policy
```
