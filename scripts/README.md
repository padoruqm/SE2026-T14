# Scripts

Chạy từ thư mục gốc repository.

| Script | Việc làm |
|---|---|
| `backup.sh <thư mục>` | Sao lưu stack compose: tạm dừng stack để chụp `app.db` và volume MinIO ở cùng một trạng thái, rồi khởi động lại; lưu vào `<thư mục>/pce-<thời gian>/`. Xem [Vận hành](../docs/OPERATIONS.md#sao-lưu-và-khôi-phục) |
| `restore.sh <bản sao lưu>` | Kiểm tra archive và SQLite trước, dừng stack, thay cơ sở dữ liệu và bucket bằng bản sao lưu do `backup.sh` tạo, rồi khởi động lại (hỏi xác nhận; `RESTORE_YES=1` bỏ qua câu hỏi) |
| `smoke-test.sh [base-url]` | Kiểm tra đầu cuối qua nginx: đăng nhập, project, upload tile, build site, file 3D, export, tải về, dọn dẹp (`SMOKE_USER` / `SMOKE_PASSWORD`, mặc định `editor` / `editor-demo`). Chạy trước mỗi buổi demo ([kịch bản demo](../docs/DEMO.md)) |
| `fetch-potree.sh` | Tải Potree 1.8.2 (kiểm checksum) vào `frontend/public/potree`; image frontend cũng chạy script này |
| `generate-sample-las.py [--grid N] [--output path]` | File LAS 1.2 tổng hợp rất nhỏ (năm điểm, hoặc lưới N x N trên 100 m), EPSG:32648, chỉ dùng thư viện chuẩn; mặc định ghi `data/sample/demo.las` (file LAS/LAZ được Git-ignore) |
| `generate-potree-fixture.py`, `generate-footprint-fixture.py` | Sinh lại fixture dùng trong test frontend |
| `validate-commit-msg.sh` | Kiểm tra subject commit (`type(scope): subject`); dùng bởi hook pre-commit và CI |
| `validate-repository-layout.sh` | Kiểm tra các thư mục và file gốc bắt buộc đều có |
| `github/create-labels-and-milestones.sh` | Chỉ in kế hoạch label và milestone mặc định; chỉ gọi GitHub API khi truyền `--apply` |

Hook kiểm tra commit message: cài [pre-commit](https://pre-commit.com), rồi

```bash
pre-commit install --hook-type commit-msg
git config commit.template .gitmessage
```
