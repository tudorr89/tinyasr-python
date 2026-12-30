#!/usr/bin/env bash
# Build libtinyasr (the C API shared library) and download the Romanian + English models.
# Safe to re-run: each step is skipped when its output is already there.
#
#   ./setup.sh
#
# Needs: git, cargo (rustc >= 1.85, for edition 2024: https://rustup.rs), curl, gzip, python3 >= 3.10.
set -euo pipefail
cd "$(dirname "$0")"

# The commit pins the library source and the model files downloaded from it; bump to upgrade.
TINYASR_COMMIT=c2e03f26442ab2e4b9e14c3919a85eede2f86d84
RAW="https://raw.githubusercontent.com/dkaraush/tinyasr/$TINYASR_COMMIT/models"

need() { command -v "$1" >/dev/null || { echo "missing $1 — $2" >&2; exit 1; }; }
need git "install git"
need curl "install curl"
need cargo "install Rust: https://rustup.rs  (rustc must be >= 1.85)"
need python3 "install Python 3.10+"

mkdir -p lib models

# 1. The library: a sparse, blobless checkout of the sources (the repo carries 40 models in git).
if ls lib/libtinyasr.* >/dev/null 2>&1; then
  echo "lib/: already built ($(ls lib/libtinyasr.*))"
else
  echo "building libtinyasr (Rust, ~15 s)…"
  rm -rf .build && mkdir -p .build/src && cd .build/src
  git init -q
  git remote add origin https://github.com/dkaraush/tinyasr
  git sparse-checkout init --cone
  git sparse-checkout set src include
  git fetch -q --depth 1 --filter=blob:none origin "$TINYASR_COMMIT"
  git checkout -q FETCH_HEAD
  cargo rustc --quiet --lib --release --features c-api --crate-type cdylib
  cp target/release/libtinyasr.* ../../lib/
  cd ../.. && rm -rf .build
  echo "lib/: $(ls lib/libtinyasr.*)"
fi

# 2. Models: ro-sq (Romanian + Albanian) and en-ru-uk (English + Russian + Ukrainian) + VAD + paragraphs.
for f in ro-sq.tzf en-ru-uk.tzf silero_vad.onnx tinypar.tpar; do
  if [ -s "models/$f" ]; then
    echo "models/$f: already there"
  else
    echo "models/$f: downloading…"
    curl -fsSL --max-time 300 "$RAW/$f.gz" | gzip -d > "models/$f"
  fi
done

# 3. Python packages: numpy + soundfile (soundfile is optional; ffmpeg is used when it is absent).
if [ ! -x .venv/bin/python ]; then
  echo "creating .venv…"
  python3 -m venv .venv
fi
.venv/bin/python -m pip install -q --upgrade pip
.venv/bin/python -m pip install -q numpy soundfile
.venv/bin/python -c "import numpy, soundfile; print('numpy', numpy.__version__, '+ soundfile', soundfile.__version__)"

echo
echo "ready. Try:"
echo "  .venv/bin/python transcribe.py samples/ro_01.wav --lang ro"
echo "  .venv/bin/python transcribe.py samples/en_01.wav --lang en"
