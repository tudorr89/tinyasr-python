#!/usr/bin/env python3
"""Cross-platform setup for tinyasr-python (Windows, macOS, Linux).

    python setup.py        (or: setup.bat / setup.ps1 on Windows, ./setup.sh on macOS/Linux)

Builds libtinyasr (the C API shared library), downloads the Romanian + English models and
creates .venv with numpy + soundfile. Safe to re-run: each step is skipped when its output
is already there.

Needs: git, cargo (rustc >= 1.85, for edition 2024: https://rustup.rs), Python >= 3.10.
On Windows, Rust's default MSVC toolchain also needs the Visual Studio Build Tools
("Desktop development with C++", or install rustup, which offers to get them).
"""

from __future__ import annotations

import gzip
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
IS_WINDOWS = sys.platform == "win32"

# The commit pins the library source and the model files downloaded from it; bump to upgrade.
TINYASR_COMMIT = "c2e03f26442ab2e4b9e14c3919a85eede2f86d84"
TINYASR_REPO = "https://github.com/dkaraush/tinyasr"
RAW_URL = f"https://raw.githubusercontent.com/dkaraush/tinyasr/{TINYASR_COMMIT}/models"
MODELS = ("ro-sq.tzf", "en-ru-uk.tzf", "silero_vad.onnx", "tinypar.tpar")

# Rust builds a cdylib as `tinyasr.dll` on Windows (no `lib` prefix) and `libtinyasr.<ext>` elsewhere.
LIB_NAME = "tinyasr.dll" if IS_WINDOWS else ("libtinyasr.dylib" if sys.platform == "darwin" else "libtinyasr.so")
LIB_DIR = HERE / "lib"
VENV_DIR = HERE / ".venv"
VENV_PY = VENV_DIR / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")


def need(tool: str, hint: str) -> None:
    if shutil.which(tool) is None:
        raise SystemExit(f"missing {tool} — {hint}")


def run(cmd: list[str], cwd: Path | None = None) -> None:
    rc = subprocess.run(cmd, cwd=cwd).returncode
    if rc != 0:
        raise SystemExit(f"command failed (exit {rc}): {' '.join(cmd)}")


def existing_lib() -> Path | None:
    names = (LIB_NAME, "libtinyasr.dll") if IS_WINDOWS else (LIB_NAME,)
    for name in names:
        path = LIB_DIR / name
        if path.is_file():
            return path
    return None


def build_lib() -> None:
    if (found := existing_lib()) is not None:
        print(f"lib/: already built ({found.name})")
        return
    need("git", "install git")
    need("cargo", "install Rust: https://rustup.rs  (rustc must be >= 1.85; on Windows the MSVC build tools are needed)")
    print("building libtinyasr (Rust, ~15 s)…")
    src = HERE / ".build" / "src"
    if (HERE / ".build").exists():
        shutil.rmtree(HERE / ".build")
    src.mkdir(parents=True)
    try:
        run(["git", "init", "-q"], cwd=src)
        run(["git", "remote", "add", "origin", TINYASR_REPO], cwd=src)
        run(["git", "sparse-checkout", "init", "--cone"], cwd=src)
        run(["git", "sparse-checkout", "set", "src", "include"], cwd=src)
        run(["git", "fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", TINYASR_COMMIT], cwd=src)
        run(["git", "checkout", "-q", "FETCH_HEAD"], cwd=src)
        run(["cargo", "rustc", "--quiet", "--lib", "--release", "--features", "c-api", "--crate-type", "cdylib"], cwd=src)
        release = src / "target" / "release"
        if IS_WINDOWS:
            candidates = [release / "tinyasr.dll", release / "libtinyasr.dll", *sorted(release.glob("*.dll"))]
        else:
            candidates = [release / LIB_NAME]
        built = next((p for p in candidates if p.is_file()), None)
        if built is None:
            raise SystemExit(f"cargo finished but no shared library was found in {release}")
        LIB_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(built, LIB_DIR / LIB_NAME)
    finally:
        shutil.rmtree(HERE / ".build", ignore_errors=True)
    print(f"lib/: {LIB_NAME}")


def download_gz(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "tinyasr-setup"})
        with urllib.request.urlopen(req, timeout=300) as resp, tmp.open("wb") as raw:
            with gzip.GzipFile(fileobj=resp) as gz:
                shutil.copyfileobj(gz, raw, length=1 << 20)
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def download_models() -> None:
    for name in MODELS:
        dest = HERE / "models" / name
        if dest.is_file() and dest.stat().st_size > 0:
            print(f"models/{name}: already there")
            continue
        print(f"models/{name}: downloading…")
        try:
            download_gz(f"{RAW_URL}/{name}.gz", dest)
        except Exception as e:  # noqa: BLE001 - report the file that failed
            raise SystemExit(f"models/{name}: download failed ({e}); check your connection and re-run") from e


def install_python() -> None:
    if not VENV_PY.is_file():
        print("creating .venv…")
        run([sys.executable, "-m", "venv", str(VENV_DIR)])
    run([str(VENV_PY), "-m", "pip", "install", "-q", "--upgrade", "pip"])
    run([str(VENV_PY), "-m", "pip", "install", "-q", "numpy", "soundfile"])
    run([str(VENV_PY), "-c",
         "import numpy, soundfile; print('numpy', numpy.__version__, '+ soundfile', soundfile.__version__)"])


def main() -> int:
    os.chdir(HERE)
    build_lib()
    download_models()
    install_python()

    py = r".venv\Scripts\python.exe" if IS_WINDOWS else ".venv/bin/python"
    sep = "\\" if IS_WINDOWS else "/"
    print()
    print("ready. Try:")
    print(f"  {py} transcribe.py samples{sep}ro_01.wav --lang ro")
    print(f"  {py} transcribe.py samples{sep}en_01.wav --lang en")
    return 0


if __name__ == "__main__":
    sys.exit(main())
