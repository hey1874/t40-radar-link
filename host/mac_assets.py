"""Pin the external AR6004 modules & firmware without shipping vendor code."""
import hashlib
import importlib
import io
import os
from pathlib import Path
import ssl
import sys
import tempfile
import urllib.request
import zipfile

REV = "4b8ba269a904e49de473fc11b036d3e2d37a7719"
URL = "https://codeload.github.com/6liunian/t40-radar-windows/zip/" + REV
HASHES = {
    "ath6kl_win/__init__.py": "f8b2528df3cd0927c6e423d2feaa8eb3ec2f0aa0f67b9ad85b2752eed32ef6ef",
    "ath6kl_win/protocol.py": "b797b7ae92fe1e224aca36d5510b843c57b0d56ff0240f303513ab21d0eba48a",
    "ath6kl_win/usb_bulk.py": "94ee0d7e67678837812d2965e78228d9fc9de4798fc6ed82ee81288a745b28c8",
    "ath6kl_win/firmware.py": "e6a47f79bc3064a391ff6e36f0ef94e2efa79f764f3651ba3101923f1ecb1ea1",
    "ath6kl_win/boot.py": "80712cd4e0c789c9c5e74f94606f8dc77ea598431c2fa547da37160d3ba1cf10",
    "ath6kl_win/ap.py": "64ec31aaba8c117b0e44ab06e0b102aed954a60d166c8f441ba359e38f38bb4b",
    "ath6kl_win/htc.py": "18fd42c2be9cdfd91f57169ca4dc8b79e46fb9ac4ba5a04c504d85a03980f295",
    "ath6kl_win/network.py": "b68a9b775e1c1b3b928000196a840eda7e269bfb2cd9c96b87c22574339363b1",
    "ath6kl_win/udp_bridge.py": "d93b005e0ac04a7817ad4b6d375566c4859fe52d338e6c23581bd47e69fdf412",
    "firmware/fw.ram.bin": "c2ea9b6fcadccd268fd8838f68a9cff80a6020f1dd60095a3a59bd8f437445f1",
    "firmware/bdata.bin": "590b23c1a477cc7b4ab8b3f5f4fec26820fe80ef6a283aa3a3e553b13523c73d"
}


def directory():
    return Path(os.environ.get("T40_NATIVE", Path.home() / "Library" /
                "Application Support" / "T40Cloud" / REV)).expanduser().resolve()


def verify(root):
    for name, digest in HASHES.items():
        path = root / name
        if not path.is_file():
            raise FileNotFoundError(f"缺少 {name}，请先准备无线组件")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"无线组件校验未通过 {name}")


def install(archive=None):
    dest = directory()
    if dest.exists():
        verify(dest)
        return dest
    if archive is None:
        import certifi
        tls = ssl.create_default_context(cafile=certifi.where())
        with urllib.request.urlopen(URL, context=tls, timeout=45) as r:
            data = r.read(16 * 1024 * 1024 + 1)
        if len(data) > 16 * 1024 * 1024:
            raise ValueError("无线组件压缩包大小异常")
        archive = io.BytesIO(data)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp, zipfile.ZipFile(archive) as z:
        root = Path(tmp) / "native_windows"
        prefix = z.namelist()[0].split("/")[0] + "/native_windows/"
        for name in HASHES:
            info = z.getinfo(prefix + name)
            if info.file_size > 4 * 1024 * 1024:
                raise ValueError(name)
            path = root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(z.read(info))
        verify(root)
        root.rename(dest)
    return dest


def modules():
    root = directory()
    verify(root)
    # Import only from this pinned tree, never from the current working directory.
    sys.path.insert(0, str(root))
    try:
        package = importlib.import_module("ath6kl_win")
        if Path(package.__file__).resolve() != root / "ath6kl_win/__init__.py":
            raise ImportError("已加载的无线库与固定版本冲突")
        for name in ("protocol", "usb_bulk", "firmware", "boot", "ap", "htc", "network", "udp_bridge"):
            importlib.import_module("ath6kl_win." + name)
    finally:
        sys.path.pop(0)
    package.firmware.load_verified(root / "firmware")
    return package
