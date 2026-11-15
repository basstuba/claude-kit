#!/usr/bin/env bash
# {{BASE_BRANCH}} にマージする前の検証（リポジトリ直下で ./scripts/verify.sh）
# GitHub Actions（.github/workflows/ci.yml）と同じ項目に、composer validate・route:cache・view:cache を加えて、手元の {{PHP_SERVICE}}・{{NODE_SERVICE}} コンテナで実行する。
# すべて通ったら、そのコミットを .git/verified-commits に記録する。
# {{BASE_BRANCH}} 上の git merge は、マージするブランチの先頭コミットがここに記録されていないと hook（.claude/hooks/guard-merge.py）で止まる。
set -euo pipefail
cd "$(dirname "$0")/.."

# 未コミットの変更があると、記録するコミットと検証した中身がずれるため止める
if [ -n "$(git status --porcelain)" ]; then
    echo "未コミットの変更があります。コミットしてから実行してください。" >&2
    git status --short >&2
    exit 1
fi

commit=$(git rev-parse HEAD)
branch=$(git branch --show-current)
echo "検証するコミット：${branch} ${commit:0:7}"

step() {
    echo
    echo "==> $1"
}

step "composer.json の検証"
docker compose exec -T {{PHP_SERVICE}} composer validate

step "コードスタイル（Pint）"
docker compose exec -T {{PHP_SERVICE}} ./vendor/bin/pint --test

step "静的解析（Larastan）"
docker compose exec -T {{PHP_SERVICE}} ./vendor/bin/phpstan analyse --memory-limit=1G --no-progress

step "テストとカバレッジ（{{COVERAGE_MIN}}%未満で失敗）"
docker compose exec -T {{PHP_SERVICE}} php artisan test --coverage --min={{COVERAGE_MIN}}

step "依存の脆弱性（composer audit）"
docker compose exec -T {{PHP_SERVICE}} composer audit

# CIにはない項目。route:cache はルートの重複や書き方の誤りを、view:cache はテストで開いていない画面も含めた全Bladeの構文エラーを見つける。
# キャッシュが残ると開発中の変更が反映されないため、失敗したときも含めて必ず消す
step "ルートとBladeのキャッシュ（route:cache・view:cache）"
trap 'docker compose exec -T {{PHP_SERVICE}} php artisan route:clear >/dev/null; docker compose exec -T {{PHP_SERVICE}} php artisan view:clear >/dev/null' EXIT
docker compose exec -T {{PHP_SERVICE}} php artisan route:cache
docker compose exec -T {{PHP_SERVICE}} php artisan view:cache

# {{NODE_SERVICE}} コンテナで開発サーバー（Vite など）が動いていることがあるため、npm ci で node_modules を入れ直すことはしない
step "ビルド"
docker compose exec -T {{NODE_SERVICE}} npm run build

step "依存の脆弱性（npm audit）"
docker compose exec -T {{NODE_SERVICE}} npm audit

echo "$commit" >> "$(git rev-parse --git-path verified-commits)"
echo
echo "すべて通りました。${branch} ${commit:0:7} を検証済みとして記録しました。"
