# Hướng dẫn sử dụng Point Cloud Explorer

Tài liệu dành cho người dùng Point Cloud Explorer: viewer, editor và admin. Cài đặt và chạy máy chủ xem ở [OPERATIONS.md](OPERATIONS.md). Giao diện ứng dụng bằng tiếng Anh, nên tên nút và thông báo được giữ nguyên và in **đậm**.

## 1. Tổng quan

Point Cloud Explorer lưu tile LiDAR (LAS/LAZ) của nhóm trên máy chủ và cho phép xử lý chúng trên trình duyệt, mỗi lần một site. Site là một vùng nhỏ hơn của project, được cắt ra từ các tile và mở trong viewer 3D Potree.

Luồng làm việc thường gặp:

```
project → upload tile → khoanh site → Build → kiểm tra và chỉnh trong 3D → Rebuild → Export LAZ/LAS
```

Ứng dụng có hai trang chính:

| Trang | Địa chỉ | Dùng để |
|---|---|---|
| Bản đồ chính | `/` | Mọi project trên một bản đồ: tile, site, annotation, phạm vi export. Mọi thứ có thể xem hoặc làm đều nằm trong panel bên phải. |
| Site trong 3D | `/projects/<project>/sites/<site>` | Một site trong 3D, với panel bên có các tab: Info, Camera, Display, Measure, Annotate, Cut, Filter, Polygon, Recipe. |

Ngoài ra còn có viewer chỉ đọc cho một export (`/exports/<id>`), trang Admin (`/admin`, chỉ admin) và trang đăng nhập. Các địa chỉ cũ (`/projects`, `/upload`, `/exports`, `/projects/<id>/map`, `/projects/<id>/annotations`) vẫn dùng được: chúng mở bản đồ chính ở đúng phần tương ứng.

### Vai trò

| Vai trò | Được làm |
|---|---|
| viewer | Xem mọi thứ, đo trong 3D (không lưu), tải export và annotation, kiểm tra file trên máy (không upload). |
| editor | Mọi việc của viewer, cộng thêm thay đổi project. Hầu hết thay đổi chỉ làm được sau khi bấm **Edit** trên project. |
| admin | Một editor có thêm quyền quản lý tài khoản ở trang Admin. Chỉ có một tài khoản admin, tên `admin`. |

### Edit và khoá project

Mở project hay site không bao giờ khoá nó. Muốn thay đổi project, bấm **Edit** (trên panel bản đồ hoặc trong trang 3D). Thao tác này lấy khoá của project: mỗi lúc chỉ một người được sửa một project. Trước khi bấm Edit, các công cụ vẫn hiện nhưng bị tắt, và tooltip cho biết lý do (ví dụ "Press Edit first").

- Khi bạn đang giữ khoá, nút đổi thành **Done editing**. Bấm nút này khi xong để người khác có thể sửa.
- Khoá vẫn giữ khi bạn chuyển giữa bản đồ và trang 3D của cùng project. Mở project khác trên bản đồ sẽ kết thúc chỉnh sửa.
- Đóng tab trình duyệt sẽ trả khoá. Khoá không được gia hạn (ví dụ máy vào chế độ ngủ) sẽ hết hạn sau mười phút.
- Nếu người khác đang giữ khoá, panel cho biết là ai ("*tên* is editing this project"). Bạn vẫn xem được. Nếu bạn mất khoá, một banner đề nghị **Take the lock again**.

Một số thay đổi tự lấy khoá trong chốc lát mà không cần Edit: đổi tên hoặc xoá project từ danh sách project, upload vào project mới, và xoá export. Chúng thất bại nếu người khác đang sửa project đó.

## 2. Đăng nhập và tài khoản

Đăng nhập bằng username và mật khẩu admin cấp cho bạn. Link mở trước khi đăng nhập (ví dụ link tới một site) sẽ được mở sau khi đăng nhập.

- **Mỗi tài khoản một phiên.** Đăng nhập ở thiết bị hoặc trình duyệt khác sẽ kết thúc phiên trước. Trình duyệt cũ quay về trang đăng nhập với thông báo "Your session ended: this account signed in on another device, or the session expired." Phiên cũng kết thúc sau 12 giờ (mặc định của máy chủ).
- **Đổi mật khẩu:** biểu tượng ổ khoá cạnh tên bạn trên thanh trên cùng. Cần nhập mật khẩu hiện tại.
- **Đăng xuất:** nút Log out trên thanh trên cùng.

Thanh trên cùng còn có:

