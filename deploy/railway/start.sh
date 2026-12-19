#!/usr/bin/env bash
# One container, two processes (Railway runs one container per service). The API never holds LLM, Google or MCP
# credentials: they are removed from ITS environment only (the app asserts this at startup); the worker keeps them.
set -euo pipefail
cd /app/backend

alembic upgrade head
python -m app.scripts.seed_sources || echo "seed_sources failed (non-fatal): the Sources page fills as answers cite pages"

env -u GROQ_API_KEY -u GEMINI_API_KEY -u ANTHROPIC_API_KEY -u GOOGLE_CLIENT_SECRET -u GOOGLE_REFRESH_TOKEN \
    -u MCP_URL -u MCP_AUTH_TOKEN -u MCP_GDOCS_COMMAND -u MCP_GDOCS_ARGS -u MCP_GMAIL_COMMAND -u MCP_GMAIL_ARGS \
    uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --no-access-log --proxy-headers --forwarded-allow-ips='*' &
API=$!
python -m app.worker &
WORKER=$!

trap 'kill $API $WORKER 2>/dev/null || true' TERM INT
wait -n $API $WORKER   # if either dies, exit so Railway restarts the whole container
kill $API $WORKER 2>/dev/null || true
exit 1
