#!/bin/sh
set -eu

# Seed the supplied restaurant/menu dataset and initialize application tables.
python import_data.py
python -c "from app.database import init_db, create_cart_table, create_order_tables, create_order_previews_table; init_db(); create_cart_table(); create_order_tables(); create_order_previews_table()"

# Run the authenticated Streamable HTTP MCP service alongside the public API.
python -m app.mcp.server &
MCP_PID=$!

shutdown() {
    kill "$MCP_PID" 2>/dev/null || true
}
trap shutdown EXIT INT TERM

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8001}"
