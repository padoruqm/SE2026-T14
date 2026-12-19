# Câu hỏi bảo vệ

Các câu trả lời dưới đây mô tả code và cấu hình hiện có trên `dev`. Không xem giới hạn cấu hình là kết quả benchmark, và không khẳng định đã chạy trên tile hoặc máy chưa được kiểm tra. Không có `docs/ARCHITECTURE.md` trong repository hiện tại; căn cứ triển khai gồm [README](../README.md), [OPERATIONS](./OPERATIONS.md), [mục tiêu hiệu năng](./performance.md), [benchmark](./benchmarks.md), [giao thức worker](./workers.md) và source.

## Kiến trúc và dữ liệu

1. **Ứng dụng gồm những phần nào?**

   Frontend Vue 3/TypeScript/Vite, API Python/FastAPI, viewer Potree/Three.js. Docker Compose chạy frontend, backend và MinIO; SQLite lưu metadata và trạng thái ứng dụng.

2. **Vì sao dùng Potree?**

   Potree hiện cung cấp viewer point cloud trong trình duyệt, điều khiển camera, màu, điểm và tải dữ liệu octree theo vùng nhìn. Giao diện tích hợp adapter để quản lý vòng đời viewer.

3. **PDAL dùng vào việc gì?**

   Backend dùng PDAL để đọc/cắt các tile theo polygon site, ghép dữ liệu và áp recipe; nó cũng tạo dữ liệu LAS/LAZ cho export.

4. **PotreeConverter khác PDAL thế nào?**

   PDAL xử lý dữ liệu LAS/LAZ; PotreeConverter chuyển kết quả site sang cấu trúc octree phục vụ viewer. Chúng làm hai bước khác nhau trong pipeline.

5. **Vì sao có MinIO?**

   Compose dùng MinIO làm kho object tương thích S3 để lưu tile, kết quả site và export; dữ liệu tồn tại qua lần khởi động lại nhờ volume.

6. **Cache lưu gì và có thay MinIO không?**

   Không. Backend giữ cache cục bộ có giới hạn để xử lý/truy cập file; MinIO vẫn là nguồn file trong chế độ `APP_STORAGE=s3`. Có chế độ `local` khi chạy phù hợp.

7. **Vì sao dùng SQLite?**

   Hiện metadata, tài khoản, phiên, project, site, export và nhật ký được lưu trong SQLite cùng các migration. Đây là thiết kế đang chạy; chưa có tuyên bố benchmark so sánh với hệ quản trị khác.

8. **Luồng upload tile diễn ra thế nào?**

   Giao diện gửi header qua Inspect để xem CRS/footprint/layers trước; khi người dùng xác nhận, tile được upload vào project. Backend kiểm tra header và điều kiện project trước khi lưu.

9. **Site Build làm gì?**

   Backend cắt từng tile theo polygon site, ghép phần còn lại, áp recipe theo thứ tự, ghi kết quả LAS/LAZ rồi chạy PotreeConverter để tạo viewer.

10. **Build có ghi đè tile gốc không?**

    Không. Site và export là dữ liệu dẫn xuất; recipe của site được lưu để Build lại, tile gốc không bị thay đổi.

11. **Có thể lọc classification không?**

    Có hai ý khác nhau: ẩn/hiện class trong viewer đổi cách hiển thị; class filter trong recipe giới hạn điểm được giữ khi Build. Recipe không sửa file nguồn.

12. **Box, polygon và height filter được áp ở đâu?**

    Recipe được kiểm tra ở backend rồi áp trong pipeline PDAL khi Build. Phạm vi hỗ trợ gồm class filter, box và polygon với tuỳ chọn Z theo cấu hình recipe.

13. **Export LAS/LAZ tạo dữ liệu gì?**

    Export tạo file theo site đã Build và recipe hiện tại. Metadata lưu cùng export; export hoàn tất là một tài sản riêng, không đổi theo sửa site sau đó.

14. **Export viewer có quyền chỉnh sửa không?**

    Không. Route export viewer là trang 3D chỉ đọc; file tải xuống có thể mở bằng công cụ LAS/LAZ khác.

15. **Annotation có trong sản phẩm không?**

    Có annotation trên bản đồ và trong 3D, được gắn với project; có thể xuất KML hoặc CSV. Thay đổi cần quyền phù hợp và khoá project.

## Tài khoản, bảo mật và vận hành

16. **Authentication hoạt động ra sao?**

    API cần phiên đăng nhập, ngoại trừ login và health. Cookie `pce_session` là `httpOnly`, `SameSite=Lax`; phiên có thời hạn cấu hình và token chỉ lưu dạng băm trong DB.

17. **Các vai trò khác nhau thế nào?**

    Viewer chỉ đọc; editor tạo và sửa trong phạm vi được phép; admin quản lý tài khoản, giới hạn, tác vụ và audit. Hiện chỉ có một tài khoản admin.

18. **Khoá chỉnh sửa project để làm gì?**

    Editor lấy khoá trước thao tác ghi; giao diện gửi heartbeat và trả khoá khi rời màn hình. Khoá hết hạn nếu không được gia hạn; người khác không giữ khoá nhận lỗi `LOCKED`.

