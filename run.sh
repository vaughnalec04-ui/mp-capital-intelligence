#!/usr/bin/env bash
set -euo pipefail

MP_APP_ROOT="$(CDPATH= cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
cd "$MP_APP_ROOT"

MP_PYTHON_BIN="${MP_PYTHON:-python3}"
if ! command -v "$MP_PYTHON_BIN" >/dev/null 2>&1; then
  printf 'Python 3.10 or newer is required. Install Python, or set MP_PYTHON to its executable.\n' >&2
  exit 1
fi

"$MP_PYTHON_BIN" - <<'PY'
import sys
if sys.version_info < (3, 10):
    raise SystemExit("Python 3.10 or newer is required. Set MP_PYTHON to a compatible interpreter.")
PY

if [ ! -x .venv/bin/python ]; then
  printf 'Creating the local Python environment…\n'
  "$MP_PYTHON_BIN" -m venv .venv
fi

MP_VENV_PYTHON="$MP_APP_ROOT/.venv/bin/python"
"$MP_VENV_PYTHON" - <<'PY'
import sqlite3
import sys
if sys.version_info < (3, 10):
    raise SystemExit("The existing .venv uses an older Python. Rename it, then run this launcher with Python 3.10 or newer.")
with sqlite3.connect(":memory:") as connection:
    try:
        connection.execute("CREATE VIRTUAL TABLE probe USING fts5(text)")
    except sqlite3.OperationalError as exc:
        raise SystemExit("This Python installation needs SQLite FTS5 support for evidence search.") from exc
PY

MP_REQUIREMENTS_HASH="$("$MP_VENV_PYTHON" - <<'PY'
import hashlib
import sys
from pathlib import Path
version = f"{sys.version_info.major}.{sys.version_info.minor}".encode()
print(hashlib.sha256(Path("requirements.txt").read_bytes() + version).hexdigest())
PY
)"
MP_INSTALLED_HASH=""
if [ -f .venv/.requirements.sha256 ]; then
  MP_INSTALLED_HASH="$(cat .venv/.requirements.sha256)"
fi
if [ "$MP_REQUIREMENTS_HASH" != "$MP_INSTALLED_HASH" ]; then
  printf 'Installing the application dependencies…\n'
  "$MP_VENV_PYTHON" -m pip install --disable-pip-version-check -r requirements.txt
  printf '%s\n' "$MP_REQUIREMENTS_HASH" > .venv/.requirements.sha256
fi

MP_APP_PORT="${MP_PORT:-8000}"
"$MP_VENV_PYTHON" - "$MP_APP_PORT" <<'PY'
import sys
try:
    port = int(sys.argv[1])
except ValueError:
    raise SystemExit("MP_PORT must be a number between 1 and 65535.")
if not 1 <= port <= 65535:
    raise SystemExit("MP_PORT must be between 1 and 65535.")
PY

printf '\nMP Capital Intelligence is starting at http://127.0.0.1:%s\n' "$MP_APP_PORT"
printf 'Press Ctrl+C to stop.\n\n'
exec "$MP_VENV_PYTHON" -m uvicorn app.main:app --host 127.0.0.1 --port "$MP_APP_PORT"
