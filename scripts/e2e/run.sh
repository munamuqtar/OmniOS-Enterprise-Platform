#!/bin/sh
# Runs a browser end-to-end script in the official Playwright image (Chromium included), against a running stack.
# Usage: ADMIN_PASS=... scripts/e2e/run.sh branding.e2e.mjs https://localhost
# It changes data (the branding script renames the organization and uploads a logo): use a test stack, not production.
set -e
script=${1:?script name}; base=${2:-https://localhost}
dir=$(cd "$(dirname "$0")" && pwd)
docker run --rm --network host -e ADMIN_USER="${ADMIN_USER:-admin}" -e ADMIN_PASS="${ADMIN_PASS:?set ADMIN_PASS}" \
  -v "$dir":/e2e -w /e2e mcr.microsoft.com/playwright:v1.56.1-noble \
  sh -c "[ -d node_modules/playwright ] || npm i --no-save --silent playwright@1.56.1; node $script $base"
