#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ "$(uname -s)" != "Darwin" ]]; then
    echo "此启动器只适用于 macOS。"
    exit 1
fi
if [[ ! -x .venv/bin/python ]]; then
    if ! command -v python3.12 >/dev/null 2>&1; then
        echo "请先安装 Python 3.12，再双击此文件。"
        echo "https://www.python.org/downloads/macos/"
        exit 1
    fi
    python3.12 -m venv .venv
fi
marker=.venv/.t40-mac-ready
if [[ ! -f "$marker" || host/requirements-mac.txt -nt "$marker" || host/requirements.txt -nt "$marker" ]]; then
    .venv/bin/python -m pip install -r host/requirements-mac.txt
    touch "$marker"
fi
exec .venv/bin/python host/mac_launcher.py "$@"
