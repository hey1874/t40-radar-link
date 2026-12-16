#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
python -m PyInstaller --noconfirm --windowed --onedir --name T40Cloud \
    --osx-bundle-identifier com.hey1874.t40cloud \
    --hidden-import can.interfaces.pcan --collect-binaries libusb_package \
    --exclude-module PyQt5 --exclude-module PyQt6 --exclude-module PySide2 \
    --exclude-module matplotlib --exclude-module scipy --exclude-module OpenGL \
    --exclude-module tkinter --specpath tmp/mac-spec --workpath tmp/mac-build host/mac_launcher.py
ditto -c -k --keepParent dist/T40Cloud.app "dist/T40Cloud-$(uname -m).zip"
