# Scripts

## Generate a sample point cloud

From the repository root, run:

```bash
python scripts/generate-sample-las.py
```

The script creates a deterministic, synthetic LAS 1.2 file at
`data/sample/demo.las` (under 1 KB, five points, EPSG:32648). It uses only Python's
standard library and does not download data. Pass `--output <path>` to choose a
different destination. LAS/LAZ files are Git-ignored; do not force-add the generated
sample to a commit.

Validate the generated sample with the backend test suite:

```bash
cd backend
python -m unittest discover -s tests -p test_sample_data_script.py
```

## Demo

[demo.md](demo.md) là hướng dẫn demo: chuẩn bị máy và dữ liệu, kịch bản từng bước kèm lời thoại, cách xử lý sự cố và mẫu bản ghi. Chạy `smoke-test.sh` trước mỗi buổi demo.

## Vận hành

Chạy từ thư mục gốc repository. Chi tiết trong [docs/OPERATIONS.md](../docs/OPERATIONS.md).

| Script | Việc làm |
|---|---|
| `backup.sh <thư mục>` | Sao lưu stack compose đang chạy: bản sao `app.db` (SQLite trực tuyến) và tarball volume MinIO, vào `<thư mục>/pce-<thời gian>/` |
| `restore.sh <bản sao lưu>` | Dừng stack, thay cơ sở dữ liệu và bucket bằng bản sao lưu do `backup.sh` tạo, rồi khởi động lại (hỏi xác nhận; `RESTORE_YES=1` bỏ qua câu hỏi) |
| `smoke-test.sh [base-url]` | Kiểm tra đầu cuối qua nginx: đăng nhập, dự án, upload tile, build site, file 3D, export, tải về, dọn dẹp (`SMOKE_USER` / `SMOKE_PASSWORD`, mặc định `editor` / `editor-demo`) |

## Local commit hook

Sau khi cài `pre-commit` theo tài liệu chính thức phù hợp với máy của bạn, chạy tại root repository:

```bash
pre-commit install --hook-type commit-msg
git config commit.template .gitmessage
```

Hook dùng `validate-commit-msg.sh` để kiểm tra Conventional Commit trước khi tạo commit. CI kiểm tra lại subject của toàn bộ commit trong PR, nên hook không phải cơ chế bảo vệ duy nhất.

Không ghi phiên bản hoặc lệnh cài `pre-commit` trong repository vì chúng cần được xác minh ở môi trường thực tế trước khi chốt.

## GitHub automation

`github/create-labels-and-milestones.sh` chỉ in kế hoạch mặc định. Nó chỉ gọi GitHub API khi truyền `--apply`; không chạy script này trước khi nhóm duyệt rõ các thao tác remote.
