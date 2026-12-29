#!/usr/bin/env bash
# Deploys furo to a Sprite. Usage: deploy/sprite.sh ORG NAME
set -euo pipefail
org=${1:?usage: deploy/sprite.sh ORG NAME}; name=${2:?usage: deploy/sprite.sh ORG NAME}
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "Create .env from .env.example."; exit 1; }
bundle=$(mktemp -d)/furo.tgz
COPYFILE_DISABLE=1 tar czf "$bundle" --exclude __pycache__ --exclude .DS_Store pyproject.toml uv.lock furo

sprite() { fly sprites "$@"; }
sprite info -o "$org" "$name" >/dev/null 2>&1 || sprite create -o "$org" "$name" --skip-console
sprite file push -o "$org" -s "$name" "$bundle" /tmp/furo.tgz
sprite file push -o "$org" -s "$name" .env /tmp/furo.env
sprite exec -o "$org" -s "$name" --timeout 10m -- sh -lc '
  set -e
  mkdir -p "$HOME/furo" && cd "$HOME/furo"
  tar xzf /tmp/furo.tgz
  install -m 600 /tmp/furo.env .env && rm -f /tmp/furo.env /tmp/furo.tgz
  command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
  uv sync --frozen --no-dev
  uv run --no-sync playwright install --with-deps chromium
  uv run --no-sync furo doctor || true
  sprite-env service register furo --port 8080 --protocol http -- \
    sh -c "cd $HOME/furo && exec .venv/bin/furo serve --port 8080"
'
sprite config update -o "$org" "$name" --url-auth public
sprite info -o "$org" "$name"
echo "Check that PUBLIC_URL in .env is the URL above. If it changed, run this script again, then: furo register-webhook"
