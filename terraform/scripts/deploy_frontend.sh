#!/usr/bin/env bash
# Compila el frontend contra el entorno demo y lo publica en S3 + CloudFront.
#
#   FRONTEND_DIR=~/dev/ZERO-Energy-Frontend-Ultima \
#   VITE_WALLETCONNECT_PROJECT_ID=<id> \
#   ./scripts/deploy_frontend.sh
#
# Lee bucket, distribucion y URL del JSON de entorno de `terraform output`.
set -euo pipefail

TF_DIR="$(cd "$(dirname "$0")/.." && pwd)"
: "${FRONTEND_DIR:?Define FRONTEND_DIR con la ruta del repo del frontend}"

out() { terraform -chdir="$TF_DIR" output -raw "$1"; }

BUCKET="$(out frontend_bucket)"
DISTRIBUTION="$(out frontend_distribution_id)"
RUNTIME_URL="$(out runtime_url)"
FRONTEND_URL="$(out frontend_url)"

echo "→ build ($RUNTIME_URL)"
(
  cd "$FRONTEND_DIR"
  [[ -d node_modules ]] || npm ci
  VITE_ZERO_RUNTIME_URL="$RUNTIME_URL" \
  VITE_ZERO_MOCK_WALLET=false \
  VITE_WALLETCONNECT_PROJECT_ID="${VITE_WALLETCONNECT_PROJECT_ID:-}" \
    npm run build
)

DIST="$FRONTEND_DIR/dist"

echo "→ s3://$BUCKET"
# Assets con hash: cache larga. index.html: sin cache. El JSON local de desarrollo no se publica.
aws s3 sync "$DIST" "s3://$BUCKET" --delete \
  --exclude index.html --exclude zero.runtime.json \
  --cache-control "public,max-age=31536000,immutable"
aws s3 cp "$DIST/index.html" "s3://$BUCKET/index.html" --cache-control "no-cache"

echo "→ invalidation"
aws cloudfront create-invalidation --distribution-id "$DISTRIBUTION" --paths "/index.html" "/" >/dev/null

echo "✓ $FRONTEND_URL"
