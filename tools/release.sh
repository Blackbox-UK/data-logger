#!/usr/bin/env bash
# Usage: tools/release.sh <version>   - bump VERSION, check ordering, regenerate the build guide.
set -euo pipefail
cd "$(dirname "$0")/.."
V="${1:?version required, e.g. 0.2.0}"
grep -q "^## \[$V\]" CHANGELOG.md || { echo "CHANGELOG.md has no '## [$V]' entry - write it first"; exit 1; }
grep -q "^## \[Unreleased\]" CHANGELOG.md || echo "warning: no [Unreleased] heading"
echo "$V" > VERSION
python3 -m py_compile envlogger/*.py envlogger/sensors/*.py envlogger/web/*.py tools/*.py
bash -n scripts/install.sh scripts/verify.sh
python3 tools/gen_build_guide.py
# front-panel firmware: the simulator tests must pass; the ARM build runs when a toolchain is present
if command -v gcc >/dev/null; then (cd tft43-firmware && make -s sim >/dev/null && echo "tft43 simulator tests: OK"); fi
if command -v arm-none-eabi-gcc >/dev/null; then (cd tft43-firmware && make -s >/dev/null && ls tft43-firmware/build/*.bin 2>/dev/null || ls build/*.bin); fi
echo "Release $V ready: commit VERSION, CHANGELOG.md and docs/*.md together."
