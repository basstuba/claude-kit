#!/usr/bin/env bash
# E2Eテストを実行する（リポジトリ直下で ./e2e/run.sh）
#   ./e2e/run.sh                              普段の実行
#   ./e2e/run.sh tests/auth.spec.ts -g E-1    playwright test にそのまま渡す
# 実行のたびに E2E 専用のDB（{{E2E_DB}}）を作り直す。開発用のDB・開発用のアプリには触れない。
#
# これは骨組み。Playwright の設定（e2e/playwright.config.ts）とテスト本体（e2e/tests/）、
# compose.yaml の E2E 用のサービス（{{E2E_SERVICE}}・{{E2E_WEB_SERVICE}}・{{E2E_PLAYWRIGHT_SERVICE}}、プロファイル {{E2E_PROFILE}}）は、プロジェクトごとに用意する。
set -euo pipefail
cd "$(dirname "$0")/.."

# E2E用のアプリを起動する（依存する DB・メールのコンテナも一緒に起動する前提）
docker compose --profile {{E2E_PROFILE}} up -d {{E2E_SERVICE}} {{E2E_WEB_SERVICE}}
# E2Eではビルド済みのCSS/JSを使う
docker compose run --rm --no-deps {{NODE_SERVICE}} npm run build

# 接続先が {{E2E_DB}} でなければ止める（設定キャッシュなどで開発用DBを指していたら、作り直すと全データが消えるため）。
# この確認は消さないこと。
database=$(docker compose exec -T {{E2E_SERVICE}} php artisan tinker --execute 'echo config("database.connections.".config("database.default").".database");')
if [ "$database" != "{{E2E_DB}}" ]; then
    echo "E2E用アプリの接続先DBが {{E2E_DB}} ではありません（${database}）。設定キャッシュ（bootstrap/cache/config.php）が残っていないか確認してください。" >&2
    exit 1
fi
docker compose exec -T {{E2E_SERVICE}} php artisan migrate:fresh --seed --force

# 依存が未インストール、または package-lock.json が更新されたときだけ入れ直す
if [ ! -f e2e/node_modules/.package-lock.json ] || [ e2e/package-lock.json -nt e2e/node_modules/.package-lock.json ]; then
    docker compose --profile {{E2E_PROFILE}} run --rm --no-deps {{E2E_PLAYWRIGHT_SERVICE}} npm ci
fi

docker compose --profile {{E2E_PROFILE}} run --rm {{E2E_PLAYWRIGHT_SERVICE}} npm test -- "$@"
