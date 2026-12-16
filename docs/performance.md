# Mục tiêu hiệu năng

Mục tiêu hiệu năng của Point Cloud Explorer và bằng chứng đo được. Chi tiết cách đo, bảng đầy đủ và test bộ nhớ nằm ở [`benchmarks.md`](benchmarks.md); giao thức worker ở [`workers.md`](workers.md).

## Mục tiêu

Đo ngày **15/12/2026** trên MacBook Pro M1 Pro (16 GB, macOS 14.7.1), Chromium 131, viewport 1600×900. Dữ liệu: ba site cắt từ một tile NSW 4,2 triệu điểm (S1 4,13 triệu, S2 2,07 triệu, S3 0,26 triệu điểm). Backend chạy bằng Docker, **giả lập `amd64`** trên chip ARM.

| # | Mục tiêu | Đo được | Đạt |
| --- | --- | --- | --- |
| T1 | Điểm đầu tiên hiện **dưới 1 giây** sau khi mở viewer | GPU: 0,39–0,49 s. Không GPU: 0,60–0,68 s, riêng lần mở trình duyệt đầu tiên khoảng 2,3 s | Đạt với GPU |
| T2 | LOD đầu tiên tải xong (settled) **dưới 2 giây** với GPU | S1, S2 (đầy budget 1 triệu điểm): 2,4–3,0 s. S3 (0,26 triệu điểm): 1,2 s | **Chưa đạt** khi đầy budget |
| T3 | Xoay camera **≥ 60 FPS, p95 frame ≤ 20 ms** ở budget 1 triệu điểm, có GPU | Headless: 59,9 FPS, p95 16,7 ms (trần 60 Hz). Cửa sổ thật: 120 FPS, p95 8,9–9,1 ms (trần 120 Hz) | Đạt |
| T4 | Máy tính bảng ở budget nhẹ 300 nghìn điểm: **≥ 30 FPS** khi xoay | **Chưa đo trên máy tính bảng.** Giả lập bằng CPU của laptop (SwiftShader) đạt 16,3–18,7 FPS | Chưa kiểm chứng |
| T5 | Chuyển đổi tile tới 30 triệu điểm **dưới 10 giây**, PotreeConverter **dưới 4 GiB** RSS | **Chưa có tile lớn để đo.** Với 4,13 triệu điểm: PotreeConverter 2,0 s, 636 MiB | Chưa kiểm chứng |
| T6 | Build site 1–2 tile **dưới 10 giây**; site 4 tile (khoảng 18 triệu điểm) **dưới 30 giây** | Site 1 tile: 3,4–6,8 s. Site nhiều tile: chưa đo | Đạt với 1 tile; phần còn lại chưa kiểm chứng |
| T7 | Bộ nhớ: sau **20 chu trình** mở/đóng, JS heap tăng **dưới 5 MB**, không còn node, point buffer, DOM node hay listener của viewer đã đóng | Heap tăng 0,8 MB (1,2 MB ở lượt chạy 40 chu trình); 0 node, 0 buffer; DOM node và listener không đổi. Ba chu trình khác: 0,9–1,5 MB | Đạt |
| T8 | Bộ nhớ khi đang mở: JS heap **dưới 40 MB**, point buffer **dưới 100 MB** ở budget 1 triệu điểm | Heap 31–36 MB; buffer tối đa 63,3 MB (sau 60 chu trình thao tác) | Đạt |

Không có GPU (CI, máy ảo) thì **không** đặt mục tiêu FPS: chỉ đạt 6–7 FPS ở 1 triệu điểm và 16–19 FPS ở 300 nghìn điểm.

### Vì sao T2 chưa đạt

Từ lúc có điểm đầu tiên đến lúc tải xong, S1 mất khoảng 2,0 giây để tải 157 node. Potree tải tối đa 4 node cùng lúc (`maxNodesLoading`). Chỉ riêng 157 Range request cỡ tương đương, gửi 4 cái một lúc, đã mất 1,2 giây trên stack này. Vậy phần lớn thời gian là chờ tải dữ liệu, không phải vẽ: FPS vẫn ở trần vsync.

Nhóm chưa tách được phần do giả lập `amd64` gây ra. Cần đo lại trên máy x86 trước khi kết luận T2 có đạt trên máy demo hay không. Người dùng vẫn thấy và xoay được đám mây điểm từ khoảng 0,5 giây; phần còn lại là chi tiết hiện dần.

## Cách đo lại

```sh
COMPOSE_PROJECT_NAME=se2026-t14-bench FRONTEND_PORT=15166 BACKEND_PORT=18166 docker compose up --build -d
cd frontend
export BENCH_API_URL=http://127.0.0.1:18166 BENCH_BASE_URL=http://localhost:15166
export BENCH_USER=editor BENCH_PASSWORD=editor-demo BENCH_DATASETS=/tmp/bench-datasets.json
BENCH_GL=native npm run bench -- load                               # T1–T3; T6 ở bảng thứ hai của lần chạy đầu
BENCH_GL=native BENCH_HEADED=1 npm run bench -- load                # T3 trên cửa sổ thật
BENCH_GL=software BENCH_POINT_BUDGET=300000 npm run bench -- load   # số tham khảo cho T4
BENCH_GL=native BENCH_CYCLES=20 BENCH_LEAK_IDS=/tmp/leak-ids.json npm run bench -- leaks   # T7, T8
docker compose -p se2026-t14-bench down -v
```

Trên Linux có GPU, dùng `BENCH_GL=gpu` thay cho `native` khi chạy headless. Nội dung hai file JSON và cách tạo nằm ở [`benchmarks.md`](benchmarks.md#chạy-benchmark). RSS của PDAL và PotreeConverter được lấy mẫu từ `/proc` trong container backend bằng script tạm ngoài repo.

## Giới hạn đã biết

- **Chỉ có một tile 4,2 triệu điểm.** Chưa đo tile lớn (T5), site nhiều tile (T6), dữ liệu Auckland hay COPC.
- **Backend chạy giả lập.** Image là `amd64` còn máy đo dùng chip ARM. Thời gian PDAL, PotreeConverter và phục vụ file có thể khác trên server x86.
- **Chưa đo trên máy tính bảng** (T4). Số 300 nghìn điểm ở trên là CPU laptop giả lập GPU.
- **Trần vsync:** FPS với GPU chạm trần 60 hoặc 120, nên chưa biết còn dư bao nhiêu.
- **Một GPU duy nhất** (M1 Pro). Chưa đo GPU tích hợp của Intel hay máy Windows.
- **Mạng:** mọi phép đo qua loopback. Qua mạng thật, First points và Settled sẽ chậm hơn tuỳ băng thông: octree không nén, khoảng 35 byte mỗi điểm.
- **Phiên hết hạn khi đang xem:** request `octree.bin` trả 401 nhưng Potree vẫn gửi nội dung đó cho worker (xem [`workers.md`](workers.md#huỷ-và-lỗi)). Nhóm đọc được từ code, chưa dựng lại.

## Bước tiếp theo

1. Đo lại trên máy demo x86 để kết luận T2, và với tile khoảng 30 triệu điểm cùng site 4 tile cho T5, T6.
2. Đo trên máy tính bảng thật (T4): mở trang 3D của một site bằng Chrome, chọn budget "Light (300k points, tablets)" và đọc bảng FPS.
3. Thử bật Brotli trong PotreeConverter (`--encoding BROTLI`) để giảm dung lượng phải tải, rồi đo lại Settled và chi phí giải mã.
4. Thêm chu trình bản xem export vào `leaks` khi phần export (#162) vào `dev`.
