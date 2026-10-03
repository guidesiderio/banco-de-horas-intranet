@echo off
cd /d "%~dp0"
if not exist .venv (
  echo Primeira execucao: preparando o ambiente...
  python -m venv .venv || goto :erro
  .venv\Scripts\python -m pip install -q -r requirements-worker.txt || goto :erro
  .venv\Scripts\python -m playwright install chromium || goto :erro
)
if not exist .env (
  copy .env.example .env >nul
  echo Arquivo .env criado. Preencha INTRANET_LOGIN_URL e INTRANET_FREQUENCIA_URL e rode de novo.
  notepad .env
  goto :fim
)
.venv\Scripts\python -m banco %*
goto :fim
:erro
echo Falha ao preparar o ambiente. Verifique se o Python 3.10+ esta instalado.
:fim
pause
