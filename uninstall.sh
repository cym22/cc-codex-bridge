#!/bin/sh
set -eu
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
exec python3 -B "$(dirname "$0")/scripts/manage_install.py" uninstall
