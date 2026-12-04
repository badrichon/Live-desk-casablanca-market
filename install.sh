#!/bin/sh
# Installation de atlasdesk (version Bourse de Casablanca) pour macOS / Linux.
#   sh install.sh               coeur + Live Desk + TimesFM (PyTorch CPU)
#   sh install.sh --no-timesfm  sans TimesFM (volatilité EWMA)
#   sh install.sh --prices      + Playwright (mise à jour automatique des cours, usage personnel)
set -e
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
TIMESFM=1; PRICES=0
for a in "$@"; do
  case "$a" in --no-timesfm) TIMESFM=0 ;; --prices) PRICES=1 ;; esac
done
"$PY" -c "import sys; assert (3,11) <= sys.version_info[:2] < (3,14), 'Python 3.11-3.13 requis'"
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e ".[live]"
if [ "$TIMESFM" = 1 ]; then
  .venv/bin/python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
  .venv/bin/python -m pip install -e ".[timesfm]"
fi
if [ "$PRICES" = 1 ]; then
  .venv/bin/python -m pip install -e ".[prices]"
  .venv/bin/python -m playwright install chromium
fi
[ -f .env ] || { cp .env.example .env; echo ".env créé : mettez votre GEMINI_API_KEY dedans"; }
echo "Terminé. Live Desk : .venv/bin/python live_server.py puis http://localhost:8600"
