# claude-kit

Claude Code で Laravel のプロジェクトを開発するときの仕組み（エージェント・スキル・hook・検証スクリプト・CI）を、新しいプロジェクトに写して使うためのキットです。個人開発の1つ目のプロジェクトで作って使ったものを、パスやコンテナ名を設定にして使い回せるようにしました。

## 目的と前提

目的：新しいプロジェクトのたびに、同じ仕組みを手で作り直さないこと。仕組みを写すだけでなく、**なぜその仕組みにしたか**も残しておくこと（下の「ファイルの役割と作った理由」）。

前提：

- Laravel のアプリ ＋ Docker Compose の構成（PHP と Node のサービスがあり、`docker compose exec` で artisan・composer・npm を実行する）
- Claude Code を使う
- 共通設定（`~/.claude/CLAUDE.md`）に、どのプロジェクトにも当てはまる決まり（日本語でやり取りする、修正もサブエージェントに任せる、許可が要る操作は依頼文で「実行しない」と書く、など）がある。キットの雛形には書かない。
- 技術ごとの自作スキルが `~/.claude/skills/` にある。キットの雛形はこれを読む前提で、規約を重ねて書かない。
  - `laravel-conventions`：レイヤー構成・ルート・型・入力とメール・マイグレーション・Blade・テストの規約
  - `livewire-alpine`：Livewire を使うときの規約
  - `figma-implementation`：Figma のデザインを実装するときの進め方
- Python 3（hook とテストに使う。標準ライブラリだけ）と bash（`install.sh`・`verify.sh`・`e2e/run.sh`）

## 使い方

1. 設定ファイルを作る。

   ```bash
   cp kit.conf.example my-project.kit.conf    # 置き場所は自由。プロジェクトのリポジトリの外が楽
   # my-project.kit.conf を開き、プロジェクトに合わせて値を書き換える
   ```

2. 雛形をプロジェクトに置く。

   ```bash
   ./install.sh my-project.kit.conf /path/to/project
   ```

   - `template/` の全ファイルの `{{KEY}}` を設定の値に置き換えて、プロジェクトの同じ相対パスに置く。`.sh` と `.py` には実行権限を付ける。
   - 設定の書き漏れで `{{KEY}}` が残るときは、何も置かずにエラーで止まる。
   - プロジェクトに同じファイルがすでにあるときは、上書きせず、差分（diff）を表示してスキップする。差分を見て、必要な部分を手で取り込む。もう一度流しても安全（同じ内容のファイルは「同じ内容」としてスキップする）。

3. プロジェクトの `CLAUDE.md` の「（ここに書く）」を埋める（`install.sh` が、空欄の残っているファイルを最後に知らせる）。`.claude/agents/doc-diff-checker.md` と `.claude/rules/uat.md` にも空欄がある。

4. プロジェクトで次を用意する（キットには入れていない）。
   - Playwright の設定とテスト本体（`e2e/`）と、`compose.yaml` の E2E 用のサービス
   - プロジェクト固有の規約（`.claude/rules/`）
   - `phpstan.neon`（Larastan）・`pint.json` など、`verify.sh` と CI が呼ぶツールの設定
   - `.gitignore` に `.playwright-mcp/` を入れる（Playwright MCP がブラウザを操作したときに、ページの内容・スクリーンショット・ダウンロードしたファイルを自動で書き出すフォルダ。画面の個人情報が入ることがあるため、リポジトリに入れない。UAT の証拠のスクリーンショットは、設定の `UAT_DIR` の下に保存する）

5. 最初のコミットのあと、`./scripts/verify.sh` を実行して、検証が通ることを確かめる。

### 設定の値（`kit.conf.example`）

| KEY | 意味 |
|---|---|
| `APP_DIR` | Laravel アプリ本体のフォルダ（リポジトリ直下からの相対パス。`.`・絶対パス・`..` は不可） |
| `BASE_BRANCH` | 保護するメインのブランチ（既定 `main`） |
| `PHP_SERVICE` / `NODE_SERVICE` | compose の PHP・Node のサービス名 |
| `APP_URL` / `MAILPIT_URL` | 開発中のアプリとメール受信（Mailpit）の URL。UAT が使う |
| `COVERAGE_MIN` | カバレッジの下限（%）。`verify.sh` と CI |
| `DESIGN_DOC` | ルート → コントローラー → アクションの対応表がある設計書 |
| `UAT_DIR` / `UAT_AREAS` | UAT シナリオの置き場所と、区分（カンマ区切り） |
| `E2E_SERVICE` / `E2E_DB` | E2E 用の PHP のサービス名と、E2E 専用のDB名 |
| `E2E_WEB_SERVICE` / `E2E_PLAYWRIGHT_SERVICE` / `E2E_PROFILE` | E2E 用の Web・Playwright のサービス名と、compose のプロファイル名 |
| `PHP_VERSION` / `PHP_EXTENSIONS` / `NODE_VERSION` | CI で使う PHP・Node のバージョンと、PHP の拡張 |

