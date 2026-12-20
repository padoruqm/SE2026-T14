# Phát triển

Cách làm việc trên Point Cloud Explorer: cấu trúc repository, cài đặt local, test, quy ước và phát hành. Thiết kế xem ở [ARCHITECTURE.md](ARCHITECTURE.md); chạy máy chủ xem ở [OPERATIONS.md](OPERATIONS.md).

## Cấu trúc repository

```
backend/            ứng dụng FastAPI (Python 3.12)
  app/api/          route, mỗi khu vực một module
  app/services/     logic nghiệp vụ (projects, tiles, sites, exports, annotations, auth, ...)
  app/jobs/         job store trong bộ nhớ và các runner (build site, export, chuyển đổi)
  app/processing/   adapter PDAL và PotreeConverter
  app/storage/      lưu trữ cục bộ, object store S3, HTTP response, lệnh migrate
  app/db/           kết nối SQLite và migration (0001-...sql, chạy theo thứ tự)
  tests/            bộ test unittest và fixture
frontend/           Vue 3 + TypeScript + Vite
  src/app/          router, khung App, theme
  src/features/     mỗi tính năng một thư mục (home, map, editor, editor-tools, viewer, ...)
  src/shared/       component và helper dùng chung
  src/api/generated client sinh từ hợp đồng OpenAPI (không sửa tay)
  e2e/              test Playwright với API giả (fakeBackend.ts, fixtures/)
  bench/            benchmark Playwright trên stack thật (tải, rò bộ nhớ)
openapi/openapi.yaml  hợp đồng API
scripts/            sao lưu, khôi phục, smoke test, tải Potree, fixture, kiểm tra commit message
docs/               tài liệu này
```

## Cài đặt local

Yêu cầu: Docker có Compose, Python 3.11+, Node `^22.18.0` hoặc `>=24.12.0`.

```bash
./scripts/fetch-potree.sh                     # Potree 1.8.2 vào frontend/public/potree (kiểm checksum, git-ignore)
python3 -m venv .venv && . .venv/bin/activate
pip install -e './backend[dev]'               # FastAPI, boto3, ruff, thư viện test
(cd frontend && npm ci && npx playwright install chromium)
```

Chạy cả stack trong container (gần với môi trường thật nhất):

```bash
docker compose up --build -d                  # UI http://localhost:5173, admin / admin
```

Hoặc chạy backend và Vite dev server trên máy, lưu file trên đĩa thay vì MinIO:

```bash
make dev                                      # API trên 127.0.0.1:8000, APP_STORAGE=local, ./data/runtime
(cd frontend && npm run dev)                  # http://localhost:5173, /api chuyển tiếp tới :8000
```

PDAL và PotreeConverter chỉ có trong image backend. Chạy trên máy, build site sẽ lỗi nếu chưa cài cả hai (`APP_PDAL_PATH`, `APP_POTREE_CONVERTER_PATH`); mọi phần khác vẫn chạy.

Muốn thử thay đổi mà không đụng vào stack đang chạy, khởi động stack thứ hai với tên project và cổng khác, rồi xoá đi khi xong:

```bash
FRONTEND_PORT=127.0.0.1:15173 BACKEND_PORT=18000 MINIO_CONSOLE_PORT=19101 docker compose -p pcetest up --build -d
docker compose -p pcetest down -v
```

## Test và kiểm tra

| Việc | Lệnh (chạy từ) | Ghi chú |
|---|---|---|
| Test backend | `make test` (gốc repo) | `unittest`, khoảng 620 test. Test PDAL bỏ qua khi không có `pdal`; test S3 client cần `APP_TEST_S3_ENDPOINT` (và `APP_TEST_S3_ACCESS_KEY`, `APP_TEST_S3_SECRET_KEY`) trỏ tới một MinIO |
| Backend với PDAL thật | `docker run --rm -v "$PWD:/repo:ro" -w /repo/backend se2026-t14-backend sh -c "pip install --user -q httpx pyyaml && PYTHONPATH=/repo/backend python -m unittest discover -s tests"` | Dùng image đã build (tên image theo tên project compose) |
| Lint và format backend | `make lint` | ruff (`backend/pyproject.toml`), `git diff --check` |
| Unit test frontend | `npm test` (frontend) | Vitest + Vue Test Utils, jsdom |
| Type check | `npm run typecheck` | `vue-tsc --build`, gồm cả test, e2e và bench |
| Lint | `npm run lint` | oxlint, ESLint, Redocly lint cho file OpenAPI |
| Format | `npm run format`, `npx prettier --check src e2e/*.ts bench` | Prettier |
| Test trình duyệt | `npm run test:e2e` | Playwright trên Vite dev server; API được giả trong trình duyệt (`e2e/fakeBackend.ts`, response ghi từ server thật), không cần backend |
| Build | `npm run build` | type check và Vite build |