| Mục | Hiển thị |
|---|---|
| Admin | Trang Admin (chỉ admin). |
| Limits | Giới hạn của máy chủ: cỡ upload, cỡ site, job, đĩa trống, điều xảy ra khi khởi động lại. Xem [mục 12](#12-giới-hạn-và-khởi-động-lại-máy-chủ). |
| *N* online | Mọi người có tài khoản: ai đang online, đang xem gì ("Looking in 3D: Site 2 (Kiama)"), ai đang sửa project nào, và lần cuối người khác xuất hiện. Bấm vào một người để tới chỗ người đó đang xem. |
| Tên và vai trò của bạn | Avatar và nhãn vai trò. |

Project và site còn hiện **Here now:** những người khác đang ở cùng project, có chữ "editing" nếu họ giữ khoá.

## 3. Bản đồ chính

Bản đồ nằm bên trái; panel bên phải chứa danh sách và công cụ. Kéo cạnh trái của panel để đổi kích thước. **Panel** (góc trên bên phải bản đồ) ẩn hoặc hiện panel.

### Điều khiển bản đồ

| Điều khiển | Tác dụng |
|---|---|
| Tile codes | Ẩn hoặc hiện nhãn tile. Đường viền vẫn còn. |
| Names | Ẩn hoặc hiện tên annotation. Ghim vẫn còn. |
| OpenStreetMap / Esri World Imagery | Bản đồ nền. Mặc định là ảnh vệ tinh. Lựa chọn được nhớ trong trình duyệt này. |
| All | Zoom tới mọi project đang hiện trên bản đồ. |
| Project | Zoom tới project đang mở (chỉ khi có project đang mở). |
| La bàn (góc trên bên trái) | Bản đồ xoay được bằng **Shift + lăn chuột** hoặc hai ngón tay. La bàn hiện hướng; bấm vào để đưa hướng bắc lên trên. |
| Toạ độ (dưới cùng) | Vĩ độ và kinh độ (WGS84, 6 chữ số thập phân) dưới con trỏ. |
| Chú giải (dưới cùng) | Màu của mỗi project đang hiện trên bản đồ. |

Bản đồ nền tải từ máy chủ bên thứ ba (OpenStreetMap và Esri), những máy chủ này thấy được vùng bạn đang xem.

### Bấm vào bản đồ

Bấm vào bản đồ mở một popup liệt kê mọi thứ dưới điểm đó, mỗi mục có nút riêng:

| Dưới điểm bấm | Nút |
|---|---|
| Một site | **Open in 3D**, **Show** (mở project với site được chọn), **Copy to active survey** (editor, xem [Site](#5-site)). |
| Một tile của project đang mở | **Make site** (editor), **Show in list**. |
| Tile của project khác | **Go to project**. |
| Phạm vi một export | **Show export**. |

### Danh sách project (trang chủ)

Khi không mở project nào, panel hiện:

- **Search** trên project, site, tile, annotation và export (từ 2 ký tự, tối đa 40 kết quả). Chọn một kết quả để mở.
- **Show on the map:** bật tắt Tiles, Sites, Annotations và Export extents.
- **Projects:** mỗi dòng có số tile và site, số điểm, diện tích và người đang sửa.
  - Ô chọn ẩn hoặc hiện project trên bản đồ (nhớ trong trình duyệt này). **Show all / Hide all** áp cho mọi project.
  - **Solo** chỉ hiện project đó (bấm lần nữa để hiện tất cả). **Zoom** zoom tới project.
  - Bấm vào tên để mở project.
  - Editor còn có tay kéo để sắp xếp danh sách (thứ tự dùng chung cho mọi người) và nút **...** để đổi tên, đổi màu, lên/xuống hoặc xoá project.
- **Exports (*N*)**: danh sách export. Xem [mục 9](#9-export).
- **New project from files** (viewer thấy **Inspect files**): nút **Folder** và **Files**. Xem [mục 4](#4-project-và-tile).

### Link, đối tượng đang xem và nút Back

Thanh địa chỉ luôn phản ánh thứ bạn đang xem, nên có thể sao chép và gửi cho người khác:

- `/?project=<id>` mở một project.
- `&focus=site:<id>`, `tile:<id>`, `annotation:<id>` hoặc `export:<id>` chọn thêm đối tượng đó và zoom tới.
- `/?view=exports` mở danh sách export.

Mỗi lần **Show** là một bước trong lịch sử trình duyệt, nên nút Back quay về thứ bạn xem trước đó. Link vẫn dùng được khi đi qua trang đăng nhập.

## 4. Project và tile

### Kiểm tra file trước khi upload

Point Cloud Explorer chỉ đọc header của mỗi file LAS/LAZ ngay trong trình duyệt (vài KB mỗi file). Không có gì được upload cho tới khi bạn bấm Upload.

1. Trên panel trang chủ, bấm **Folder** (cả thư mục, gồm thư mục con) hoặc **Files** (một hoặc nhiều file `.las`/`.laz`). Các file khác trong thư mục (DEM, báo cáo) bị bỏ qua và được đếm.
2. Footprint hiện trên bản đồ dạng viền hồng nét đứt, và panel liệt kê các file theo survey, kèm số điểm, CRS và diện tích mỗi survey. Survey lớn nhất được đánh dấu **largest** và được chọn mặc định.
3. Bấm vào footprint trên bản đồ, hoặc ô chọn trong danh sách, để thêm hoặc bỏ một file. Ô chọn của survey chọn mọi file của survey đó. Tooltip của footprint cho biết nó có chồng lên file đã chọn khác hay không.
4. File không dùng được nằm dưới **Not usable** kèm lý do: không phải header LAS/LAZ, không khai báo hệ toạ độ, hoặc file không được hỗ trợ.
5. Editor: nhập **Project name** (mặc định là tên thư mục) và bấm **Upload *N* files**. Thanh tiến độ hiện cho từng file. File lỗi được liệt kê; các file còn lại vẫn được giữ. **Discard** xoá kết quả kiểm tra.

Chồng lấn chỉ được kiểm tra giữa các file bạn đã chọn, không so với tile đã có trên máy chủ.

### Survey

Một project có thể chứa nhiều survey (ví dụ hai chuyến bay trên cùng khu vực, hoặc dữ liệu giao theo GDA94 và GDA2020). Point Cloud Explorer tự xếp tile vào survey dựa trên tên file (phần trước các số tile ở cuối), CRS và chồng lấn: tile cùng survey nằm cạnh nhau; tile chồng lên một tile của survey quá 20% (của tile nhỏ hơn) sẽ vào survey khác, hoặc mở survey mới.

Khi mở project, tab **Tiles** liệt kê các survey:

| Đánh dấu | Ý nghĩa |
|---|---|
| Active | Survey bạn đang làm việc. Tile của nó được vẽ đầy đủ; tile của survey khác là viền xám nét đứt. Site mới dùng survey active. Bấm tên survey để đặt nó thành active và zoom tới. |
| Default | Survey lớn nhất. CRS của nó là CRS của project. |
| Overlaps another survey | Tile của nó phủ cùng mặt đất với tile của survey khác. |
| CRS differs | CRS của nó khác CRS của project. Tile của nó được vẽ màu cam. |

Mũi tên cạnh mỗi survey mở danh sách tile của survey. Mỗi dòng tile có **Make site** và nút xoá (cả hai cần Edit).

### Mở một project

Bấm vào project trong danh sách, hoặc **Go to project** trong popup bản đồ. Panel hiện:

- Tile và survey, CRS, số điểm và diện tích, số site đã sẵn sàng trên tổng số, người tạo và người đang sửa.
- **Note:** ghi chú tự do cho project. Editor thêm hoặc sửa sau khi bấm Edit.
- **Zoom** và **Edit / Done editing**.
- Công cụ editor (tắt cho tới khi bấm Edit): **Add tiles**, **Draw site**, **Site from tiles**, **Site from coordinates**.
- **Manage project** (editor): đổi tên, màu, xoá.
- Các tab: **Tiles**, **Sites**, **Annotations**, **Exports**.
- **All projects** quay lại danh sách.

### Thêm tile vào project

Bấm **Edit**, rồi **Add tiles**. Chọn một thư mục; bước kiểm tra như trên sẽ chạy, và tile đã có vẫn hiện trên bản đồ bên dưới các footprint mới. Bấm Upload.

- Mỗi file tối đa 512 MB (mặc định của máy chủ).
- File trùng tên và kích thước với một tile đã có trong project bị từ chối.
- File không có hệ toạ độ bị từ chối.

### Xoá tile

Bấm Edit, rồi nút xoá trên dòng của tile trong tab Tiles. File bị xoá khỏi máy chủ. Các site đã build từ tile đó được đánh dấu **Needs rebuild**; chúng vẫn hiện bản build cũ cho tới khi build lại, và lần build lại sẽ không còn điểm của tile đó. Không hoàn tác được.

### Quản lý project

Từ **Manage project** (project đang mở) hoặc nút **...** (danh sách project):

| Thao tác | Ghi chú |
|---|---|
| Rename | Lấy khoá trong chốc lát nếu bạn chưa bấm Edit. |
| Colour | Chọn một ô màu, hoặc **Default** để dùng màu tự động. Dùng chung cho mọi người; không cần khoá. |
| Up / Down | Chỉ trong danh sách project. |
| Delete project | Xoá tile, site và annotation của project khỏi máy chủ. Export đã tạo vẫn tải được (dạng orphan). Không hoàn tác được. |

## 5. Site

Site là một hình chữ nhật hoặc polygon nằm trong một survey của project. Site có trạng thái, một recipe các bước chỉnh sửa và, khi đã build, dữ liệu 3D riêng.

### Tạo site

Bấm **Edit** trước. Sau đó dùng một trong các cách:

| Cách | Thực hiện |
|---|---|
| Draw site | Bấm một góc trên bản đồ, rồi góc đối diện. Trên bản đồ đang xoay, hình chữ nhật xoay theo. Tích **Snap to tile corners** để điểm bấm bắt vào góc tile gần đó (nhớ trong trình duyệt này). |
| Site from tiles | Bấm các tile trên bản đồ để thêm hoặc bỏ, rồi **Make site**. Các tile phải cùng survey, phải liền nhau và không để lại lỗ. Khe hở nhỏ giữa các tile cạnh nhau được lấp. |
| Make site (một tile) | Nút **Make site** trên dòng tile hoặc trong popup của tile. Site đúng bằng tile đó, đặt tên theo mã tile. |
| Site from coordinates | Nhập North, South, West và East theo độ thập phân WGS84 (giống số hiện ở toạ độ con trỏ). Hộp được xem trước trên bản đồ. **Zoom to it** zoom tới đó. |
| Copy to active survey | Trên một site thuộc survey không active: tạo site mới cùng đường viền, build từ survey active. |

Sau đó đặt tên site. Hộp thoại hiện diện tích và cảnh báo khi trên 5 km². Tên site phải duy nhất trong project. Site phải chồng lên ít nhất một tile của survey. **Esc** huỷ việc vẽ, chọn tile và nhập toạ độ.

### Tab Sites

Mỗi site hiện trạng thái và số điểm. Site của survey không active bị làm mờ và có ghi chú.

| Trạng thái | Trên bản đồ | Ý nghĩa |
|---|---|---|
| Not built | Viền xanh nét đứt | Chưa có dữ liệu 3D. |
| Building | Tím, nét đứt chuyển động | Đang build hoặc đang chờ trong hàng đợi. |
| Ready | Xanh | Đã build và mới nhất. |
| Needs rebuild | Cam | Recipe đã đổi, hoặc một tile đã bị xoá, kể từ lần build cuối. Bản build cũ vẫn được hiện. |
| Failed | Đỏ, gạch chéo | Lần build cuối lỗi. Bản build trước (nếu có) vẫn được hiện. |

Nút trên mỗi site: **Open in 3D**, và khi đã Edit thì đổi tên và xoá. Xoá site sẽ xoá đường viền và dữ liệu làm việc của nó. Annotation của site vẫn ở trong project (không còn gắn với site) và export của nó vẫn còn (dạng orphan).

### Ước lượng kích thước và giới hạn

Máy chủ ước lượng số điểm một lần build sẽ có, từ các tile mà site phủ và trước khi áp recipe. Trang 3D hiện số này ở tab Info ("Estimated size").

| Ước lượng | Điều xảy ra |
|---|---|
| Tới 50 triệu điểm | Bình thường. |
| Trên 50 triệu điểm | Cảnh báo: "Large site... The build may take several minutes." |
| Trên 150 triệu điểm | Build bị từ chối: "Too large to build". Vẽ site nhỏ hơn hoặc chia nhỏ. |

Đây là mặc định của máy chủ; hộp **Limits** hiện giá trị đang dùng.

## 6. Site trong 3D

Mở site bằng **Open in 3D**. Khung 3D bên trái, panel bên phải (đổi kích thước được; **Panel** ẩn nó).

Phần trên của panel có:

- **Back to the map** (mở bản đồ với site này được chọn), tên và trạng thái site, và tên project.
- Danh sách các site khác của project, để chuyển qua lại.
- **Edit / Done editing** (editor) hoặc nhãn **Viewer**.
- **Rebuild** và **Export** (editor, cần Edit).
- **Background**, **Box**, **Pins**, **Names**, **FPS**, **Keys** (xem dưới).

### Build và build lại

Site mới chưa có dữ liệu 3D. Bấm **Build** ở giữa khung xem (editor, sau khi Edit). Build cắt site từ các tile của survey, áp recipe và chuẩn bị dữ liệu xem 3D. Khung xem hiện "Waiting in the queue..." hoặc thanh tiến độ.

- Máy chủ chạy build lần lượt từng cái; các build khác chờ trong hàng đợi. Mỗi bước dừng sau 10 phút.
- Khi recipe đổi, site thành **Needs rebuild** và banner báo: "Recipe changed: the 3D view still shows the last build." Bấm **Rebuild**. Export bị tắt cho tới lúc đó.
- Nếu build lỗi, banner hiện lý do và bản build trước vẫn được hiện. Bấm Rebuild để thử lại.
- Viewer thấy "An editor has not built this site yet" hoặc "An editor has to rebuild this site."

### Camera

| Thao tác | Orbit (mặc định) | Fly |
|---|---|---|
| Xoay / nhìn | Kéo chuột | Kéo chuột |
| Pan | Kéo chuột phải | — |
| Zoom | Lăn chuột | — |
| Di chuyển | — | W A S D hoặc phím mũi tên; R lên, F xuống |
| Tốc độ | — | Lăn chuột, hoặc thanh Speed (0,1 tới 1000 m/s) |
| Bay tới một điểm | Nhấp đúp vào điểm (điểm thành tâm orbit) | — |
| Cảm ứng | Một ngón xoay, hai ngón pan, chụm ngón zoom | — |

Tab **Camera** còn có:

- **Projection:** Perspective (có thanh Field of view, 20° tới 100°) hoặc Orthographic (mặt bằng và mặt cắt đúng tỉ lệ; lăn chuột để zoom).
- **Views:** Top (1), Front (2), Side (3), Zoom to extent (Z), Reset view (R).

### Hiển thị

Tab **Display**:

| Cài đặt | Ghi chú |
|---|---|
| Colour by | RGB, Elevation, Intensity hoặc Classification. Chế độ mà file không có bị tắt ("not in this file"). Cloud không có giá trị RGB thật mở ở Classification (hoặc Elevation nếu không có lớp). |
| Elevation colours | Spectral (mặc định), Viridis, Inferno, Plasma, Magma, Turbo, Topo (đất liền), Terrain (có nước), Rainbow, Grayscale. Chọn một dải sẽ chuyển sang Colour by Elevation. |
| Elevation range | Thanh From/To: nơi dải màu độ cao bắt đầu và kết thúc. **Use the full range** đặt lại. Chỉ với Colour by Elevation. |
| Show classes | Xem dưới. |
| Background | Dark gradient (mặc định), Light gradient, Black, Light grey, White. Nhớ trong trình duyệt này cho mọi site. |
| Point size | 0,5 tới 8. **Alt + lăn chuột** trên khung 3D cũng đổi được. |
| Point budget | Số điểm trình duyệt vẽ cùng lúc: từ Minimal (100 nghìn) tới Maximum (8 triệu), mặc định Standard (1 triệu). Nó giới hạn việc vẽ, không giới hạn dữ liệu. Trên thiết bị cảm ứng báo có 4 GB bộ nhớ trở xuống, ban đầu chọn Light (300 nghìn). |
| Eye-dome lighting | Tô bóng điểm theo độ sâu để hình dạng nổi lên mà không cần màu, có thanh Strength và Radius. Mặc định tắt; một số trình duyệt không vẽ được. |

Cài đặt camera và hiển thị được giữ theo từng site khi tab trình duyệt còn mở, và đặt lại khi tải lại trang (trừ nền).

### Show classes và chú giải phân loại

**Show classes** (tab Display) chỉ ẩn lớp khỏi khung xem. Lớp bị ẩn không được vẽ ở bất kỳ chế độ màu nào và không chọn được. Không có gì được lưu vào site, bản build hay export. Muốn bỏ lớp khỏi bản build, dùng tab **Filter**.

- Preset: All, None, Ground only, Ground + water, Vegetation, Buildings, CloudCompare keep set (2, 3, 4, 5, 6, 9), và **Invert**.
- Mỗi dòng lớp có ô chọn, số điểm, và **only** để chỉ hiện lớp đó.
- Mặc định danh sách chứa các lớp có trong site; **All standard classes** hiện các lớp còn lại.

Với **Colour by: Classification**, chú giải xuất hiện ở dưới khung 3D. Bấm một dòng để ẩn hoặc hiện lớp; **Alt + bấm** (hoặc nhấn giữ) để chỉ hiện lớp đó, làm lại để hiện tất cả. Ở các chế độ màu khác, một nhãn nhỏ cho biết có bao nhiêu lớp đang ẩn, kèm **Show all**.

### Box, Pins, Names, FPS, Keys

| Nút | Phím tắt | Tác dụng |
|---|---|---|
| Background | B | Nền tiếp theo. |
| Box | X | Hộp bao của cloud của site. |
| Pins | H | Bật tắt annotation (ghim, đường, vùng và tên). |
| Names | L | Bật tắt tên annotation; ghim vẫn còn. |
| FPS | P | Panel tốc độ khung hình, số điểm đang hiện, point budget, số node và điểm đã nạp, bộ nhớ cloud và JS heap. |
| Keys | ? | Bảng phím tắt. |

Box, Pins và Names được nhớ trong trình duyệt này. Sau mỗi phím tắt, một nhãn ngắn ở dưới khung xem cho biết điều gì đã đổi (ví dụ "Point budget: High (2M points)").

### Info

Tab **Info** hiện ghi chú của site (editor sửa được sau khi Edit), trạng thái và lỗi build nếu có, survey, CRS, số bước recipe, số điểm, kích thước ước lượng, tile đã dùng, người tạo, id dataset, và metadata LAS của dữ liệu đã build.

## 7. Công cụ và recipe

Mỗi site có một **recipe**: danh sách có thứ tự các bước chỉnh sửa mà build áp lên tile gốc. Tile không bao giờ bị thay đổi. Sửa recipe trong các tab Cut, Filter và Polygon; xem và sắp xếp lại trong tab Recipe. Thay đổi được lưu tự động sau một khoảng ngắn ("Saved. Rebuild the site to see the result.").

**Xem trước và build.** Các tab Cut, Filter và Polygon hiện tác dụng trong khung 3D ngay lập tức, trước khi lưu. Kết quả thật chỉ có sau **Rebuild**.

Công cụ recipe cần **Edit** và site đã build (cloud phải đang hiện). Khi một công cụ đang làm dở (đã đặt hộp, chưa áp bộ lọc, đang vẽ polygon hoặc phép đo), các tab khác bị khoá cho tới khi bạn hoàn tất hoặc huỷ; một dấu chấm trên tab cho biết công cụ đang dùng. Rời tab sẽ kết thúc công cụ của tab đó.

### Measure

Viewer cũng dùng được (phép đo của viewer không được lưu).

1. Chọn **Point**, **Distance** hoặc **Area**, rồi **Start measuring**.
2. Bấm vào các điểm của cloud. Điểm chọn bắt vào điểm dưới con trỏ (trong phạm vi 7 px). Giá trị theo CRS của site.
   - Point: E (X), N (Y), Z, lớp, cường độ, số thứ tự phản xạ.
   - Distance: tổng chiều dài 3D, chiều dài ngang, chênh cao, và với từng đoạn: ngang, 3D, Δz và độ dốc. Kết thúc bằng **Enter** hoặc nhấp đúp.
   - Area: diện tích ngang, chu vi, chu vi 3D, các góc. Đóng vùng bằng cách bấm vào điểm đầu, **Enter** hoặc nhấp đúp. Có cảnh báo nếu đường viền tự cắt.
3. **Backspace** bỏ điểm cuối; **Esc** xoá phép đo.
4. Editor đã Edit: **Save as annotation** lưu phép đo thành annotation kèm các giá trị.

**Annotation điểm nhanh** (chế độ Point, đã Edit): tích "Save every picked point as an annotation" và đặt tên kết thúc bằng `#` và một số, ví dụ `Survey#0`. Mỗi lần bấm lưu một annotation điểm và số tăng thêm một.

Phép đo chỉ tồn tại khi tab Measure còn mở. Cloud theo độ (CRS địa lý) không cho chiều dài hay diện tích.

### Annotate

Bấm **Add in 3D** (hoặc **N**), rồi bấm vào một điểm của cloud. Điền tiêu đề, ghi chú (không bắt buộc) và thuộc tính (không bắt buộc, cặp tên = giá trị, tối đa 32). Annotation giữ x, y, z đã chọn theo CRS của site, và máy chủ thêm kinh độ, vĩ độ. **Esc** huỷ việc chọn điểm.

Tab liệt kê các annotation nằm trong site; bấm một annotation để bay tới. Tab cũng cho biết có bao nhiêu annotation của project nằm ngoài site, kèm link tới bản đồ, và có nút xuất KML và CSV.

### Cut (hộp cắt)

Chỉ giữ các điểm bên trong một hộp.

1. **Add box section.** Một hộp xuất hiện quanh cloud.
2. Kéo các quả cầu màu trên mặt hộp để đổi kích thước, các thanh để di chuyển và cung tròn để xoay, hoặc nhập Centre (X, Y, Z), Size (X, Y, Z) theo mét và góc xoay quanh trục đứng.
3. "Hide the points outside the box now" xem trước phép cắt (mặc định bật).
4. **Apply box** thêm bước "giữ phần bên trong" vào recipe. **Cancel** bỏ hộp.

### Filter (giữ lớp trong bản build)

Chỉ giữ các lớp được tích; mọi lớp khác bị bỏ khi build lại site.

- Preset: Ground, Water, Vegetation, Buildings, CloudCompare keep set. Hoặc tích từng lớp, hoặc nhập danh sách như `2, 3-5, 9` (lớp bất kỳ từ 0 tới 255).
- **Exclude overlap points (LAS 1.2 class 12)** bỏ các điểm được đánh dấu chồng lấn giữa các dải bay, bất kể lớp.
- Nếu có lớp đang ẩn trong Show classes, **Use the classes shown in the view** điền form theo các lớp đang hiện.
- Khi tab đang mở, khung 3D chỉ hiện các lớp mà bộ lọc giữ.
- **Apply filter** (hoặc **Update filter**) lưu bộ lọc. Mỗi recipe có một bộ lọc lớp; áp lần nữa sẽ thay bộ lọc cũ. **Revert** bỏ thay đổi chưa lưu; **Remove filter** xoá bước này.

### Polygon

Khoanh một vùng nhìn từ trên xuống để bỏ nhiễu hoặc chỉ giữ một phần.

1. **Top view** (không bắt buộc), rồi **Draw polygon**. Bấm vào khung 3D để đặt đỉnh. **Undo last vertex** bỏ một đỉnh.
2. Đóng polygon bằng cách bấm vào đỉnh đầu màu vàng hoặc **Close polygon**. **Reopen** quay lại vẽ.
3. Chọn **Remove inside** (bỏ các điểm bên trong) hoặc **Keep inside** (chỉ giữ chúng).
4. Không bắt buộc: **Only count points in a height range** (From Z, To Z). Khi đó chỉ các điểm vừa trong polygon vừa trong khoảng độ cao bị tác động.
5. "Hide the points it removes now" xem trước phép cắt. Bản xem trước chỉ xét đường viền trên mặt bằng, không xét khoảng độ cao.
6. **Apply polygon** thêm bước này. Polygon không được tự cắt.

### Recipe

Liệt kê mọi bước theo thứ tự kèm tác dụng ("Keeps the points inside the box", "Drops every other class"...). Khi đã Edit, bạn có thể đưa bước lên hoặc xuống và xoá bước. Các bước chạy từ trên xuống, trên tile gốc.

## 8. Annotation

Annotation là điểm, đường và vùng thuộc về một project. Chúng được thêm trong trang 3D của site (tab Annotate, hoặc lưu từ Measure), nơi độ cao cũng được chọn. Annotation hiện:

- Trong 3D, dạng ghim, đường và vùng bên trong site. Bấm vào để xem chi tiết. Annotation không có độ cao được vẽ ở độ cao giữa của site và ghi "no height".
- Trên bản đồ: ở bản đồ chính cho mọi project đang hiện, và trong tab **Annotations** của project đang mở. Chọn một annotation để zoom tới và xem chi tiết.

Chi tiết gồm ghi chú, số đo (với đường và vùng), lon/lat theo WGS84, x/y theo CRS đã lưu, z (độ cao khảo sát, không đổi datum), site, thuộc tính, và người thêm hoặc sửa. **Edit** và **Delete** cần Edit trên project. Khi project có đường hoặc vùng, một bộ lọc cho phép liệt kê All, Points, Distances hoặc Areas.

### Xuất KML hoặc CSV

**Export KML** và **Export CSV** (tab Annotations trên bản đồ, hoặc tab Annotate trong 3D) tải về mọi annotation của project, file tên `pce_<project>_annotations.kml` hoặc `.csv`.

| Định dạng | Nội dung |
|---|---|
| KML 2.2 | Mỗi annotation một placemark, theo WGS84. Annotation có độ cao được đặt đúng độ cao đã chọn (`absolute`, Google Earth hiểu là trên mực nước biển); annotation không có độ cao được bám mặt đất. Phần mô tả chứa số đo, toạ độ và thuộc tính. |
| CSV | UTF-8. Các cột: id, title, note, lon, lat, x, y, z, crs, site_id, created_by, created_at, kind, unit, length_2d, length_3d, height_diff, area, perimeter, wkt, rồi mỗi thuộc tính một cột. |

## 9. Export

Export là file LAZ hoặc LAS chứa dữ liệu 3D hiện tại của một site, lưu trên máy chủ.

### Tạo export

Trong trang 3D, bấm **Edit**, rồi **Export**. Site phải **Ready** (không đang build, không Needs rebuild, không lỗi). Chọn **LAZ** (nén) hoặc **LAS** (lớn hơn khoảng 10 lần), thêm ghi chú nếu muốn, và bấm **Export as LAZ/LAS**. Khi xong, chọn **Download** hoặc **See all exports**. Export chạy trong cùng hàng đợi từng-cái-một với build.

### Danh sách export

Mở từ **Exports (*N*)** trên panel trang chủ, hoặc từ tab **Exports** của project. Danh sách ở trang chủ chỉ gồm export của các project đang hiện trên bản đồ. Mới nhất ở trên.

- **Show** đặt phạm vi của export lên bản đồ và mở chi tiết: project và site, số điểm, kích thước, định dạng, CRS, các lớp được giữ, survey, các bước recipe, ghi chú, ngày và người tạo.
- Biểu tượng tải về tải một file.
- Tích nhiều export (hoặc ô chọn trên cùng để chọn tất cả) để **Download *N* as ZIP**, hoặc **Delete *N*** (editor).
- Phần chi tiết còn có **View in 3D**, **Open site in 3D**, **Delete** và **Close**.

Xoá export cần vai trò editor; khoá của project được lấy trong chốc lát, nên thao tác thất bại khi người khác đang sửa project đó.

### Export orphan

Khi site hoặc project bị xoá, export của nó vẫn còn. Chúng được đánh dấu **orphan** ("Its site was deleted" hoặc "Its project was deleted") và vẫn xem, tải hoặc xoá được. **Open site in 3D** không có với export orphan.

### View in 3D và Open site in 3D

| Nút | Mở |
|---|---|
| View in 3D | Chính file của export, chỉ đọc, tại `/exports/<id>`. Lần đầu, máy chủ chuẩn bị file để xem ("Preparing the 3D view"); các lần sau mở ngay. Bạn đổi được chế độ màu, dải màu độ cao, cỡ điểm (1 tới 6) và nền, và tải file về. Công cụ 3D và phím tắt không có ở đây. |
| Open site in 3D | Trang 3D hiện tại của site, với banner ghi tên export và các lớp của nó, và Show classes đặt theo các lớp đó. Site có thể đã thay đổi kể từ lúc export. |

## 10. Phím tắt

Phím tắt chỉ dùng trong trang 3D của site. Chúng không làm gì khi bạn đang gõ trong ô nhập, hoặc khi đang giữ một phím bổ trợ mà phím tắt không dùng (Ctrl+R vẫn tải lại trang). Bấm **?** hoặc **Keys** để xem bảng phím tắt.

### Camera

| Phím | Tác dụng |
|---|---|
| R | Đặt lại góc nhìn (không áp dụng ở chế độ fly, nơi R là bay lên) |
| C | Camera orbit hoặc fly |
| O | Phối cảnh hoặc trực giao |
| Z | Zoom vừa phạm vi |
| 1 | Nhìn từ trên |
| 2 | Nhìn từ trước |
| 3 | Nhìn từ bên |
| Nhấp đúp | Bay tới điểm (điểm thành tâm orbit) |

### Hiển thị

| Phím | Tác dụng |
|---|---|
| K | Chế độ màu tiếp theo (RGB, độ cao, cường độ, lớp) |
| G | Dải màu độ cao tiếp theo (chuyển sang Colour by Elevation) |
| X | Bật tắt hộp bao site |
| H | Bật tắt annotation |
| L | Bật tắt tên annotation |
| - | Ít điểm hơn (giảm point budget) |
| = | Nhiều điểm hơn (tăng point budget) |
| E | Bật tắt eye-dome lighting |
| B | Nền tiếp theo |
| Alt + lăn chuột | Cỡ điểm |
| Alt + bấm | Dòng chú giải: chỉ hiện lớp đó (làm lại: hiện tất cả) |

### Công cụ

| Phím | Tác dụng |
|---|---|
| N | Annotate: bấm vào một điểm (cần Edit và cloud đã nạp; Esc huỷ) |
| Enter | Measure: kết thúc đường hoặc vùng |
| Backspace | Measure: bỏ điểm cuối |
| Esc | Huỷ chọn điểm, xoá phép đo, bỏ chọn annotation |

### Panel

| Phím | Tác dụng |
|---|---|
| [ | Tab panel trước |
| ] | Tab panel sau |
| P | Panel FPS và bộ nhớ |
| ? | Danh sách phím tắt |

### Chế độ fly

Ở chế độ fly (C), **W A S D** hoặc phím mũi tên để di chuyển, **R** bay lên, **F** hạ xuống, và lăn chuột đổi tốc độ.

Trên bản đồ chính, **Esc** huỷ vẽ site, chọn tile và nhập toạ độ.

## 11. Admin

Nút **Admin** trên thanh trên cùng mở trang Admin (chỉ admin). **Back** quay về chỗ bạn vừa ở. Các tab tự làm mới khi đang mở.

### Accounts

- **Tài khoản mới:** username, vai trò (viewer hoặc editor) và mật khẩu, rồi **Create**.
- Bảng hiện vai trò, trạng thái (online, lần cuối xuất hiện, bị vô hiệu hoá), số phiên, project đang sửa, và số đối tượng đã tạo của mỗi tài khoản.
- **Role:** đổi giữa viewer và editor. Không ai khác có thể thành admin.
- **Password:** đặt mật khẩu mới. Các phiên của tài khoản kết thúc; người dùng đăng nhập lại bằng mật khẩu mới.
- **Sign out:** kết thúc các phiên của tài khoản.
- **Disable / Enable:** tài khoản bị vô hiệu hoá không đăng nhập được.
- **Delete:** chỉ cho tài khoản chưa tạo gì (không có project, site, export hay annotation). Với các tài khoản khác, hãy vô hiệu hoá.
- **Act as:** dùng ứng dụng dưới danh nghĩa tài khoản đó, để xem họ thấy gì hoặc sửa giúp họ. Một thanh đỏ trên cùng ghi "admin is acting as ...". Mọi thay đổi được ghi là admin hành động thay tài khoản đó. Không đổi mật khẩu được trong lúc hành động thay. **Stop acting** trên thanh đỏ quay về tài khoản của bạn và trang Admin.

Bạn không thể đổi vai trò, vô hiệu hoá, đăng xuất hay xoá chính tài khoản của mình từ bảng này.

### Server

Tải CPU, bộ nhớ, đĩa trống, thời gian API đã chạy, dung lượng mỗi project, và các job (build và export) đang chạy hoặc đang chờ kèm tiến độ. Làm mới mỗi 5 giây.

### Assets

![Tab Assets](images/admin-assets.jpg)

Mọi file đã lưu (tile, site, export, point cloud, khác) kèm project, kích thước, trạng thái và người tạo, lớn nhất ở trên. Lọc theo loại hoặc theo tên, project hay ghi chú. File có trạng thái **missing** hoặc **unreferenced** được tô nổi.

### Activity log

Mọi thay đổi: khi nào, ai (và "as" ai khi hành động thay), làm gì, trên đối tượng nào, và đã thực hiện hay bị từ chối. Lọc theo tài khoản hoặc văn bản, hoặc tích **Refused only**.

## 12. Giới hạn và khởi động lại máy chủ

Hộp **Limits** trên thanh trên cùng hiện giá trị đang dùng của máy chủ. Mặc định:

| Giới hạn | Mặc định |
|---|---|
| Upload | LAS hoặc LAZ, tối đa 512 MB mỗi file |
| Ngưỡng cảnh báo cỡ site | 50 triệu điểm (khoảng 5 km² ở mật độ 10 điểm/m²) |
| Cỡ site tối đa | 150 triệu điểm; vượt mức này Build bị từ chối |
| Job | Mỗi lúc một build hoặc export; các job khác chờ trong hàng đợi |
| Thời gian mỗi bước | Mỗi bước (cắt tile, chuẩn bị dữ liệu xem 3D) dừng sau 10 phút |
| Đĩa trống | Upload và job dừng khi còn dưới 5 GB |
| Point budget | Giới hạn những gì trình duyệt vẽ, không giới hạn dữ liệu |

**Khi máy chủ khởi động lại:**

- Build đang chạy bị lỗi "interrupted". Bấm Rebuild; bản xem 3D trước vẫn còn.
- Export đang chạy bị mất. Export lại.
- Dữ liệu, phiên và khoá chỉnh sửa được giữ.
