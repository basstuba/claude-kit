# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

（このファイルは claude-kit の雛形から作った。「（ここに書く）」の箇所を、プロジェクトに合わせて埋める。埋め終わったらこの行も消す。）

## プロジェクト概要

（ここに書く：何のためのプロジェクトか、誰が使うか、主な機能）

技術スタック：（ここに書く：Laravel・PHP・DB・認証・フロントなどのバージョンと採用したもの）

リポジトリ直下にはDocker構成（`compose.yaml`）、`docs/`、`scripts/` などがある。**Laravelアプリ本体は `{{APP_DIR}}/` にあり**、`{{PHP_SERVICE}}` コンテナと `{{NODE_SERVICE}}` コンテナにマウントされる。

## 仕様は `docs/` にある

設計書（日本語の md）が実装内容の正となる。機能を実装する前に確認すること。
- `{{DESIGN_DOC}}`：（ここに書く：ルート → コントローラー → アクションの対応表、ルートの共通の決まりなど）
- （ここに書く：案件概要・ページ一覧・機能一覧・テーブル定義・ER図など、ほかの設計書とその内容）

草案など、実装の正ではない文書がある場合は、ここに書く（例：「`docs/xxx.xlsx` は草案で更新しない」）。

## コマンド

PHPのコマンドは `{{PHP_SERVICE}}` コンテナ、npmのコマンドは `{{NODE_SERVICE}}` コンテナで実行する（リポジトリ直下から実行）。

```bash
docker compose up -d --build
docker compose exec {{PHP_SERVICE}} composer install
docker compose exec {{PHP_SERVICE}} php artisan key:generate
docker compose exec {{PHP_SERVICE}} php artisan migrate --seed      # または migrate:fresh --seed
docker compose exec {{PHP_SERVICE}} php artisan test                # 全テスト
docker compose exec {{PHP_SERVICE}} php artisan test --filter=SomeTest
docker compose exec {{PHP_SERVICE}} php artisan test --coverage     # カバレッジ計測
docker compose exec {{PHP_SERVICE}} ./vendor/bin/pint               # コードスタイル
docker compose exec {{PHP_SERVICE}} ./vendor/bin/phpstan analyse --memory-limit=1G   # 静的解析（Larastan。設定は {{APP_DIR}}/phpstan.neon）
docker compose exec {{NODE_SERVICE}} npm run build                  # 本番用にCSS/JSをビルド
./e2e/run.sh                                                        # E2Eテスト（専用DB {{E2E_DB}} を作り直して流す）
./scripts/verify.sh                                                 # マージ前の検証（CIの項目＋composer validate・route:cache・view:cache。通ったコミットを .git/verified-commits に記録する）
```

（ここに書く：上のほかに、プロジェクトで必要なコマンド。例：`storage:link`、キューの起動、スケジューラ）

サービス：アプリは {{APP_URL}}、Mailpit は {{MAILPIT_URL}}。（ここに書く：phpMyAdmin など、ほかのサービスとポート）

## アーキテクチャ

レイヤー構成は **Controller → Service → Repository（インターフェース） → Eloquentモデル**。詳しい規約（レイヤーの決まり・ルート・型と PHPDoc・入力とメール・マイグレーション・Blade・テスト）は、自作スキル `laravel-conventions` を読む。Livewire を使うなら `livewire-alpine`、Figma のデザインがあるなら `figma-implementation` も読む。

（ここに書く：参考にする実装（例：`HomeController` → `HomeService` → `ItemRepository`）、認証の方式、決済などの外部サービス、ほかにある層）

プロジェクト固有の規約は `.claude/rules/` に置く（該当するファイルを触るときに読み込まれる。スキルと食い違うときは、こちらを優先する）。キットの標準は次の1つ。
- `uat.md`：UAT（受け入れテスト）のシナリオの書き方と、`{{UAT_DIR}}/` のファイルの書式（置き場所は `{{UAT_DIR}}/{{UAT_AREAS}}/`）

（ここに書く：追加した規約のファイルとその内容。例：`backend.md`・`frontend.md`）

## 機能追加の流れ

設計書のルートを実装するときは `/add-feature` スキルを使う。作業ブランチを切る → 受け入れ条件とUATシナリオ（`{{UAT_DIR}}/<{{UAT_AREAS_OR}}>/`）を作ってユーザーのOKをもらう → `implementer` エージェント（sonnet / effort: high）が実装・テスト → テストが通ってから `uat-tester` エージェントがPlaywrightでUAT → `/code-review` でレビュー → ユーザーがチェックリストで受け入れ確認、の順に進める。`{{BASE_BRANCH}}` ブランチ上で `{{APP_DIR}}/` を編集するとhookでブロックされる。マイグレーションは、`{{BASE_BRANCH}}` にコミット済みのものと、DBに適用済みのものの書き換えがhookでブロックされる（修正用のマイグレーションを追加して直す）。

サブエージェント（`implementer`・`uat-tester` など）の Bash は、`.claude/hooks/guard-agent-commands.py` が検査し、git の読み取り以外のサブコマンド・`gh`（GitHub のコマンドは読み取りも含めて不可）・`rm` の再帰/強制などの削除・DBやコンテナの破壊（`migrate:fresh`・`docker compose down -v` など）・`npx` をブロックする（メインセッションは対象外。必要な操作はメインセッションに報告して任せる）。

設計書と実装のずれを調べるときは `doc-diff-checker` エージェント（Opus / effort: high。Read・Grep・Glob のみの読み取り専用）に、対象の設計書を1つ（または組）指定して頼む。コードも設計書も編集せず、ずれを事実だけ一覧にして返すので、直すかどうかの仕分けと修正はメインセッションが行う。

## マージ前の検証と CI

作業ブランチを `{{BASE_BRANCH}}` にマージする前には、作業ブランチ上ですべてコミットしてから `./scripts/verify.sh` を実行し、CIと同じ項目（Pint `--test`・Larastan・テストとカバレッジ{{COVERAGE_MIN}}%・`composer audit`・`npm run build`・`npm audit`）に、`composer validate`・`route:cache`・`view:cache`（全Bladeのコンパイル。終わったらキャッシュは消す）を加えて通ることを確かめる。`{{BASE_BRANCH}}` 上の `git merge` は、マージするブランチの先頭コミットが検証済みでないとhookでブロックされる（検証のあとにコミットを足したら再実行する）。静的解析はエラー0件を保つ。

`{{BASE_BRANCH}}` への push のたびに GitHub Actions（`.github/workflows/ci.yml`）が、Pint（`--test`）・Larastan・テスト（カバレッジ{{COVERAGE_MIN}}%未満で失敗）・`composer audit`・`npm run build`・`npm audit` を実行する。E2Eは含めない。

## 規約

- コードコメント、docblock、UIの文言の言語：（ここに書く）
- コミットメッセージの書き方：（ここに書く。共通設定の決まりと違う場合だけ）
- （ここに書く：このプロジェクト固有の決まり）