`E2E_PORT=5175 npm run test:e2e` chạy dev server ở cổng khác khi 5173 đang bận.

### Benchmark

`npm run bench -- load` và `npm run bench -- leaks` chạy trên stack thật với dữ liệu thật. Xem [benchmarks.md](benchmarks.md) cho dữ liệu, biến môi trường và kết quả, và [performance.md](performance.md) cho mục tiêu.

## Hợp đồng API

`openapi/openapi.yaml` là hợp đồng. Sau khi đổi route hoặc response model:

1. Cập nhật `openapi/openapi.yaml` (test backend so sánh file với schema FastAPI cho các route và field đã mô tả).
2. `npm run api:generate` (frontend) và commit `src/api/generated/`; CI báo lỗi khi client lệch.
3. `npm run lint` kiểm tra tính hợp lệ của file.

Mọi lỗi dùng một envelope, `{"error": {"code", "message", "requestId", "details"}}`, với các mã liệt kê trong hợp đồng; frontend ánh xạ mỗi mã sang một thông báo trong `src/api/errorMapper.ts`.

## Migration cơ sở dữ liệu

Thêm `backend/app/db/migrations/NNNN_name.sql` với số tiếp theo. Migration chạy theo thứ tự khi khởi động, mỗi file trong một transaction, và được ghi lại; không bao giờ sửa file đã phát hành hoặc đã merge. Cập nhật `backend/tests/test_migrations.py` khi bảng thay đổi.

## Quy ước

- **Commit:** `type(scope): subject` (tối đa 72 ký tự, không có dấu chấm cuối), kiểm tra bằng `scripts/validate-commit-msg.sh` ở máy (`pre-commit install --hook-type commit-msg`) và trong CI. Type: feat, fix, docs, refactor, test, chore, build, ci, perf. Scope: upload, viewer, measure, crop, filter, export, api, jobs, processing, storage, infra, docs, deps. Xem `.gitmessage`.
- **Nhánh và PR:** nhánh `feat/<số issue>-<mô tả ngắn>` tạo từ `dev`, PR vào `dev` có `Closes #<số issue>`, chờ CI xanh và một approval.
- **Code:** theo phong cách xung quanh; chỉ comment khi code không tự nói được. Backend: có kiểu, sạch ruff, service giữ logic, route mỏng. Frontend: Composition API với `<script setup lang="ts">`, mỗi tính năng một thư mục, phần dùng chung ở `src/shared`.
- **Quy tắc UI:** viewer không bao giờ thấy công cụ chỉnh sửa; editor thấy chúng ở trạng thái tắt kèm lý do cho tới khi bấm Edit (lấy khoá project); phím tắt khai báo một lần trong `src/features/editor/hotkeys.ts`, file này cũng cấp dữ liệu cho bảng phím tắt.
- **Dữ liệu:** không commit `.env`, point cloud (`*.las`, `*.laz`) hay output build. Fixture tổng hợp nhỏ được sinh bằng script (`scripts/generate-*.py`).

## Tích hợp liên tục

`.github/workflows/ci.yml` chạy với mỗi lần push lên `dev` và `main` và với pull request vào hai nhánh này:

| Job | Các bước |
|---|---|
| Backend | ruff, rồi bộ test với container MinIO cho test S3 client |
| Frontend | lint, Prettier, kiểm tra client sinh từ OpenAPI, type check, unit test, tải Potree, build, Playwright |
| Docker images | Build cả hai image (build backend chạy test PDAL với binary thật) |

`.github/workflows/repository-policy.yml` kiểm tra subject của mọi commit mới bằng `validate-commit-msg.sh` (kể cả merge commit) và cấu trúc thư mục bằng `validate-repository-layout.sh`.

## Phát hành

1. Cập nhật `CHANGELOG.md` (mục mới, migration đã thêm, ghi chú cho người vận hành) và phiên bản trong `backend/pyproject.toml`, `frontend/package.json` (cùng `package-lock.json`), `backend/app/main.py` và `openapi/openapi.yaml` (rồi `npm run api:generate`).
2. Mở PR `dev` → `main` và chờ CI xanh trên `main`.
3. Trên một bản clone sạch: `docker compose up --build -d`, rồi `./scripts/smoke-test.sh`, và một lần sao lưu, khôi phục với `scripts/backup.sh` / `scripts/restore.sh`.
4. Gắn tag `vX.Y.Z` trên `main`, push tag và phát hành GitHub release với nội dung mục changelog tương ứng.
