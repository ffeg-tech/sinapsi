#!/bin/sh
# Doppio clic per aprire Sinapsi su Mac (su Linux: ./avvia.sh)
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then
  exec python3 sinapsi.py "$@"
fi
echo "Python 3 non è installato. Scaricalo da https://www.python.org/downloads/ e riapri questo file."
read -r _
