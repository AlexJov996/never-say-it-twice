#!/usr/bin/env bash
# Runs the plugin's unit tests. Use the Python you want to check against, e.g. PYTHON=/usr/bin/python3 for 3.9.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
cd "$here/.."
exec "${PYTHON:-python3}" -m unittest discover -s tests -t . -v "$@"
