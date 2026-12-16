"""Build-time helpers for a disposable macOS venv. Never patch system Python."""
from importlib.metadata import version
from pathlib import Path
from subprocess import check_call
import platform
import sys
import sysconfig
import tempfile


def prepare():
    if sys.platform != "darwin" or sys.prefix == sys.base_prefix:
        raise SystemExit("Use a disposable venv with universal2 Python on macOS")
    site = Path(sysconfig.get_path("platlib")).resolve()
    if not site.is_relative_to(Path(sys.prefix).resolve()) or site.name != "site-packages":
        raise SystemExit("Expected a private site-packages directory")
    arch = {"x86_64": "arm64", "arm64": "x86_64"}[platform.machine()]
    with tempfile.TemporaryDirectory() as folder:
        packages = [f"{p}=={version(p)}" for p in ("numpy", "libusb-package", "wrapt")]
        check_call([sys.executable, "-m", "pip", "install", "--no-deps", "--only-binary=:all:",
                    "--platform", "macosx_15_0_" + arch, "--target", folder, *packages])
        for base in ("numpy", "libusb_package", "wrapt"):
            root = site / base
            for local in root.rglob("*"):
                if local.suffix not in (".so", ".dylib") or local.is_symlink():
                    continue
                foreign = Path(folder) / local.relative_to(site)
                if not foreign.is_file() or not local.resolve().is_relative_to(site):
                    raise RuntimeError(f"Missing matching binary for {local}")
                merged = local.with_suffix(".universal")
                check_call(["lipo", "-create", local, foreign, "-output", merged])
                check_call(["codesign", "--force", "--sign", "-", merged])
                merged.replace(local)


def verify(bundle):
    count = 0
    for path in bundle.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open("rb") as f:
            magic = f.read(4).hex()
        if magic in ("feedfacf", "cffaedfe", "cafebabe", "cafebabf", "bebafeca", "bfbafeca"):
            check_call(["lipo", path, "-verify_arch", "x86_64", "arm64"])
            count += 1
    if not count or not (bundle / "Contents/MacOS/T40Cloud").is_file():
        raise RuntimeError("Empty app bundle")
    check_call(["codesign", "--verify", "--deep", "--strict", bundle])
    print(f"Verified x86_64 + arm64 in {count} Mach-O files")


if __name__ == "__main__":
    if sys.argv[1:] == ["--prepare"]:
        prepare()
    elif len(sys.argv) == 3 and sys.argv[1] == "--verify":
        verify(Path(sys.argv[2]))
    else:
        raise SystemExit("Use --prepare or --verify T40Cloud.app")
