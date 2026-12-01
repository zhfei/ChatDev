#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
docker info >/dev/null
docker compose version >/dev/null
[[ "$(uname -m)" == x86_64 ]] || { echo 'This bundle requires an x86_64 VPS'; exit 1; }
if [[ ! -f .env ]]; then
  umask 077
  read -r -p 'Model API base URL [https://dashscope.aliyuncs.com/compatible-mode/v1]: ' base
  read -r -s -p 'Model API key: ' key; echo
  [[ -n "$key" ]] || { echo 'API key required'; exit 1; }
  # Single-quoted dotenv values are literal; reject quote/newline input.
  [[ "$key$base" != *"'"* && "$key$base" != *$'\n'* && "$key$base" != *$'\r'* ]] || exit 1
  printf "BASE_URL='%s'\nAPI_KEY='%s'\nMAC_ALLOW_UNSAFE_CODE_EXECUTION=0\n" "${base:-https://dashscope.aliyuncs.com/compatible-mode/v1}" "$key" > .env
  unset key
fi
version=$(cat VERSION)
[[ "$version" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$ ]] || exit 1
echo 'Loading image into Docker (this may take several minutes)...'
docker load -i images.tar.gz
# Test the candidate without overwriting the last successful version record.
umask 077
printf 'CHATDEV_VERSION=%s\n' "$version" > pending-version.env
docker compose --env-file pending-version.env config --quiet
echo 'Starting container and waiting for health checks...'
docker compose --env-file pending-version.env up -d --force-recreate --remove-orphans --wait --wait-timeout 180
published=$(docker compose --env-file pending-version.env port app 8080)
if [[ "$published" != '0.0.0.0:8080' ]]; then
  echo "Public port check failed: expected 0.0.0.0:8080, got $published" >&2
  exit 1
fi
echo "Public HTTP port verified: $published (no SSH tunnel required)"
docker compose --env-file pending-version.env exec -T app python -c "import urllib.request,json; r=json.load(urllib.request.urlopen('http://127.0.0.1:8080/api/workflows')); assert isinstance(r['workflows'],list); print('Workflow API proxy OK')"
# Only a fully validated deployment can advance successful/previous snapshots.
# Keep application config and Compose together with the image version.
if [[ -f successful-version.env ]]; then
  cp successful-version.env previous-version.env
  cp successful-app.env previous-app.env
  cp successful-compose.yaml previous-compose.yaml
  chmod 600 previous-version.env previous-app.env previous-compose.yaml
fi
cp .env successful-app.env
cp compose.yaml successful-compose.yaml
cp pending-version.env successful-version.env
cp pending-version.env version.env
chmod 600 successful-*.env successful-compose.yaml
echo 'Deployment health checks passed.'
