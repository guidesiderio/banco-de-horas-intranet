#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  echo "Primeira execução: preparando o ambiente..."
  python3 -m venv .venv
  .venv/bin/python -m pip install -q -r requirements-worker.txt
  .venv/bin/python -m playwright install chromium
fi
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Arquivo .env criado. Preencha INTRANET_LOGIN_URL e INTRANET_FREQUENCIA_URL e rode de novo."
  exit 0
fi
exec .venv/bin/python -m banco "$@"
