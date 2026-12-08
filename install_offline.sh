#!/usr/bin/env bash
# Install the tool WITHOUT network access, from the wheels/ folder only.
set -euo pipefail
cd "$(dirname "$0")"
[ -d wheels ] || { echo "wheels/ folder missing: run scripts/build_wheels.sh on an internet machine first"; exit 1; }
python3 -m venv .venv
. .venv/bin/activate
pip install --no-index --find-links wheels/ -r requirements.txt --quiet
python -c "import spacy; spacy.load('en_core_web_sm'); print('spaCy model OK')"
python manage.py test
echo "Installed. Activate with: . .venv/bin/activate"
