# Giao thức worker: giải mã điểm ngoài main thread

Tài liệu này mô tả cách viewer giải mã dữ liệu điểm trong Web Worker: ai tạo worker, message mỗi chiều, buffer nào được chuyển quyền sở hữu (transfer), vòng đời, và việc huỷ. Mọi điều ở đây đọc từ code Potree 1.8.2 mà `scripts/fetch-potree.sh` tải về. Nhóm **chưa viết worker riêng**. Khi có, giao thức của nó ghi vào mục [Worker của nhóm](#worker-của-nhóm), theo cùng cấu trúc.

## Tóm tắt

- Backend chuyển LAS/LAZ bằng PotreeConverter 2.x (`backend/app/processing/potree_converter.py`, không truyền `--encoding`). Đầu ra là `metadata.json`, `hierarchy.bin`, `octree.bin`, phục vụ dưới `/api/pointcloud/{id}/viewer/`.
- Viewer gọi `Potree.loadPointCloud(viewerUrl)` (`frontend/src/features/viewer/potreeViewer.ts`). Với `metadata.json`, Potree dùng `OctreeLoader` và `NodeLoader` của định dạng 2.0.
- Mỗi node của octree được tải bằng một HTTP Range request vào `octree.bin` trên main thread. Các byte thô sau đó được **transfer** (không copy) sang `workers/2.0/DecoderWorker.js`. Worker giải mã thành một typed array cho mỗi thuộc tính rồi transfer trả về. Main thread chỉ còn bọc chúng trong `THREE.BufferGeometry`.
- Worker nằm trong một pool toàn cục (`Potree.workerPool`) và **không bao giờ bị terminate**. Không có cơ chế huỷ: request và việc giải mã đang chạy sẽ chạy đến hết, kể cả khi viewer đã dispose.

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
        Pool-->>P: worker rảnh hoặc new Worker(url)
        P->>W: postMessage(message, [buffer])  ⟵ transfer byte thô
        W->>W: giải mã position, rgba, thuộc tính khác, INDICES, density
        W-->>P: postMessage(result, [attributeBuffers..., buffer])  ⟵ transfer
        P->>Pool: returnWorker(worker)
        P->>P: dựng BufferGeometry, node.loaded = true
    end
```

## Ai tạo worker

| Vị trí (potree.js 1.8.2) | Vai trò |
| --- | --- |
| `class WorkerPool` | `getWorker(url)` lấy một worker rảnh cho `url`, hoặc tạo `new Worker(url)` nếu không có. `returnWorker(url, worker)` trả worker về pool. Không giới hạn kích thước, không có `terminate()`. |
| `Potree.workerPool` | Một pool duy nhất cho cả trang. |
| `class NodeLoader`, `load(node)` | Chọn file worker theo `metadata.encoding`: `BROTLI` dùng `workers/2.0/DecoderWorker_brotli.js`, còn lại dùng `workers/2.0/DecoderWorker.js`. Backend không bật Brotli, nên thực tế luôn là `DecoderWorker.js`. |
| `Potree.scriptPath` | Thư mục chứa `potree.js`, lấy từ `document.currentScript`. Vì vậy `potree.js` phải nạp bằng thẻ `<script>` từ `frontend/public/potree/` thay vì bundle (xem comment đầu `potreeViewer.ts`). |

Số worker sống cùng lúc bằng số node đang giải mã đồng thời. Số này bị chặn bởi `Potree.maxNodesLoading = 4`, vì vòng chọn node dừng khi `numNodesLoading >= maxNodesLoading`. Do đó thường có **tối đa 4 worker** `DecoderWorker.js`, sống đến khi đóng tab.

Các worker khác trong `frontend/public/potree/workers/` (`BinaryDecoderWorker.js`, `LASDecoderWorker.js`, `LASLAZWorker.js`, `Ept*DecoderWorker.js`) dành cho định dạng Potree 1.x và EPT. Ứng dụng không dùng, vì backend luôn xuất định dạng 2.0.

## Message: main thread gửi worker

Gửi trong `NodeLoader.load`: `worker.postMessage(message, [message.buffer])`.

| Trường | Kiểu | Ý nghĩa |
| --- | --- | --- |
| `name` | string | Tên node, ví dụ `r`, `r0`, `r04`. `DecoderWorker.js` không dùng tới khi giải mã. |
| `buffer` | ArrayBuffer | Byte thô của node trong `octree.bin`. **Transferable**: gửi xong, buffer ở main thread bị detach (`byteLength` bằng 0). |
| `pointAttributes` | object | `PointAttributes` dựng từ `metadata.attributes`: danh sách `attributes` (name, type, numElements, byteSize, range) và `vectors`. Được structured clone. |
| `scale` | number[3] | `metadata.scale`, hệ số nhân của toạ độ nguyên. |
| `offset` | number[3] | `metadata.offset`. |
| `min`, `max`, `size` | Vector3 | Hộp bao của node theo toạ độ thật (`octreeGeometry.offset + box.min`). Clone thành object thường. |
| `numPoints` | number | Số điểm của node. |

## Message: worker trả về main thread

Gửi ở cuối `onmessage` trong `DecoderWorker.js`: `postMessage(message, transferables)`.

| Trường | Kiểu | Ý nghĩa |
| --- | --- | --- |
| `buffer` | ArrayBuffer | Chính buffer đầu vào, transfer trả lại. Main thread không dùng nữa. |
| `attributeBuffers` | `{ [name]: { buffer, attribute, offset?, scale?, preciseBuffer? } }` | Mỗi thuộc tính một buffer, xem bảng dưới. |
| `density` | number | Số điểm trung bình trên mỗi ô có điểm của lưới 32³ phủ node. Gán vào `node.density`. |

Các buffer worker tạo ra:

| Khoá | Nội dung | Main thread dựng thành |
| --- | --- | --- |
| `position` | `Float32Array`, 3 phần tử/điểm, toạ độ **tương đối so với `min` của node** (`int32 * scale + offset - min`). Nhờ vậy float32 đủ chính xác với toạ độ UTM lớn. | `BufferAttribute(…, 3)` tên `position` |
| `rgba` | `Uint8Array`, 4 phần tử/điểm. Giá trị 16 bit lớn hơn 255 được chia 256; kênh alpha để 0. | `BufferAttribute(…, 4, normalized)` tên `rgba` |
| thuộc tính khác (`intensity`, `classification`, `return number`, `gps-time`, …) | `Float32Array`, 1 phần tử/điểm. Kiểu rộng hơn 4 byte (thực tế là `double`, ví dụ `gps-time`) được chuẩn hoá `(v - min) / (max - min)` để vừa float32. **Không hỗ trợ** `int64`/`uint64`: getter của chúng bị comment trong `DecoderWorker.js`, nên thuộc tính kiểu đó làm worker ném lỗi (xem [Huỷ và lỗi](#huỷ-và-lỗi)). | `BufferAttribute(…, 1)`, kèm `potree = { offset, scale, preciseBuffer, range }` để shader và picking lấy lại giá trị thật |
| `preciseBuffer` (bên trong mỗi thuộc tính khác) | Typed array đúng kiểu gốc (`Uint8Array`, `Uint16Array`, `Float64Array`, …) | Đọc giá trị gốc khi pick một điểm. **Không** có trong danh sách transfer, nên bị structured clone (copy một lần). |
| `INDICES` | `Uint32Array` 0..n-1 | `BufferAttribute(Uint8Array, 4, normalized)` tên `indices`, dùng để pick theo màu |
| tên vector trong `pointAttributes.vectors` | `Float32Array` ghép từ các thuộc tính thành phần | Thuộc tính float |

Danh sách transfer gồm `buffer` của mọi `attributeBuffers[*]` và `buffer` đầu vào. Vì vậy phần lớn dữ liệu (vị trí, màu, thuộc tính) qua ranh giới thread mà không copy. Chỉ `preciseBuffer` bị copy.

`DecoderWorker_brotli.js` là bản dành cho octree nén Brotli: giải nén `buffer` trước rồi mới giải mã. Ứng dụng hiện không dùng.

## Vòng đời

1. **Tạo:** lười, ở lần gọi `getWorker` đầu tiên khi pool rỗng.
2. **Dùng:** `worker.onmessage` được **gán lại** mỗi lần lấy worker ra. Mỗi worker phục vụ một node tại một thời điểm, và handler cũ bị ghi đè khi worker được dùng lại.
3. **Trả về pool:** ngay đầu handler `onmessage`, trước khi dựng geometry.
4. **Kết thúc:** không bao giờ. Không có chỗ nào gọi `worker.terminate()`. Pool nằm trên `window.Potree`, và `loadPotree()` chỉ nạp Potree một lần mỗi phiên, nên worker được dùng lại qua các lần mở và đóng viewer.
5. **Khi đóng viewer:** `dispose()` trong `potreeViewer.ts` đặt `onmessage = null` cho các worker đang rảnh. Nếu không, handler cuối cùng vẫn giữ node của viewer đã đóng.
6. **Giải phóng geometry** (trên main thread, không liên quan worker): khi tổng số điểm đã tải vượt `Potree.pointLoadLimit` (2 × point budget), `lru.freeMemory()` gọi `dispose()` trên các node lâu không dùng nhất.

## Huỷ và lỗi

- **Không có huỷ.** `fetch` không dùng `AbortController`, và message đã gửi cho worker không rút lại được. Khi `PotreeViewerHandle.dispose()` chạy, các Range request và việc giải mã đang dở vẫn hoàn tất. Kết quả được gán vào node của một octree không còn được vẽ.
- **Lỗi khi tải byte** (`fetch`, `arrayBuffer`): khối `catch` của `NodeLoader.load` đặt lại `node.loading = false`, giảm `numNodesLoading` và ghi log `trying again!`. Node được thử lại ở frame sau. Chỉ lỗi mạng đi theo đường này: `NodeLoader.load` **không kiểm tra `response.ok`**. Vì vậy một response lỗi vẫn bị gửi cho worker như byte điểm, ví dụ 401 khi phiên đăng nhập hết hạn (mặc định 12 giờ). Khi response ngắn hơn dữ liệu cần đọc, worker đọc quá cuối buffer và ném `RangeError`, tức rơi vào trường hợp ngay dưới.
- **Lỗi bên trong worker:** không có `worker.onerror`. Nếu giải mã ném lỗi, `onmessage` ở main thread không bao giờ chạy. Node kẹt ở `loading = true`, `Potree.numNodesLoading` không giảm, và worker không được trả về pool. Mỗi lỗi như vậy làm mất vĩnh viễn một trong bốn "chỗ" tải.

Hai điểm trên là hành vi của Potree 1.8.2, không phải code của nhóm. Nhóm đọc được từ code, chưa dựng lại bằng thử nghiệm. Bài test bộ nhớ (xem [`benchmarks.md`](benchmarks.md#test-bộ-nhớ-leaks)) mở và đóng viewer nhiều lần, nên kiểm tra trực tiếp việc còn sót node và buffer.

## Vị trí trong code

| File | Nội dung |
| --- | --- |
| `scripts/fetch-potree.sh` | Tải Potree 1.8.2 (kiểm tra SHA-256) và chép `workers/` vào `frontend/public/potree/` |
| `frontend/public/potree/workers/2.0/DecoderWorker.js` | Worker giải mã định dạng 2.0 (không nén) |
| `frontend/public/potree/workers/2.0/DecoderWorker_brotli.js` | Bản cho octree nén Brotli |
| `frontend/public/potree/potree.js`: `WorkerPool`, `NodeLoader.load`, `NodeLoader.loadHierarchy`, `OctreeLoader.load`, `LRU.freeMemory` | Phía main thread của giao thức |
| `frontend/src/features/viewer/potreeViewer.ts` | `loadPotree`, `mountPotreeViewer`, `dispose` |
| `backend/app/processing/potree_converter.py` | Lệnh PotreeConverter tạo ra các file mà worker giải mã |
| `backend/app/api/viewer.py` | Phục vụ `metadata.json`, `hierarchy.bin`, `octree.bin`, có hỗ trợ Range |

`frontend/public/potree/` nằm trong `.gitignore`. Chạy `scripts/fetch-potree.sh` để có các file trên. Tên hàm ở đây khớp với bản 1.8.2, nên hãy tìm theo tên thay vì theo số dòng.

## Worker của nhóm

Chưa có. Khi thêm một worker (ví dụ để thống kê hoặc lọc điểm ở client), mô tả nó theo đúng các mục ở trên: ai tạo và ở đâu, bảng message mỗi chiều, buffer nào được transfer, vòng đời, huỷ và lỗi.
