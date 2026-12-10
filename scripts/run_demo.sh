#!/usr/bin/env bash
# Starts the demo on a clean machine. Shop data comes from the Google Sheet through the Sheets MCP server
# when the key file exists; otherwise from local files. The key lives OUTSIDE the repo.
cd "$(dirname "$0")/.."
KEY="${SERVICE_ACCOUNT_PATH:-$HOME/keys/lakshmi-sheets-reader.json}"
if [ -f "$KEY" ] && [ -n "${KIRANA_SHEET_ID:-}" ]; then   # your own sheet; otherwise seeds from data/
  export SERVICE_ACCOUNT_PATH="$KEY" KIRANA_SHEETS_MCP=1 KIRANA_SHEET_ID
fi
OLLAMA="${LOCALAPPDATA:-}/Programs/Ollama/ollama.exe"; [ -x "$OLLAMA" ] || OLLAMA=ollama
for m in $("$OLLAMA" ps | tail -n +2 | awk '{print $1}'); do [ "$m" = "${LLM_MODEL:-qwen3:1.7b}" ] || "$OLLAMA" stop "$m"; done   # only the demo model in RAM
PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8 exec uv run python -X utf8 -m kirana.app
