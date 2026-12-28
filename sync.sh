#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
command -v python3 >/dev/null || { echo "Se requiere Python 3.11+" >&2; exit 1; }
exec python3 -B "$root/ai/scripts/manage.py" "$@"
