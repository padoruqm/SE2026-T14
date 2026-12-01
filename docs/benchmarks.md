# Benchmark hiệu năng viewer

Tài liệu này mô tả bộ dữ liệu benchmark, cách đo lặp lại được và kết quả. Script nằm ở `frontend/bench/`. Dữ liệu điểm **không** được commit.

## Bộ dữ liệu

Tất cả là tile 2×2 km của NSW Spatial Services (ELVIS, ICSM Classification Level 3), CRS **EPSG:28356** (GDA94 / MGA zone 56, độ cao AHD71). Kích thước tăng dần, và tất cả nằm trong giới hạn upload khi chạy benchmark (xem [Chạy benchmark](#chạy-benchmark)).

| ID | Tile | Nguồn | Kích thước file | Số điểm | Ghi chú |
| --- | --- | --- | --- | --- | --- |
| B1 | `Sydney201304-LID1-C3-AHD_3386238_56_0002_0002.laz` | NSW Spatial Services, Sydney 2013-04 (ALS) | 12,5 MB (LAZ) | 4 208 208 | Có trên máy đo, đã đo |
| B2 | Tile Sydney 2013 nhỏ nhất của bộ Kurnell–Salmon Haul | NSW Spatial Services, 2013 | *(điền khi đo)* | ≈ 2,4 M | Dữ liệu ở máy host `E:\SE2026-T14-data` |
| B3 | Tile Sydney 2013 lớn nhất của bộ trên | NSW Spatial Services, 2013 | *(điền khi đo)* | ≈ 8,3 M | như trên |
| B4 | `Sydney202004-LID1-C3-AHD_3386238_56_0002_0002.laz` (cùng vị trí với B1) | NSW Spatial Services, Sydney 2020-04 (ALS80 SN8266, ≥ 4 điểm/m²) | *(điền khi đo)* | ≈ 28–30 M | như trên |

B1 và B4 cùng một ô lưới (3386238) ở hai đợt bay, nên so sánh được trực tiếp ảnh hưởng của mật độ điểm. Tên file chính xác và kích thước của B2–B4 được điền khi chạy benchmark trên máy có dữ liệu.

## Đo những gì

Mỗi dataset được mở trong một browser context mới (không cache HTTP, không còn trạng thái của lần trước), lặp `BENCH_RUNS` lần (mặc định 3), và bảng lấy trung vị.

| Chỉ số | Cách đo |
| --- | --- |
| First points (ms) | Thời gian từ lúc bắt đầu điều hướng tới `/viewer/{id}` (`performance.now()`, gốc là navigation start) đến frame đầu tiên mà `Potree.lru.numPoints > 0`, nghĩa là node đầu tiên đã được tải, giải mã và hiển thị. Bao gồm nạp trang, nạp `potree.js` và `metadata.json`. |
| Settled (ms) | Lần cuối số điểm đã tải thay đổi, khi `Potree.numNodesLoading` về 0 và đứng yên 2 s. Viewer dùng point budget 1 000 000. |
| Points loaded | Số điểm trong các node đã tải (`Potree.lru.numPoints`) lúc settled. Đây là phần LOD hiển thị, không phải toàn bộ tile. |
| Idle FPS | Số `requestAnimationFrame` mỗi giây trong 5 s khi camera đứng yên. |
| Orbit FPS | Như trên, trong 8 s kéo chuột trái theo vòng tròn trên canvas (camera quay, Potree vẽ lại và tải thêm node). |
| JS heap (MB) | `Runtime.getHeapUsage().usedSize` qua DevTools protocol, ngay sau `HeapProfiler.collectGarbage`. |
| Point buffers (MB) | Tổng `byteLength` của các thuộc tính geometry (position, rgba, intensity, …) của mọi node trong `Potree.lru`. Các typed array này nằm **ngoài** V8 heap nên JS heap không tính chúng. Đây là phần bộ nhớ lớn nhất của viewer. |

FPS bị giới hạn bởi vsync (60 Hz trên máy đo), nên 60 nghĩa là "không bị nghẽn". Script cũng ghi tên GPU (WebGL `UNMASKED_RENDERER`) vào kết quả để biết máy có dùng GPU thật hay không.

## Chạy benchmark

1. Chạy stack thật với giới hạn upload đủ lớn cho tile 2020:

   ```sh
   APP_MAX_UPLOAD_BYTES=1073741824 FRONTEND_PORT=5180 docker compose up -d --build
   ```

   Script upload thẳng vào backend (`BENCH_API_URL`, mặc định `http://127.0.0.1:8000`), không qua nginx (nginx giới hạn 110 MB).

2. Tạo file danh sách dataset, ví dụ `bench-datasets.json` (đừng commit nó):

   ```json
   [
     { "name": "B1 2013 3386238", "file": "/data/Sydney201304-LID1-C3-AHD_3386238_56_0002_0002.laz" },
     { "name": "B4 2020 3386238", "file": "/data/Sydney202004-LID1-C3-AHD_3386238_56_0002_0002.laz" }
   ]
   ```

   Một mục có `file` được upload và convert ở lần chạy đầu. Các lần sau dùng lại point cloud `ready` có cùng tên file. Có thể dùng `{ "name": …, "id": "pc_…" }` cho point cloud đã có sẵn.

3. Chạy:

   ```sh
   cd frontend
   npx playwright install chromium
   BENCH_BASE_URL=http://127.0.0.1:5180 BENCH_DATASETS=../bench-datasets.json npm run bench -- load
   ```

   Thêm `BENCH_HEADED=1` để mở cửa sổ thật, hoặc `BENCH_RUNS=5` để lặp nhiều hơn. Kết quả thô (mọi lần chạy, kèm thông tin máy) được lưu ở `frontend/bench/results/*.json` (git-ignored), và bảng Markdown in ra cuối log để dán vào mục dưới.

## Kết quả

### Máy đo: MacBook Pro M1 Pro, 2026-12-01

- CPU Apple M1 Pro (8 nhân), RAM 16 GB, macOS 14 (Darwin 23.6.0, arm64)
- Chromium 131.0.6778.33 (Playwright 1.49.1), headless, viewport 1600×900
- GPU: ANGLE (Apple, Apple M1 Pro, OpenGL 4.1)
- Backend và frontend chạy bằng `docker compose` trên cùng máy (image amd64 chạy giả lập)

Trung vị của 3 lần chạy:

| Dataset | Points | First points (ms) | Settled (ms) | Points loaded | Idle FPS | Orbit FPS | JS heap (MB) | Point buffers (MB) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| B1 2013 3386238 | 4.21 M | 335 | 1204 | 0.60 M | 60 | 59.9 | 30.6 | 30 |
| B2 | | | | | | | | |
| B3 | | | | | | | | |
| B4 | | | | | | | | |

Nhận xét cho B1: điểm đầu tiên hiện sau khoảng 0,3 s, và LOD ban đầu (0,6 M điểm trong 90 node, khoảng 30 MB buffer) tải xong trong khoảng 1,2 s. FPS giữ ở mức vsync cả khi xoay camera. Các dòng B2–B4 cần chạy trên máy có dữ liệu NSW đầy đủ.

## Memory test: mở và đóng lặp lại

### Cách đo

`frontend/bench/memory.bench.ts` chọn dataset lớn nhất trong `BENCH_DATASETS`. Script mở và đóng viewer `BENCH_CYCLES` lần (mặc định 10) **trong cùng một trang**, chuyển route bằng `history.pushState` như khi người dùng bấm link. Nhờ vậy nếu có rò rỉ, nó sẽ tích luỹ dần chứ không bị một lần tải lại trang xoá đi. Ở mỗi chu kỳ:

1. Mở `/viewer/{id}`, chờ settled, ép GC rồi ghi JS heap, số node đã tải và kích thước point buffer.
2. Quay về `/upload`, chờ 1 s cho các request và decode đang chạy xong, ép GC rồi ghi lại các số đó.

Test thất bại khi:
- JS heap lúc đóng ở chu kỳ cuối lớn hơn chu kỳ đầu quá `BENCH_MAX_HEAP_GROWTH_MB` (mặc định 10 MB), hoặc
- sau khi đóng vẫn còn node hoặc point buffer.

```sh
cd frontend
BENCH_BASE_URL=http://127.0.0.1:5180 BENCH_DATASETS=../bench-datasets.json npm run bench -- memory
```

### Rò rỉ tìm thấy và cách sửa

Lần chạy đầu cho thấy heap lúc đóng tăng **tuyến tính khoảng 5,7 MB mỗi chu kỳ** (30,5 MB lên 82,4 MB sau 10 lần). Mỗi viewer đã đóng còn giữ 30 MB point buffer, tối đa khoảng 90 MB. Mình truy theo heap snapshot (DevTools protocol, đường retainer ngắn nhất từ GC root tới `Potree.Viewer`) và tìm ra năm chỗ giữ viewer cũ lại. Tất cả đều là trạng thái toàn cục của Potree 1.8.2. Đã sửa trong `dispose()` của `frontend/src/features/viewer/potreeViewer.ts`:

| Retainer | Sửa |
| --- | --- |
| `forceContextLoss()` phát `webglcontextlost`, và listener của Potree chạy `console.log(event)`. Console giữ event, event giữ canvas, rồi tới InputHandler và Viewer. | Một listener capture trên canvas chặn event này trước listener của Potree. |
| `DeviceOrientationControls` gắn listener lên `window` (`deviceorientation…`, `orientationchange`) và `initDragAndDrop` gắn lên `<body>` (`dragenter`, `dragover`, `drop`). Không listener nào được gỡ. | `recordGlobalListeners` ghi lại mọi listener được thêm vào `window`, `document` và body trong lúc `new Potree.Viewer()` chạy, rồi gỡ chúng khi dispose. |
| `Potree.lru` (cache node toàn cục) giữ node đã giải mã của viewer đã đóng cho tới khi viewer khác cần chỗ. | `Potree.lru.disposeDescendants(pointcloud.pcoGeometry.root)` |
| `Potree._pointcloudTransformVersion`, một `Map` toàn cục dùng point cloud làm key, không bao giờ xoá. | Xoá entry của point cloud |
| Worker rảnh trong `Potree.workerPool` giữ `onmessage` cuối cùng, mà closure của nó giữ node đã giải mã (xem `docs/workers.md`). | Đặt `onmessage = null` cho worker rảnh. Potree gán handler mới trước mỗi lần dùng nên việc này an toàn. |

### Kết quả

Máy đo như ở phần [Kết quả](#kết-quả). Dataset B1 (4,21 M điểm). Heap ở trang `/upload` trước lần mở đầu tiên là 1,2 MB.

| Chu kỳ | Trước khi sửa: heap khi đóng (MB) | Trước khi sửa: node còn giữ | Sau khi sửa: heap khi mở (MB) | Sau khi sửa: heap khi đóng (MB) | Sau khi sửa: node còn giữ |
| --- | --- | --- | --- | --- | --- |
| 1 | 30,5 | 90 | 30,8 | 24,6 | 0 |
| 2 | 36,4 | 180 | 30,9 | 24,7 | 0 |
| 3 | 42,4 | 270 | 31,1 | 24,9 | 0 |
| 5 | 53,9 | 270 | 31,4 | 25,1 | 0 |
| 10 | 82,4 | 270 | 32,0 | 25,8 | 0 |

Sau khi sửa, heap khi đóng chỉ tăng 1,2 MB qua 10 chu kỳ. Một lần chạy 30 chu kỳ cho thấy nó chững lại ở khoảng 26 MB (chu kỳ 15: 25,9; chu kỳ 30: 26,2). Không còn `Potree.Viewer` nào sống sau khi đóng, và point buffer về 0. Khoảng 24 MB còn lại là chi phí một lần: `potree.js`, three.js và shader đã biên dịch. Chúng được nạp một lần cho cả phiên (`loadPotree()`), không phải rò rỉ.
