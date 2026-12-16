#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
arch="$(uname -m)"
if [[ "$#" == 1 && "$1" == "--universal2" ]]; then
    arch=universal2
elif [[ "$#" != 0 ]]; then
    echo "Usage: bash macos/build.sh [--universal2]" >&2
    exit 2
fi
python -m PyInstaller --target-arch "$arch" --noconfirm --windowed --onedir --name T40Cloud \
    --osx-bundle-identifier com.hey1874.t40cloud \
    --hidden-import can.interfaces.pcan --collect-binaries libusb_package \
    --exclude-module PyQt5 --exclude-module PyQt6 --exclude-module PySide2 \
    --exclude-module matplotlib --exclude-module scipy --exclude-module OpenGL \
    --exclude-module tkinter --specpath tmp/mac-spec --workpath tmp/mac-build host/mac_launcher.py
if [[ "$arch" == universal2 ]]; then
    python macos/universal.py --verify dist/T40Cloud.app
fi
ditto -c -k --keepParent dist/T40Cloud.app "dist/T40Cloud-$arch.zip"
