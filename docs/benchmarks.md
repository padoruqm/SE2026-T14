# Benchmark hiệu năng viewer

Tài liệu này mô tả dữ liệu đo, cách đo lặp lại được, và kết quả. Script nằm trong `frontend/bench/`. Dữ liệu điểm **không** được commit. Mục tiêu hiệu năng và phần tóm tắt bằng chứng nằm ở [`performance.md`](performance.md).

Mọi số liệu dưới đây đo ngày **15/12/2026** trên [máy đo](#máy-đo) của nhóm.

## Dữ liệu

Nhóm đo trên một tile thật: `Sydney201304-LID1-C3-AHD_3386238_56_0002_0002.laz` (NSW Spatial Services, Sydney 04/2013, EPSG:28356, LAS 1.2, 4.208.208 điểm, 11,9 MiB). Từ tile này dựng ba site hình chữ nhật, cỡ khác nhau:

| ID | Vùng (EPSG:28356) | Số điểm sau khi cắt | Octree |
| --- | --- | --- | --- |
| S1 Sydney whole tile | E 338010–339990, N 6238010–6239990 (gần hết tile) | 4.129.285 | 138 MiB |
| S2 Sydney 1400 m | E 338300–339700, N 6238300–6239700 | 2.068.442 | 70 MiB |
| S3 Sydney 600 m | E 338700–339300, N 6238700–6239300 | 261.208 | 9 MiB |

Octree không nén (PotreeConverter không bật Brotli), khoảng 35 byte mỗi điểm. Chưa đo tile lớn hơn 4,2 triệu điểm hay site gồm nhiều tile, xem [giới hạn đã biết](performance.md#giới-hạn-đã-biết).

## Cách đo

Mỗi site được mở trong một browser context mới (không có HTTP cache, đã đăng nhập), lặp lại `BENCH_RUNS` lần (3). Bảng ghi trung vị.

| Chỉ số | Cách đo |
| --- | --- |
| First points (ms) | Từ lúc bắt đầu mở trang 3D của site (`/projects/{p}/sites/{s}`, `performance.now()`) đến frame đầu tiên có `Potree.lru.numPoints > 0`: node đầu tiên đã tải và giải mã. Gồm cả tải trang, kiểm tra phiên, `potree.js` và `metadata.json`. |
| Settled (ms) | Lần cuối số điểm đã tải thay đổi, khi `Potree.numNodesLoading` về 0 và giữ nguyên trong 2 giây. |
| Points loaded | Số điểm của các node đã tải (`Potree.lru.numPoints`; cache cho phép tới 2 lần budget). |
| Points visible | `numVisiblePoints` của đám mây điểm ở frame cuối (tối đa bằng point budget). |
| Idle FPS | Số frame `requestAnimationFrame` mỗi giây trong 5 giây, camera đứng yên. |
| Orbit FPS, p95 frame (ms) | Như trên, trong 8 giây kéo chuột trái theo vòng tròn (camera xoay, Potree vẽ lại và tải thêm node). p95 là phân vị 95 của khoảng cách giữa hai frame: 16,7 ms ở 60 Hz hoặc 8,3 ms ở 120 Hz nghĩa là không rớt frame. |
| JS heap (MB) | `Runtime.getHeapUsage().usedSize` qua DevTools protocol, ngay sau `HeapProfiler.collectGarbage`. |
| Point buffers (MB) | Tổng `byteLength` của các thuộc tính geometry của mọi node trong `Potree.lru`. Các typed array này nằm **ngoài** V8 heap. |

Point budget mặc định của viewer là 1.000.000. S1 và S2 lấp đầy budget ngay ở góc nhìn đầu; S3 chỉ có 0,26 triệu điểm nên không bao giờ đầy.

### Các chế độ WebGL

`BENCH_GL` chọn backend. Tên GPU (WebGL `UNMASKED_RENDERER`) được ghi kèm kết quả.

| Cách chạy | Renderer đo được trên máy này | Trần vsync |
| --- | --- | --- |
| `BENCH_GL=native` (headless) | `ANGLE (Apple, Apple M1 Pro, OpenGL 4.1)` | 60 Hz |
| `BENCH_GL=native BENCH_HEADED=1` (cửa sổ thật) | `ANGLE (Apple, ANGLE Metal Renderer: Apple M1 Pro, Unspecified Version)` | 120 Hz (màn hình ProMotion) |
| `BENCH_GL=software` (mặc định) | `ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device …), SwiftShader driver)` | không chạm tới |

Trên macOS, `native` ở chế độ headless đã dùng GPU thật. `BENCH_GL=gpu` bật ANGLE trên Vulkan, dành cho Linux. Ở chế độ này, script dừng với lỗi nếu renderer rơi về SwiftShader.

## Chạy benchmark

1. Dựng một stack riêng, không đụng tới stack demo:

   ```sh
   COMPOSE_PROJECT_NAME=se2026-t14-bench FRONTEND_PORT=15166 BACKEND_PORT=18166 docker compose up --build -d
   ```

   Đợi build image xong và máy rảnh rồi mới đo. Lượt đo GPU đầu tiên của nhóm chạy ngay sau khi build (load average 21,8) cho số lệch rõ: Settled của S1 trong cửa sổ thật là 4,6 giây, đo lại khi máy rảnh là 2,8 giây. Lượt GPU góc nhìn đầu và software trong tài liệu này đều là lượt đo lại.

2. Tạo file danh sách dữ liệu ngoài repo, ví dụ `/tmp/bench-datasets.json`:

   ```json
   [
     { "name": "S1 Sydney whole tile", "site": {
         "tiles": ["/đường/dẫn/Sydney201304-LID1-C3-AHD_3386238_56_0002_0002.laz"],
         "polygon": [[151.2462623, -33.98600217], [151.26768955, -33.9863058],
                     [151.26805165, -33.96845646], [151.24662887, -33.96815303]] } },
     { "name": "S2 Sydney 1400 m", "site": {
         "tiles": ["/đường/dẫn/Sydney201304-LID1-C3-AHD_3386238_56_0002_0002.laz"],
         "polygon": [[151.24945423, -33.98343261], [151.26460435, -33.98364727],
                     [151.26486084, -33.97102655], [151.24971296, -33.97081198]] } },
     { "name": "S3 Sydney 600 m", "site": {
         "tiles": ["/đường/dẫn/Sydney201304-LID1-C3-AHD_3386238_56_0002_0002.laz"],
         "polygon": [[151.25385657, -33.97988823], [151.26034921, -33.97998022],
                     [151.2604594, -33.97457135], [151.25396718, -33.97447938]] } }
   ]
   ```

   - `site`: tạo dự án `bench <tên>`, lấy khoá, upload tile, tạo site với `polygon` (vòng WGS84 gồm các `[lon, lat]`), build, rồi trả khoá. Lần chạy sau dùng lại site đã `ready`.
   - `file` và `id`: point cloud đứng riêng. Ứng dụng chỉ còn mở 3D theo site, nên `load` bỏ qua các mục này.

3. Chạy (trong `frontend/`, cần `../scripts/fetch-potree.sh` và `npx playwright install chromium`):

   ```sh
   export BENCH_API_URL=http://127.0.0.1:18166 BENCH_BASE_URL=http://localhost:15166
   export BENCH_USER=editor BENCH_PASSWORD=editor-demo BENCH_DATASETS=/tmp/bench-datasets.json
   BENCH_GL=native npm run bench -- load                                # GPU, headless
   BENCH_GL=native BENCH_HEADED=1 npm run bench -- load                 # GPU, cửa sổ thật
   BENCH_GL=software npm run bench -- load                              # không GPU
   BENCH_GL=software BENCH_POINT_BUDGET=300000 npm run bench -- load    # budget nhẹ
   BENCH_GL=native BENCH_ZOOM=8 npm run bench -- load                   # zoom vào giữa
   ```

4. Bài `leaks` cần một dự án có hai site đã build và một export của site lớn. Tạo trên giao diện, rồi ghi ID vào một file JSON: ID dự án và site lấy từ URL của trang 3D, ID export lấy từ URL của trang xem export. `flat` là site lớn, `small` là site nhỏ:

   ```sh
   echo '{"project":"prj_…","flat":"site_…","small":"site_…","export":"exp_…"}' > /tmp/leak-ids.json
   BENCH_GL=native BENCH_CYCLES=20 BENCH_LEAK_IDS=/tmp/leak-ids.json npm run bench -- leaks
   ```

5. Dọn: `docker compose -p se2026-t14-bench down -v`.

Biến khác: `BENCH_RUNS` (3), `BENCH_ONLY=S1,S3` (lọc theo tên), `BENCH_CYCLES` (12, ít nhất 3), `BENCH_SCENARIO=<một phần tên>` (chọn chu trình, nhiều tên cách nhau bằng dấu phẩy). Lần chạy không đo được gì thì fail: bộ lọc không khớp tên nào, danh sách rỗng, không có mục `site` nào, hoặc số lần chạy không hợp lệ. Kết quả thô kèm thông tin máy nằm ở `frontend/bench/results/*.json` (bị git bỏ qua); bảng Markdown in ở cuối log.

Benchmark có config riêng (`playwright.bench.config.ts`, `testDir: ./bench`), nên `npx playwright test` thông thường không chạy chúng.

## Máy đo

MacBook Pro của Quang, đo ngày 15/12/2026, cắm sạc:

- Apple M1 Pro: CPU 8 nhân (6 hiệu năng, 2 tiết kiệm điện), GPU 14 nhân, RAM 16 GB, màn hình 120 Hz, macOS 14.7.1
- Chromium 131.0.6778.33 (Playwright 1.49.1), viewport 1600×900
- Docker 29.6.2, máy ảo 8 CPU và 7,75 GiB RAM. Backend, MinIO và frontend chạy bằng `docker compose` trên cùng máy; trình duyệt nối qua loopback.
- **Image backend là `amd64`, nên chạy giả lập trên chip ARM.** Thời gian phía server (PDAL, PotreeConverter, phục vụ file) vì vậy không đại diện cho một server x86 thật.

## Kết quả: mở site và FPS

Trung vị của 3 lần chạy, budget 1 triệu điểm, góc nhìn đầu.

### GPU thật, headless (trần 60 Hz)

| Site | Số điểm | First points (ms) | Settled (ms) | Points visible | Idle FPS | Orbit FPS | Orbit p95 frame (ms) | JS heap (MB) | Point buffers (MB) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S1 | 4,13 M | 393 | 2425 | 1,00 M | 60 | 59,9 | 16,7 | 32,4 | 49,6 |
| S2 | 2,07 M | 414 | 2451 | 1,00 M | 60 | 59,9 | 16,7 | 32,7 | 49,4 |
| S3 | 0,26 M | 454 | 1224 | 0,26 M | 60 | 59,9 | 16,7 | 31,2 | 13,0 |

### GPU thật, cửa sổ thật (trần 120 Hz)

| Site | Số điểm | First points (ms) | Settled (ms) | Points visible | Idle FPS | Orbit FPS | Orbit p95 frame (ms) | JS heap (MB) | Point buffers (MB) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S1 | 4,13 M | 491 | 2785 | 1,00 M | 120 | 119,9 | 9,1 | 32,7 | 49,6 |
| S2 | 2,07 M | 456 | 3022 | 1,00 M | 120 | 120 | 8,9 | 32,8 | 49,4 |
| S3 | 0,26 M | 475 | 1249 | 0,26 M | 121 | 120 | 9,0 | 31,5 | 13,0 |

### Không GPU (SwiftShader, headless)

| Site | Số điểm | First points (ms) | Settled (ms) | Points visible | Idle FPS | Orbit FPS | Orbit p95 frame (ms) | JS heap (MB) | Point buffers (MB) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S1 | 4,13 M | 678 | 8086 | 1,00 M | 6,4 | 6,4 | 183,4 | 31,5 | 49,6 |
| S2 | 2,07 M | 610 | 9320 | 1,00 M | 6,7 | 6,5 | 166,7 | 31,5 | 49,4 |
| S3 | 0,26 M | 645 | 1933 | 0,26 M | 19,3 | 19,0 | 66,7 | 30,8 | 13,0 |

### Không GPU, budget nhẹ 300 nghìn điểm

Đây là CPU của laptop giả lập GPU, **không phải** số đo trên máy tính bảng.

| Site | First points (ms) | Settled (ms) | Points visible | Idle FPS | Orbit FPS | Orbit p95 frame (ms) | Point buffers (MB) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| S1 | 647 | 1673 | 0,30 M | 17,7 | 16,3 | 66,8 | 14,8 |
| S2 | 604 | 1882 | 0,30 M | 17,4 | 16,3 | 66,8 | 14,8 |
| S3 | 664 | 1943 | 0,26 M | 19,3 | 18,7 | 66,7 | 13,0 |

Trong cả hai lượt software, lần mở trình duyệt đầu tiên chậm hơn hẳn (First points khoảng 2,3 giây, các lần sau 0,6–0,7 giây). Trung vị không thể hiện điều này.

### Zoom vào giữa (GPU, headless, `BENCH_ZOOM=8`)

| Site | Points loaded | Points visible | Orbit FPS | Orbit p95 frame (ms) | JS heap (MB) | Point buffers (MB) |
| --- | --- | --- | --- | --- | --- | --- |
| S1 | 1,01 M | 0,99 M | 59,9 | 16,7 | 33,1 | 50,2 |
| S2 | 1,00 M | 0,99 M | 59,9 | 16,8 | 33,0 | 49,6 |
| S3 | 0,26 M | 0,26 M | 59,9 | 16,8 | 31,7 | 13,0 |

### Nhận xét

- **First points** khoảng 0,4–0,5 giây với GPU và gần như không phụ thuộc số điểm của site: Potree chỉ cần `metadata.json`, một phần `hierarchy.bin` và node gốc.
- **Settled** là 2,4–3,0 giây khi budget đầy. Phần lớn là thời gian tải. S1 cần 157 node, Potree tải tối đa 4 node cùng lúc. Đo riêng 157 Range request cỡ 230 KB, 4 cái một lúc, mất 1,2 giây (trung vị 29 ms mỗi request; 10,5 ms khi gửi từng cái). Backend giả lập `amd64` có thể góp phần vào con số này; nhóm chưa đo trên server x86 để so sánh.
- **FPS:** GPU M1 Pro chạm trần vsync ở cả 60 và 120 Hz khi vẽ 1 triệu điểm. Vì vậy chưa biết còn dư bao nhiêu. Không có GPU thì chỉ đạt 6–7 FPS ở 1 triệu điểm, và 16–19 FPS ở 300 nghìn điểm.
- **Bộ nhớ khi đang mở:** JS heap 31–33 MB với mọi site; point buffer khoảng 50 MB khi budget đầy (khoảng 50 byte mỗi điểm đã tải). Cả hai phụ thuộc point budget, không phụ thuộc cỡ site.

## Kết quả: chi phí phía server

Build lại mỗi site 3 lần. Thời gian job đo từ client (hỏi trạng thái mỗi 250 ms). RSS lấy mẫu khoảng mỗi 50 ms từ `/proc` trong container backend, bằng script tạm ngoài repo, nên có thể thấp hơn đỉnh thật một chút. Các tiến trình này chạy **giả lập `amd64`**.

| Site | Job (s), trung vị | PDAL: thời gian, RSS đỉnh | PotreeConverter: thời gian, RSS đỉnh | Octree |
| --- | --- | --- | --- | --- |
| S1 (4,13 M điểm) | 6,8 | 4,0 s, 122 MiB | 2,0 s, 636 MiB | 138 MiB |
| S2 (2,07 M điểm) | 5,5 | 2,9 s, 122 MiB | 2,0 s, 506 MiB | 70 MiB |
| S3 (0,26 M điểm) | 3,4 | 2,0 s, 122 MiB | 1,0 s, 88 MiB | 9 MiB |

RSS của PotreeConverter tăng theo số điểm. Upload tile 11,9 MiB qua loopback mất 0,2–0,3 giây (không đại diện cho mạng thật).

## Test bộ nhớ (`leaks`)

### Cách đo

`frontend/bench/leaks.bench.ts` lặp một chu trình thao tác `BENCH_CYCLES` lần trong **cùng một** trang. Route đổi bằng `history.pushState` như khi bấm link, nên nếu có rò rỉ thì nó tích luỹ thay vì bị xoá khi tải lại trang. Sau mỗi chu trình (đợi 0,8 giây cho request, việc giải mã và lưu đang dở), script ép GC rồi ghi: JS heap, số DOM node và listener (`Memory.getDOMCounters`), node octree và point buffer còn trong `Potree.lru`, số point cloud mà các node đó thuộc về, và số WebGL context còn sống (theo dõi mọi `getContext('webgl…')` bằng `WeakRef`).

| Chu trình | Làm gì |
| --- | --- |
| Map → 3D site → map | Từ bản đồ của dự án, mở 3D của site lớn, đợi tải xong, quay lại bản đồ. |
| Switch sites in 3D | Trên trang 3D: sang site nhỏ, đợi tải xong, quay lại site lớn. |
| 3D tabs, hotkeys and tools | Bấm qua 9 tab công cụ; bật/tắt Box, Pins, Names, FPS, phép chiếu, bay (mỗi thứ hai lần); đổi chế độ màu 12 lần và nền 10 lần; mở và đóng bảng phím tắt. |
| Map: open project → all projects | Bản đồ của dự án ↔ bản đồ mọi dự án. |
| Export viewer → exports list | Mở bản xem 3D chỉ đọc của một export, đợi tải xong, quay lại danh sách export. |

Test fail khi có một trong các điều sau:

- **Viewer đã đóng còn để lại node hay buffer**, ở bất kỳ chu trình nào. Trên bản đồ, `Potree.lru` phải trống: 0 node, 0 MB buffer. Trong 3D, mọi node phải thuộc đúng một point cloud là site đang mở.
- Từ chu trình 2 đến chu trình cuối, heap tăng từ 8 MB trở lên, DOM node từ 400, hoặc listener từ 60. Hai chu trình đầu là khởi động (cache, chunk tải lười, JIT), không tính vào xu hướng.
- Có nhiều WebGL context sống hơn sau chu trình 1.
- Console báo "Too many active WebGL contexts" hoặc trang có lỗi.

Trong 3D, test không đặt ngưỡng cho số node, vì site đang mở có thể tải thêm node của chính nó. Test chỉ thấy những gì nằm trong cache của Potree. Buffer bị giữ ở chỗ khác không hiện trong các số này, vì typed array nằm ngoài V8 heap.

### Kết quả (20 chu trình, GPU headless, test qua)

Dự án có tile ở trên, site lớn là vùng S2 (2,07 triệu điểm), site nhỏ là vùng S3 (0,26 triệu điểm).

| Chu trình | Heap ban đầu (MB) | Heap chu trình 2 → 20 (MB) | Tăng (MB) | DOM node tăng | Listener tăng | Node octree / buffer lúc cuối | WebGL context sống lúc cuối |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Map → 3D site → map | 3,6 | 27,0 → 27,8 | 0,8 | 0 | 0 | 0 / 0 MB | 1 |
| Switch sites in 3D | 33,0 | 33,7 → 34,6 | 0,9 | 0 | 0 | 193 / 49,4 MB (site đang mở) | 2 |
| 3D tabs, hotkeys and tools | 33,0 | 33,8 → 35,3 | 1,5 | 0 | 0 | 231 / 58,8 MB (site đang mở) | 2 |
| Map: open project → all projects | 3,6 | 4,5 → 5,5 | 1,0 | 0 | 0 | 0 / 0 MB | 0 |
| Export viewer → exports list (đo 19/12/2026) | 3,5 | 26,3 → 26,9 | 0,6 | 0 | 0 | 0 / 0 MB | 1 |

Chu trình export được thêm sau, khi phần export đã vào `dev`. Lượt chạy ngày 19/12/2026 gồm đủ 5 chu trình và qua, export là LAZ của site lớn. Bốn chu trình còn lại trong lượt này khớp với bảng trên: heap tăng 0,9–1,6 MB, DOM node không tăng, listener tăng tối đa 1.

**Chạy dài 40 chu trình (map → 3D → map):** heap sau khi về bản đồ là 27,0 MB (chu trình 2), 27,5 (8), 27,8 (16), 27,9 (24), 28,1 (32), 28,3 (40). Tốc độ tăng giảm dần, nhưng đến chu trình 40 heap chưa đứng hẳn. DOM node (562), listener (289), node octree (0) và WebGL context (1) không đổi suốt 40 chu trình.

**Node octree tăng trong chu trình "3D tabs": không phải rò rỉ.** Trong 20 chu trình, số node tăng đều 2 node mỗi chu trình (193 → 231). Mọi node đều thuộc site đang mở. Nhóm kiểm tra thêm hai cách:

| Thử nghiệm | Node octree / buffer |
| --- | --- |
| Cùng chu trình trên site nhỏ, vốn đã tải hết 65 node, 20 lần | 65 / 13,0 MB, không đổi |
| Cùng chu trình trên site lớn, 60 lần | 193 (1), 225 (20), 245 (30), 249 (40), 249 (50), 249 (60); buffer dừng ở 63,3 MB |

Nếu node bị giữ lại sai thì site nhỏ cũng phải tăng. Các node tăng thêm là node mới của chính site đang mở, và số này dừng ở 249. Cache của Potree còn có trần là 2 lần point budget (`Potree.pointLoadLimit`).

**Kiểm tra chính bài test (16/12/2026).** Nhóm chạy lại đủ 20 chu trình sau khi thêm điều kiện về node và buffer: qua, heap tăng 0,8–1,2 MB. Sau đó cố ý bỏ lệnh `Potree.lru.disposeDescendants(root)` trong `dispose()`, và bài test fail như mong đợi:

| Chu trình, khi bỏ bước dọn | Còn lại sau 4 chu trình |
| --- | --- |
| Map → 3D site → map | 386 node của 2 point cloud, 98,8 MB (đúng ra là 0) |
| Switch sites in 3D | 258 node của 2 point cloud, 62,3 MB (đúng ra là 1 point cloud) |

**WebGL:** sau khi đóng 3D còn đúng **một** context, không tăng theo số lần mở. Potree 1.8.2 tạo nó để dò khả năng của trình duyệt (`Features`) và giữ suốt phiên.

**Kết luận:** không thấy rò rỉ trong năm chu trình trên. Sau khi đóng viewer, cache của Potree không còn node hay point buffer nào của nó, và số DOM node, listener không tăng. Heap tăng 0,8–1,5 MB sau 18 chu trình.

### Những chỗ từng giữ viewer cũ

Potree 1.8.2 giữ viewer đã đóng qua state toàn cục. `dispose()` trong `frontend/src/features/viewer/potreeViewer.ts` xử lý các chỗ sau:

| Chỗ giữ | Cách xử lý |
| --- | --- |
| `forceContextLoss()` phát `webglcontextlost`, và listener của Potree gọi `console.log(event)`. Console giữ event, event giữ canvas, rồi tới viewer. | Một capture listener trên canvas chặn event này trước listener của Potree. |
| Viewer thêm listener vào `window` (hướng thiết bị) và `<body>` (kéo thả file) mà không gỡ. | `recordGlobalListeners` ghi lại listener thêm vào `window`, `document` và body trong lúc `new Potree.Viewer()` chạy, rồi gỡ khi dispose. |
| `Potree.lru` giữ các node đã giải mã của viewer đã đóng. | `Potree.lru.disposeDescendants(root)` |
| `Potree._pointcloudTransformVersion`, một `Map` toàn cục theo point cloud. | Xoá mục của point cloud đó. |
| Worker rảnh trong `Potree.workerPool` giữ `onmessage` cuối cùng (closure giữ một node). | Đặt `onmessage = null` cho worker rảnh (xem [`workers.md`](workers.md)). |
