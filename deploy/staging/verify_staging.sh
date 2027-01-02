#!/bin/bash
# Verification script for the private staging container (run on mc-server).
set -uo pipefail

echo "== health =="
curl -s -m 5 http://127.0.0.1:8790/health; echo

echo "== mcp auth =="
code=$(curl -s -o /dev/null -w '%{http_code}' -m 5 -X POST http://127.0.0.1:8790/mcp \
  -H 'Content-Type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"ping"}')
echo "no_auth_http=$code"
TOKEN=$(docker exec conciencia-staging cat /data/mcp_gateway_token | tr -d '\n')
ping=$(curl -s -m 5 -X POST http://127.0.0.1:8790/mcp -H 'Content-Type: application/json' \
  -H "Authorization: Bearer ${TOKEN}" -d '{"jsonrpc":"2.0","id":1,"method":"ping"}')
echo "auth_ping=$ping"
tools=$(curl -s -m 5 -X POST http://127.0.0.1:8790/mcp -H 'Content-Type: application/json' \
  -H "Authorization: Bearer ${TOKEN}" -d '{"jsonrpc":"2.0","id":2,"method":"tools/list"}')
count=$(printf '%s' "$tools" | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["result"]["tools"]))')
echo "tools_count=$count"
call=$(curl -s -m 5 -X POST http://127.0.0.1:8790/mcp -H 'Content-Type: application/json' \
  -H "Authorization: Bearer ${TOKEN}" -d '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"workspace_list","arguments":{}}}')
echo "tools_call_ok=$(printf '%s' "$call" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["result"]["isError"] is False)')"

echo "== usage =="
docker stats --no-stream --format '{{.Name}} mem={{.MemUsage}} cpu={{.CPUPerc}}' conciencia-staging

echo "== hub =="
echo -n "hub_health: "; curl -s -m 5 http://127.0.0.1:8791/health; echo
hcode=$(curl -s -o /dev/null -w '%{http_code}' -m 5 http://127.0.0.1:8791/)
echo "hub_index_http=$hcode"
acode=$(curl -s -o /dev/null -w '%{http_code}' -m 5 http://127.0.0.1:8791/api/hub/overview)
echo "hub_api_noauth_http=$acode"
hapi=$(curl -s -m 5 http://127.0.0.1:8791/api/hub/overview -H "Authorization: Bearer ${TOKEN}")
echo "hub_api_ok=$(printf '%s' "$hapi" | python3 -c 'import json,sys; d=json.load(sys.stdin); print("roots" in (d.get("state") or {}))')"
echo "hub_index_has_sections=$(curl -s -m 5 http://127.0.0.1:8791/ | grep -c 'Context Vault')"

echo "== data volume =="
docker exec conciencia-staging ls -la /data | head -10

echo "== containers =="
docker ps --format '{{.Names}} {{.Status}}' | sort
