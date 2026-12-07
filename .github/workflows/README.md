# CI

Workflow `ci.yml` chạy khi push lên `dev`/`main`, khi có pull request và khi được gọi thủ công:

- Backend: cài dependency, chạy Ruff, khởi động MinIO cho test S3 và chạy unittest.
- Frontend: cài theo lockfile, lint, kiểm tra Prettier và client OpenAPI, typecheck, unit test,
  tải Potree, build và chạy Playwright.
- Docker: build backend và frontend image từ `compose.yaml`.

`repository-policy.yml` tiếp tục kiểm tra cấu trúc repo và commit message; không lặp lại các
kiểm tra này trong `ci.yml`. `project-board.yml` cập nhật project board sau khi PR được merge.