19. **Có thể đăng nhập nhiều trình duyệt cùng tài khoản không?**

    Mỗi tài khoản có một phiên; đăng nhập mới kết thúc phiên cũ. Tài khoản demo cần được phân riêng cho người điều khiển và người xem.

20. **Trang Admin làm được gì?**

    Admin có thể quản lý tài khoản, xem giới hạn/tài nguyên/tác vụ, xem audit và dùng chế độ acting-as. Hành động thay đổi được ghi audit; demo chỉ dùng thao tác đã được duyệt.

21. **X-Forwarded-For có được tin từ mọi client không?**

    Không. Uvicorn được cấu hình chỉ tin proxy đã chỉ định; Compose gắn API trực tiếp vào loopback và frontend chuyển tiếp request. Không mở backend ra mạng công cộng hoặc tin header do client tự gửi.

22. **Ứng dụng có HTTPS không?**

    Compose hiện không tự cấu hình HTTPS và cookie không đặt cờ `Secure`. Hướng dẫn vận hành giới hạn truy cập vào LAN/tailnet; không công bố dịch vụ trực tiếp lên Internet.

23. **Có sao lưu và khôi phục không?**

    Có script backup/restore. Backup ghi SQLite và volume MinIO trong cùng lượt dừng dịch vụ; restore thay dữ liệu bằng bản sao lưu. Phải kiểm thử khôi phục trên máy demo trước khi dựa vào nó.

24. **Presence có realtime không?**

    Không phải truyền tức thời qua WebSocket. Trình duyệt gửi vị trí định kỳ và làm mới danh sách; trạng thái online có thể trễ. Vị trí hiện tại lưu trong bộ nhớ backend, còn lần thấy cuối lưu trong DB.

25. **Mạng ngoài có bắt buộc không?**

    Không cho API, viewer và dữ liệu đã có sẵn nếu image/assets đã tải trước. Nền bản đồ lấy từ dịch vụ ngoài; khi offline có thể không hiện nền, nhưng footprint và nội dung ứng dụng vẫn dùng được.

## Hiệu năng, giới hạn và kiểm thử

26. **Viewer có tải toàn bộ tile vào trình duyệt không?**

    Không. Potree dùng octree và tải các node theo camera/LOD; point budget giới hạn lượng điểm hiển thị. Băng thông, WebGL và GPU vẫn ảnh hưởng trải nghiệm.

27. **Worker có phải worker do nhóm viết không?**

    Không. Viewer dùng decoder worker có trong Potree để giải mã dữ liệu octree; backend có hàng đợi xử lý. Tài liệu `workers.md` mô tả giới hạn vòng đời của worker Potree.

28. **Máy yếu hoặc không có GPU thì sao?**

    Thử giảm point budget trong viewer và dùng browser hỗ trợ WebGL đã kiểm tra. Không hứa FPS cố định; cần đo lại trên đúng laptop, dữ liệu và trình duyệt trình diễn.

29. **Giới hạn upload, RAM/CPU và disk nào đang áp dụng?**

    Compose mặc định giới hạn upload ở 512 MiB, cảnh báo site từ 50 triệu điểm và từ chối vượt 150 triệu điểm. Cấu hình Compose mặc định giới hạn backend 12 GiB/8 CPU, MinIO 2 GiB; cache tối đa 20 GiB và giữ tối thiểu 5 GiB trống. Đây là giới hạn cấu hình, không phải kết quả benchmark; Admin/API limits phản ánh cấu hình đang chạy.

30. **Có thể khẳng định site nhiều tile hoặc tile lớn chạy trong bao lâu không?**

    Chưa thể khái quát. Benchmark hiện có giới hạn dữ liệu và cấu hình máy đo riêng; tile Auckland, site nhiều tile và laptop demo phải được đo/kiểm tra trực tiếp trước khi nêu kết quả.

31. **Đã kiểm thử những gì?**

    Repository có backend unit/API tests, frontend unit tests, Playwright browser tests, lint/format/typecheck/build và script smoke test đầu cuối. Từng lệnh phải được chạy trên commit demo nếu muốn báo kết quả của buổi demo.

32. **CI kiểm tra gì?**

    Workflow kiểm tra backend lint/format/tests, frontend lint/format/client sinh/typecheck/unit/browser tests/build và Docker images. Kết quả phải được xác nhận trên PR; không suy ra xanh chỉ từ việc có workflow.

33. **Điểm giới hạn nào cần nêu với hội đồng?**

    Chỉ hỗ trợ các định dạng/recipe đang có; Build/export cần tài nguyên máy; browser cần WebGL; nền bản đồ phụ thuộc mạng ngoài. Presence không tức thời và job chạy có thể bị gián đoạn khi backend khởi động lại.

34. **Nhóm làm gì nếu chưa kiểm tra được một bước?**

    Nói rõ bước chưa xác minh, cho biết đang dùng site/export có sẵn hoặc video/ảnh, và không mô tả fallback như một lần chạy thành công trực tiếp.

35. **Ai trả lời phần nào?**

    Theo phân công buổi demo: Duy điều phối và trả lời đăng nhập/Admin; Quang trả lời bản đồ/viewer/WebGL; Phúc trả lời Build, export, lưu trữ và backup. Người khác bổ sung khi cần, đây không phải tuyên bố vai trò cố định.
