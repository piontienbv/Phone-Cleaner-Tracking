#!/usr/bin/env bash
# ==============================================================================
# Phone Cleaner — Tracking QA Workbench (Ver 1.0.4)
# Script tự động cập nhật mã nguồn mới nhất từ Git rồi khởi chạy giao diện Web QA
# ==============================================================================

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

DO_UPDATE=1
CHECK_ONLY=0
OPEN_BROWSER=1
PORT="${PORT:-8765}"
HOST="${HOST:-127.0.0.1}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --no-update)
      DO_UPDATE=0
      shift
      ;;
    --check|--self-test)
      CHECK_ONLY=1
      OPEN_BROWSER=0
      shift
      ;;
    --no-browser)
      OPEN_BROWSER=0
      shift
      ;;
    --port)
      PORT="${2:-8765}"
      shift 2
      ;;
    --host)
      HOST="${2:-127.0.0.1}"
      shift 2
      ;;
    *)
      echo "[WARN] Bỏ qua tham số không xác định: $1"
      shift
      ;;
  esac
done

run_with_timeout() {
  local secs="$1"
  shift
  if command -v timeout >/dev/null 2>&1; then
    timeout "$secs" "$@"
  else
    "$@"
  fi
}

auto_update_repo() {
  if [[ "$DO_UPDATE" -ne 1 ]]; then
    echo "[INFO] Đã bật --no-update: bỏ qua bước cập nhật Git."
    return 0
  fi

  if ! command -v git >/dev/null 2>&1 || [[ ! -d ".git" ]]; then
    echo "[INFO] Thư mục hiện tại không phải Git repo (hoặc máy chưa cài git) — chạy bản hiện có."
    return 0
  fi

  local remote_name=""
  if git remote | grep -qx "origin"; then
    remote_name="origin"
  else
    remote_name="$(git remote | head -n 1)"
  fi

  if [[ -z "$remote_name" ]]; then
    echo "[INFO] Chưa cấu hình Git remote — bỏ qua bước git pull."
    return 0
  fi

  local branch_name=""
  branch_name="$(git symbolic-ref --quiet --short HEAD 2>/dev/null || true)"
  if [[ -z "$branch_name" ]]; then
    echo "[WARN] Đang ở trạng thái detached HEAD — bỏ qua git pull tự động."
    return 0
  fi

  echo "[UPDATE] Đang kiểm tra bản cập nhật mới nhất từ '$remote_name/$branch_name'..."
  if ! git diff --quiet || ! git diff --cached --quiet; then
    echo "[WARN] Phát hiện thay đổi cục bộ chưa commit — giữ nguyên tệp cục bộ, không ghi đè."
    return 0
  fi

  if GIT_TERMINAL_PROMPT=0 run_with_timeout 12 git pull --ff-only "$remote_name" "$branch_name"; then
    echo "[OK] Mã nguồn Tool QA đã ở phiên bản mới nhất."
  else
    echo "[WARN] Không thể tự động git pull (offline hoặc nhánh khác remote) — tiếp tục chạy bản hiện có."
  fi
}

find_python() {
  local candidate
  for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
      if "$candidate" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >/dev/null 2>&1; then
        echo "$candidate"
        return 0
      fi
    fi
  done
  return 1
}

auto_update_repo

if command -v git >/dev/null 2>&1 && [[ -d ".git" ]]; then
  CURRENT_VER="$(git log -1 --format='%h - %s (%ci)' 2>/dev/null || echo 'local')"
  echo "[VERSION] $CURRENT_VER"
fi

PYTHON_BIN="$(find_python || true)"
if [[ -z "$PYTHON_BIN" ]]; then
  echo "[ERROR] Không tìm thấy Python 3.9+ trên máy. Vui lòng cài đặt Python 3 rồi chạy lại ./run.sh" >&2
  exit 1
fi

export PYTHONPATH="$SCRIPT_DIR${PYTHONPATH:+:$PYTHONPATH}"

if [[ "$CHECK_ONLY" -eq 1 ]]; then
  "$PYTHON_BIN" -c "import qa_tool.server, qa_tool.validator, qa_tool.spec_v104; print('[CHECK_OK] Môi trường Python & đặc tả Ver 1.0.4 hợp lệ.')"
  exit $?
fi

SERVER_ARGS=(--host "$HOST" --port "$PORT")
if [[ "$OPEN_BROWSER" -eq 1 ]]; then
  SERVER_ARGS+=(--open-browser)
fi

exec "$PYTHON_BIN" -m qa_tool.server "${SERVER_ARGS[@]}"
