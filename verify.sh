#!/bin/sh
# Preserve the familiar entry point. Each synthetic fixture runs in a clean process.
set -eu
cd "$(dirname "$0")"
exec python verify.py "$@"
