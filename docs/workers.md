# Giao thức worker: giải mã điểm ngoài main thread

Tài liệu này mô tả cách viewer giải mã dữ liệu điểm trong Web Worker: ai tạo worker, các message đi theo từng chiều, buffer nào được transfer, vòng đời và chuyện huỷ. Mọi thứ ở đây đọc từ code Potree 1.8.2 mà `scripts/fetch-potree.sh` tải về. Nhóm **chưa viết worker riêng**. Khi có, protocol của nó được thêm vào mục [Worker của nhóm](#worker-của-nhóm) theo cùng mẫu.

## Tóm tắt

- Backend convert LAS/LAZ bằng PotreeConverter 2.x (`backend/app/processing/potree_converter.py`, không truyền `--encoding`). Kết quả là `metadata.json`, `hierarchy.bin` và `octree.bin`, được phục vụ dưới `/api/pointcloud/{id}/viewer/`.
- Viewer gọi `Potree.loadPointCloud(viewerUrl)` (`frontend/src/features/viewer/potreeViewer.ts`). Với `metadata.json`, Potree dùng `OctreeLoader` và `NodeLoader` của định dạng 2.0.
- Mỗi node octree được tải bằng một HTTP Range request vào `octree.bin` trên main thread. Bytes thô sau đó được **transfer** (không copy) sang `workers/2.0/DecoderWorker.js`. Worker giải mã thành các typed array theo thuộc tính rồi transfer chúng về main thread. Main thread chỉ gói chúng vào `THREE.BufferGeometry`.
- Worker nằm trong một pool toàn cục (`Potree.workerPool`) và **không bao giờ bị terminate**. Không có cơ chế huỷ: request hoặc decode đang chạy vẫn chạy hết kể cả sau khi viewer bị dispose.

## Sơ đồ

```mermaid
sequenceDiagram
    autonumber
    participant V as potreeViewer.ts
    participant P as Potree (main thread)
    participant API as Backend /viewer/
    participant Pool as Potree.workerPool
    participant W as DecoderWorker.js

    V->>P: loadPointCloud(viewerUrl)
    P->>API: GET metadata.json
    API-->>P: attributes, scale, offset, boundingBox, encoding
    loop mỗi frame: updatePointClouds()
        P->>P: chọn node theo pointBudget (tối đa maxNodesLoading = 4 node đang tải)
        opt node là proxy (nodeType 2)
            P->>API: GET hierarchy.bin (Range)
            P->>P: parseHierarchy (22 byte/node, trên main thread)
        end
        P->>API: GET octree.bin (Range: byteOffset..byteOffset+byteSize-1)
        API-->>P: 206 ArrayBuffer
        P->>Pool: getWorker(DecoderWorker.js)
        Pool-->>P: worker có sẵn hoặc new Worker(url)
        P->>W: postMessage(message, [buffer])  ⟵ transfer bytes thô
        W->>W: giải mã position, rgba, thuộc tính khác, INDICES, density
        W-->>P: postMessage(result, [attributeBuffers..., buffer])  ⟵ transfer
        P->>Pool: returnWorker(worker)
        P->>P: tạo BufferGeometry, node.loaded = true
    end
```

## Ai tạo worker

| Vị trí (potree.js 1.8.2) | Vai trò |
| --- | --- |
| `class WorkerPool` | `getWorker(url)` lấy một worker rảnh cho `url`, nếu không còn thì tạo `new Worker(url)`. `returnWorker(url, worker)` trả worker về pool. Không có giới hạn kích thước hay `terminate()`. |
| `const workerPool = new WorkerPool()` | Một pool duy nhất cho cả trang, export thành `Potree.workerPool`. |
| `class NodeLoader`, `load(node)` | Chọn đường dẫn worker theo `metadata.encoding`: `BROTLI` dùng `workers/2.0/DecoderWorker_brotli.js`, còn lại dùng `workers/2.0/DecoderWorker.js`. Converter của chúng ta không bật Brotli, nên thực tế luôn là `DecoderWorker.js`. |
| `Potree.scriptPath` | Thư mục chứa `potree.js`, lấy từ `document.currentScript`. Vì vậy `potree.js` phải nạp bằng thẻ `<script>` từ `frontend/public/potree/` thay vì bundle (xem chú thích đầu `potreeViewer.ts`). |

Số worker tồn tại cùng lúc bằng số node được decode đồng thời. Số đó bị chặn bởi `Potree.maxNodesLoading = 4`, vì `NodeLoader.load` bỏ qua khi `numNodesLoading >= maxNodesLoading`. Nên thường có **tối đa 4 worker** cho `DecoderWorker.js`, sống đến khi đóng tab.

Các worker khác trong `frontend/public/potree/workers/` (`BinaryDecoderWorker.js`, `LASDecoderWorker.js`, `LASLAZWorker.js`, `Ept*DecoderWorker.js`) dành cho định dạng Potree 1.x và EPT. App không dùng chúng vì backend luôn xuất định dạng 2.0.

## Message: main thread gửi worker

Gửi trong `NodeLoader.load`: `worker.postMessage(message, [message.buffer])`.

| Field | Kiểu | Ý nghĩa |
| --- | --- | --- |
| `name` | string | Tên node, ví dụ `r`, `r0`, `r04`. Chỉ dùng trong log lỗi của bản Brotli. |
| `buffer` | ArrayBuffer | Bytes thô của node trong `octree.bin`. **Transferable**: sau lệnh gửi, buffer ở main thread bị detach (byteLength 0). |
| `pointAttributes` | object | `PointAttributes` dựng từ `metadata.attributes`: danh sách `attributes` (name, type, numElements, byteSize, range) và `vectors`. Được structured clone. |
| `scale` | number[3] | `metadata.scale`, hệ số nhân của toạ độ nguyên. |
| `offset` | number[3] | `metadata.offset`. |
| `min`, `max`, `size` | Vector3 | Bounding box của node trong toạ độ world (`octreeGeometry.offset + box.min`). Được clone như object thường. |
| `numPoints` | number | Số điểm trong node. |

## Message: worker gửi lại main thread

Gửi ở cuối `onmessage` trong `DecoderWorker.js`: `postMessage(message, transferables)`.

| Field | Kiểu | Ý nghĩa |
| --- | --- | --- |
| `buffer` | ArrayBuffer | Chính buffer đầu vào, transfer ngược lại. Main thread không dùng nó nữa. |
| `attributeBuffers` | `{ [name]: { buffer, attribute, offset?, scale?, preciseBuffer? } }` | Mỗi thuộc tính một buffer, xem bảng dưới. |
| `density` | number | Số điểm trung bình trên mỗi ô có điểm của lưới 32³ trong node. Gán vào `node.density`. |

Các buffer worker tạo ra:

| Key | Nội dung | Main thread dùng thành |
| --- | --- | --- |
| `position` | `Float32Array` 3 phần tử/điểm, toạ độ **tương đối với `min` của node** (`int32 * scale + offset - min`). Như vậy float32 vẫn đủ chính xác với toạ độ UTM lớn. | `BufferAttribute(…, 3)` tên `position` |
| `rgba` | `Uint8Array` 4 phần tử/điểm. Giá trị 16 bit > 255 được chia 256; kênh alpha để 0. | `BufferAttribute(…, 4, normalized)` tên `rgba` |
| thuộc tính khác (`intensity`, `classification`, `return number`, `gps-time`, …) | `Float32Array` 1 phần tử/điểm. Với kiểu lớn hơn 4 byte (double, int64), giá trị được chuẩn hoá `(v - min) / (max - min)` để vừa float32. | `BufferAttribute(…, 1)`, kèm `potree = { offset, scale, preciseBuffer, range }` để shader và picking khôi phục giá trị thật |
| `preciseBuffer` (bên trong mỗi thuộc tính khác) | Typed array đúng kiểu gốc (`Uint8Array`, `Uint16Array`, `Float64Array`, …) | Đọc giá trị gốc khi pick điểm. **Không** nằm trong danh sách transfer, nên bị structured clone (copy một lần). |
| `INDICES` | `Uint32Array` 0..n-1 | `BufferAttribute(Uint8Array, 4, normalized)` tên `indices`, dùng cho picking theo màu |
| tên vector trong `pointAttributes.vectors` | `Float32Array` ghép từ các thuộc tính con | Thuộc tính float |

Danh sách transfer gồm `buffer` của mỗi `attributeBuffers[*]` cộng với `buffer` đầu vào. Như vậy phần dữ liệu lớn (position, màu, thuộc tính) đi qua ranh giới thread mà không copy. Chỉ `preciseBuffer` bị copy.

Bản `DecoderWorker_brotli.js` có cùng protocol. Khác biệt duy nhất là nó chạy `BrotliDecode` trên `buffer` trước khi giải mã. Nếu giải nén lỗi, nó log `console.error` và giải mã một buffer toàn số 0 thay vì báo lỗi.

## Vòng đời

1. **Tạo**: lười, ở lần `getWorker` đầu tiên khi pool rỗng.
2. **Dùng**: `worker.onmessage` được **gán lại** mỗi lần lấy worker. Vì vậy mỗi worker chỉ phục vụ một node tại một thời điểm, và handler cũ bị ghi đè khi worker được dùng lại.
3. **Trả về pool**: ngay đầu handler `onmessage`, trước khi dựng geometry.
4. **Kết thúc**: không bao giờ. Không có chỗ nào gọi `worker.terminate()`. Pool sống cùng `window.Potree`, mà `loadPotree()` chỉ nạp một lần cho cả phiên, nên worker được dùng lại giữa các lần mở và đóng viewer.
5. **Giải phóng geometry** (main thread, không liên quan đến worker): khi tổng số điểm đã tải vượt `Potree.pointLoadLimit` (2 × point budget), `lru.freeMemory()` gọi `node.dispose()` cho các node ít dùng nhất. Viewer đặt point budget 1 000 000 trong `mountPotreeViewer`.

## Huỷ và lỗi

- **Không có huỷ.** `fetch` không dùng `AbortController`, và message gửi worker không có cách thu hồi. Khi `PotreeViewerHandle.dispose()` chạy (dừng render loop, `renderer.dispose()`, `forceContextLoss()`, xoá DOM), các Range request và decode đang chạy vẫn hoàn tất. Kết quả của chúng được gán vào node của một octree không còn được render, và octree đó được giải phóng khi không còn tham chiếu.
- **Lỗi khi tải bytes** (fetch, `arrayBuffer`): `catch` trong `NodeLoader.load` đặt lại `node.loading = false`, giảm `numNodesLoading` và log `trying again!`. Node sẽ được thử lại ở frame sau.
- **Lỗi bên trong worker**: không có `worker.onerror`. Nếu decode ném exception, `onmessage` phía main không bao giờ chạy. Khi đó node kẹt ở `loading = true`, `Potree.numNodesLoading` không giảm, và worker không được trả về pool. Mỗi lỗi như vậy làm mất vĩnh viễn một trong bốn "slot" tải. Với dữ liệu do PotreeConverter của chính backend sinh ra, chúng ta chưa gặp trường hợp này.

Hai điểm trên là hành vi của Potree 1.8.2, không phải code của nhóm. Bài kiểm tra bộ nhớ (R13, #119) mở và đóng viewer nhiều lần, nên kiểm chứng trực tiếp được việc worker và node còn sót lại.

## Đường dẫn code

| File | Nội dung |
| --- | --- |
| `scripts/fetch-potree.sh` | Tải Potree 1.8.2 (đã kiểm tra SHA-256) và chép `workers/` vào `frontend/public/potree/` |
| `frontend/public/potree/workers/2.0/DecoderWorker.js` | Worker giải mã định dạng 2.0 (không nén) |
| `frontend/public/potree/workers/2.0/DecoderWorker_brotli.js` | Như trên, có giải nén Brotli |
| `frontend/public/potree/potree.js`: `WorkerPool`, `NodeLoader.load`, `NodeLoader.loadHierarchy`, `OctreeLoader.load`, `LRU.freeMemory` | Phía main thread của protocol |
| `frontend/src/features/viewer/potreeViewer.ts` | `loadPotree`, `mountPotreeViewer`, `dispose` |
| `backend/app/processing/potree_converter.py` | Lệnh PotreeConverter sinh ra các file mà worker giải mã |
| `backend/app/api/viewer.py` | Phục vụ `metadata.json`, `hierarchy.bin`, `octree.bin` có hỗ trợ Range |

`frontend/public/potree/` nằm trong `.gitignore`. Chạy `scripts/fetch-potree.sh` để có các file trên. Tên hàm ở đây khớp với bản 1.8.2, nên tìm theo tên thay vì theo số dòng.

## Worker của nhóm

Hiện chưa có. Khi thêm một worker (ví dụ tính thống kê hay lọc phía client), hãy ghi lại theo đúng các mục trên: ai tạo và ở đâu, bảng message theo từng chiều, buffer nào được transfer, vòng đời, huỷ và lỗi.
