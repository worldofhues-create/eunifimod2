#!/bin/sh
# Isolated fixtures initialise separate databases and auth settings at import time.
set -eu
cd "$(dirname "$0")"
export PYTHONPATH=.
python -m pytest -q tests/test_finance.py
python -m pytest -q tests/test_operations.py
python -m pytest -q tests/test_controls.py
python -m pytest -q tests/test_adjustments.py
python -m pytest -q tests/test_migration.py
node --check live.js

python -m pytest -q tests/test_workforce.py
node --check static/workforce.js
