#!/bin/sh
set -eu
uvicorn main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips=127.0.0.1 &
python mcp_server.py &
nginx -g 'daemon off;'
