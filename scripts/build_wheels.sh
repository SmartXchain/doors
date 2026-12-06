#!/usr/bin/env bash
# Run ONCE on a machine WITH internet access. Downloads every package the tool
# needs into wheels/, for Linux (incl. WSL) and Windows, Python 3.12.
# Then move the whole folder into the building per your site's transfer procedure.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p wheels
grep -v '^en_core_web_sm' requirements.txt > wheels/.pypi-requirements.txt
common=(-r wheels/.pypi-requirements.txt -d wheels/ --only-binary=:all: --python-version 3.12 --quiet)
# Linux / WSL: list both manylinux tags in one call so each package picks whichever it ships.
pip download "${common[@]}" --platform manylinux_2_28_x86_64 --platform manylinux2014_x86_64 \
  --platform manylinux_2_17_x86_64
# Windows
pip download "${common[@]}" --platform win_amd64
model_version=$(sed -n 's/^en_core_web_sm==//p' requirements.txt)
pip download --no-deps -d wheels/ --quiet \
  "https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-${model_version}/en_core_web_sm-${model_version}-py3-none-any.whl"
rm wheels/.pypi-requirements.txt
echo "wheels/ ready: $(ls wheels | wc -l) files"