`install.sh` が `UAT_AREAS` から `UAT_AREAS_OR`（`admin,user` → `admin|user`）を作る。雛形の中のパスの書き方（`docs/uat/<admin|user>/`）に使う。設定には書かない。

## ファイルの役割と作った理由

しおや農園の開発で、サブエージェントに任せる作業が増えるほど、「依頼文に書いたこと」と「実際に起きたこと」がずれることがわかりました。そのため、このキットの考え方は次の3つです。

- **依頼文はお願いであって、保証ではない。** 守らせたいことは、hook（ツールの実行前に走る検査）と、使えるツールの制限で守る。
- **役割を分けて、確認の目を保つ。** 実装する人・受け入れテストをする人・設計書との差を調べる人・最終判断をする人を分ける。
- **マージの前に、CI と同じ検証を手元で通す。** 通っていないものは、仕組みで合流させない。

詳しい経緯は[しおや農園の振り返り](https://github.com/basstuba/shioyafarm/blob/main/docs/retrospective.md)にあります。

| ファイル | 役割 | 作った理由 |
|---|---|---|
| `template/CLAUDE.md` | プロジェクトの説明の雛形（概要・仕様・コマンド・アーキテクチャ・規約） | 毎回読み込まれるので、そのプロジェクトのことだけを書く。add-feature の流れ・hook・verify の説明は汎用なので残してある。 |
| `template/.claude/skills/add-feature/SKILL.md` | 機能追加の流れ（ブランチ → 受け入れ条件とUAT → implementer → テスト確認 → uat-tester → レビュー → ユーザーの受け入れ） | 毎回同じ手順を口頭で伝えないため。実装と UAT はメインセッションでやらず、必ずエージェントに任せる。 |
| `template/.claude/agents/implementer.md` | 実装とテストの担当（sonnet） | 規約は自作スキルを読ませる。プロジェクトの `.claude/rules/` があればそちらを優先する。 |
| `template/.claude/agents/uat-tester.md` | Playwright で画面を操作する受け入れテストの担当 | 実装した本人が確かめると見落とすため。Playwright MCP が応答しなくなる事故に備えて、見張り（タイムアウト）の書き方も入れてある。 |
| `template/.claude/agents/doc-diff-checker.md` | 設計書と実装のずれを、事実だけ一覧にする（Read・Grep・Glob だけの読み取り専用） | 経緯を知らないエージェントに見てもらうと、「意図した変更だから」と見過ごしていたずれも洗い出せるため。編集できないよう、ツールを絞ってある。 |
| `template/.claude/rules/uat.md` | UAT のシナリオの書き方と、ファイルの書式 | シナリオは実装の前に設計書から作り、実装を見て作らない。受け入れの判断は Claude がしない。 |
| `template/.claude/hooks/guard-agent-commands.py` | サブエージェントの Bash から、git の書き込み・`gh`・再帰削除・DBやコンテナの破壊・`npx` を止める（メインセッションは対象外） | 依頼文で git を禁止していたのに、サブエージェントが `git mv` や `git reset` を実行したことがあったため。「できなければ報告」と書いたら、許可が要るコマンドを「できたので実行した」こともあった。 |
| `template/.claude/hooks/guard-main-branch.py` | メインのブランチ上でアプリのコードを編集できなくする | 作業ブランチを切り忘れたまま、メインに直接変更が入るのを防ぐ。 |
| `template/.claude/hooks/guard-migrations.py` | コミット済み・DBに適用済みのマイグレーションの書き換えを止める | 共有されたマイグレーションを書き換えると、環境ごとにスキーマがずれる。修正用のマイグレーションを足させる。適用状況を確認できないときは、安全のため止める。 |
| `template/.claude/hooks/guard-merge.py` | 検証済みでないブランチの、メインへのマージを止める（`verify.sh` と組） | CI で依存パッケージの脆弱性チェックが落ちてから気づいたことがあったため。マージの前に同じ項目を手元で通す。 |
| `template/.claude/settings.json` | hook の登録と、deny / ask の許可の設定 | 環境変数ファイルの読み書きの禁止、`git push`・`migrate:fresh`・`npx` などの確認。`language` は共通設定にあるので入れていない。 |
| `template/scripts/verify.sh` | マージ前の検証（CI と同じ項目に、`composer validate`・`route:cache`・`view:cache` を加える）。通ったコミットを `.git/verified-commits` に記録する | `guard-merge.py` が、この記録を見てマージを許す。未コミットの変更があると、記録と中身がずれるので止まる。 |
| `template/.github/workflows/ci.yml` | メインへの push のたびに、Pint・Larastan・テスト・`composer audit`・ビルド・`npm audit` | 手元の検証を通らなかったものや、環境の違いで落ちるものを見つける。E2E は含めない。 |
| `template/e2e/run.sh` | E2E の実行の骨組み | E2E 用のDBを作り直す前に、接続先がその名前（`E2E_DB`）であることを確かめて、違えば止める。設定キャッシュが残って開発用のDBを指したまま作り直すと、全データが消えるため。この確認は消さない。 |

`guard-agent-commands.py` の中身は、プロジェクトの設定に依存しないので、置き換えの印がない。

### hook の入力と終了コード

どの hook も、標準入力に JSON（`tool_name`・`tool_input`・`cwd`、サブエージェントなら `agent_id`）を受け取り、終了コード 0 で通し、2 で止める（理由は標準エラーに出す）。プロジェクトのフォルダは環境変数 `CLAUDE_PROJECT_DIR` で受け取る。

## テストの実行方法

Python の標準ライブラリの `unittest` だけを使います（pytest は不要）。キットのフォルダで実行します。

```bash
python3 -m unittest discover -s tests          # 全部
python3 -m unittest discover -s tests -v       # 項目を表示
python3 -m unittest tests.hooks.test_guard_merge   # 1ファイルだけ
```

- `tests/hooks/`：4本の hook のテスト。一時フォルダに `install.sh` でテスト用の設定を入れて、配置された hook に JSON を渡して終了コードを確かめる。`guard-main-branch.py`・`guard-merge.py`・`guard-migrations.py` は、一時フォルダの中で git リポジトリを作る。`guard-migrations.py` が docker を呼ぶ分岐は、`PATH` の先頭に置いた偽の `docker` で確かめる。`guard-agent-commands.py` は、止めるコマンド・通すコマンドの表で確かめる。
- `tests/scripts/`：`install.sh`（置き換え・書き漏れの検出・既存ファイルを上書きしないこと・実行権限・構文）、`verify.sh`（通ったときだけ記録すること、`guard-merge.py` との組）、`e2e/run.sh`（接続先のDBの確認）のテスト。
- 一時フォルダは `tempfile.TemporaryDirectory` が片付ける。テストは、開発中のセッションの環境変数（`CLAUDE*`・`GIT_*`）を引き継がない。

雛形を直したら、テストを流してください。`kit.conf.example` と雛形の印が食い違うと、テストが失敗します。

## 制限

- `APP_DIR` は、リポジトリ直下にあるフォルダ（`src`・`backend/laravel` など）にします。アプリがリポジトリ直下にあるプロジェクトは、`guard-main-branch.py` と `guard-migrations.py` の判定が合わないため、`install.sh` が止めます。
- hook は Linux・WSL・macOS で動かす想定です。

## このキットに入れていないもの

- **Playwright のテスト本体と設定**：プロジェクトごとに書く。`e2e/run.sh` は、その実行の骨組みだけです。
- **レビュアーのエージェント**：規約（`.claude/rules/`）と設計書を読んだうえでレビューする、専用のエージェント。1つ目のプロジェクトでは、汎用の `/code-review` だけだったため、プロジェクトの規約や設計書を前提にした指摘が出ませんでした。次のプロジェクトで使いながら作る予定です。
- **`.claude/rules/testing.md`**：中身が自作スキル `laravel-conventions` のテストの節と重なるため。
- **Livewire・Figma の手順**：自作スキル（`livewire-alpine`・`figma-implementation`）に任せる。
- **共通設定にあること**：日本語でやり取りする、修正もサブエージェントに任せる、など。

## 共通設定（`user/`）

全プロジェクトで使う設定の本体を、git で履歴を残すためにここに置いています。`~/.claude` からシンボリックリンクで参照します。

| キットの中 | リンクを置く場所 |
|---|---|
| `user/CLAUDE.md` | `~/.claude/CLAUDE.md` |
| `user/skills/laravel-conventions/` | `~/.claude/skills/laravel-conventions` |
| `user/skills/livewire-alpine/` | `~/.claude/skills/livewire-alpine` |
| `user/skills/figma-implementation/` | `~/.claude/skills/figma-implementation` |

```bash
ln -s "$PWD/user/CLAUDE.md" ~/.claude/CLAUDE.md
for s in laravel-conventions livewire-alpine figma-implementation; do
  ln -s "$PWD/user/skills/$s" ~/.claude/skills/$s
done
```

`~/.claude/settings.json` は、認証やプラグインなど端末ごとの値も入るため、キットに入れていません。

## ライセンス

[MIT License](LICENSE)。自由に使い、改変・再配布してかまいません。
