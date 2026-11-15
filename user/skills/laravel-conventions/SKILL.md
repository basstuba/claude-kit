---
name: laravel-conventions
description: 自分の Laravel プロジェクトで使う規約（Controller → Service → Repository のレイヤー構成、ルートの書き方、型と PHPDoc、FormRequest、メール送信、マイグレーションの扱い、Blade の @php の切り出し、PHPUnit テストの書き方）。Laravel のコントローラー・サービス・リポジトリ・マイグレーション・テスト・Blade を書く、直す、レビューするときに使う。プロジェクトの CLAUDE.md や .claude/rules に別の決まりがあれば、そちらを優先する。
---

# Laravel の規約

Laravel のプロジェクトから抜き出した規約。プロジェクト固有のクラス名は例として書いている。PHP 8.3 以上（型付きクラス定数・`#[Override]`）を前提にする。上位のバージョンで同じことを標準の機能でできるようになったら、そちらを使う。

## レイヤー構成

**Controller → Service → Repository（インターフェース） → Eloquent モデル** の順に依存する。

- **Controller**：シングルアクション（`__invoke`）か、薄いリソースコントローラーにする。ロジックは書かず、Service をメソッドインジェクションで受け取る。
- **Service**（`app/Services`）：コンストラクタでリポジトリの**インターフェース**を受け取る。具象クラスやモデルの問い合わせに直接依存しない。
- **Repository**（`app/Repositories`）：`app/Repositories/Interfaces/XxxRepositoryInterface.php` を実装し、実装メソッドに `#[Override]` を付ける。**新しいリポジトリは必ず ServiceProvider（例：`RepositoryServiceProvider`）でバインドする。** 忘れると解決時にエラーになる。
- **値オブジェクト**：Service が受け渡す値は `final readonly class` にして `app/Services` に置く。セッション・キャッシュへの出し入れだけを持つクラスは `*Store` という名前にする。DB を使うものはリポジトリにする。
- **外部サービス**（決済・画像の保存など）：インターフェース越しに使い、ServiceProvider でバインドする。テストでは差し替える。
- **結果の返し方**：Service の結果が成功・失敗の2つで収まらない（処理中・すでに完了など）ときは、例外や真偽値ではなく `app/Enums` の `*Result` の enum を返し、呼び出し側が `match` で応答を選ぶ。入力の誤りは `ValidationException`。
- **Http/Responses**（`app/Http/Responses`）：Service の結果をリダイレクト・エラー表示などに変える処理を、複数のコントローラーで共有するときに置く。
- 新しく作る前に、似た FormRequest・トレイト・`App\Support` のクラスがないか確認する。

## ルート

- データも処理もない静的なページ（利用規約など）は、コントローラーを作らず `Route::view('/パス', 'ビュー名')->name(...)` にする。
- POST と組になっているフォームの表示は、クロージャで view を返さず、その POST を受けるコントローラーの `create()` で返す（リソースコントローラーの命名）。
- ルートには必ず `->name()` を付ける。テスト・Blade の URL は `route()` で組み立てる。

## 型と PHPDoc

型はコードに書き、PHPDoc には型宣言で表せないことだけを書く（Larastan で検査する）。

- 引数・戻り値・プロパティには型宣言を必ず書く。型宣言と同じ内容の `@param` / `@return` / `@var` は書かない。
- クラス定数にも型を付ける（`private const int LIMIT = 5;`）。依存はコンストラクタのプロパティ昇格（`private readonly XxxRepositoryInterface $xxxRepository`）で受け取る。
- PHPDoc に書くのは、コレクションの中身（`@return Collection<int, Item>`）、リレーション（`@return HasMany<Order, $this>`）、配列の形（`array{name: string}`）、呼び出し側で処理してほしい例外（`@throws`）だけ。
- Eloquent モデルのカラムは `@property` で書かない（Larastan がマイグレーションから読み取る）。
- 親・インターフェース・トレイトのメソッドを実装するときは `#[Override]` を付ける。つづりの間違い（例：`prepareForValidaton` は呼ばれないままエラーにならない）や、親・インターフェースのメソッドの削除・名前の変更に、読み込み時のエラーで気づけるため。付け忘れは PHPStan の `checkMissingOverrideMethodAttribute: true` で検査する（新しいプロジェクトでは最初から設定に入れる）。
- クラス・メソッドには日本語の docblock を付ける。プロパティ昇格だけのコンストラクタ、`#[Override]` の実装（説明は親側に書く）、Livewire の `render()` は省略してよい。

## 入力・メール

- バリデーションは FormRequest に書き、`messages()` で日本語のエラーメッセージを定義する。
- 入力の前後の空白の除去・全角数字の半角化などの整形は、1つの Support クラス（例：`FormText`）にまとめ、`prepareForValidation()` から呼ぶ。FormRequest ごとに `mb_convert_kana` を書き直さない。
- メールは、差出人・署名・件名の接頭辞を持つ抽象の Mailable を1つ作って継承する。個別のメールに直書きしない。
- 保存のあとに送るお礼・通知のメールは、レスポンスの後（`defer`。Laravel 11.23 以降。キューを使うプロジェクトならキュー）に送り、失敗は例外にせず `Log::error` に残す（保存は済んでいるため）。送信の成否を画面に返す必要があるもの（パスワード再設定・認証コード）は同期で送る。

## ログ

- ログは「あとで調べるときに必要な出来事」だけに、文脈（ID など）を付けて残す。例：外部サービスの呼び出しの失敗、保存後のメール送信の失敗、決済の状態の変化、想定外の分岐。
  `Log::error('お礼メールの送信に失敗', ['order_id' => $order->id])`
- 個人情報（メールアドレス・住所・パスワード・カード情報）はログに書かない。ID で残す。
- コントローラーの入口・出口に一律のログを手で書かない。全リクエストの記録が必要なら、ミドルウェアで1か所にまとめる。

## マイグレーション

- **main（リモート）に入ったマイグレーションは書き換えない。** 変更は修正用のマイグレーションを追加する（`add_<カラム>_to_<テーブル>_table` などの、何をするかがわかる名前）。
- 作業ブランチの未コミットのものは、DB に適用済みでも rollback して書き直してよい（誰にも共有されていないため）。書き直したら報告はする。
- `down()` には `up()` を戻す処理を必ず書く。
- `->change()` では、変更前の属性（`nullable`・`default`・`comment`）が引き継がれないので、残したいものはすべて書き直す。
- スキーマを変えたら、設計書（テーブル定義・ER 図）とのずれを報告し、ユーザーに確認してから同じブランチで設計書も直す。

## 認証

- 管理者は会員と別のモデル・テーブル・ガード（`admin`）にし、会員の認証（Fortify など）を流用しない。
- ログアウトは `session()->invalidate()` と `regenerateToken()` でセッション全体を破棄する。
- パスワードの照合は `Auth::guard(...)->validate()` を使い、自前で照合しない（Timebox のため）。
- 回数や期限の判定は、条件付きの UPDATE / DELETE の更新件数で行う（並行リクエスト対策）。

## Blade

- `@php` は、1〜4行のクラス文字列・変数の別名・`@props` の既定値のような小さなものだけに使う。初期値の計算・`match` によるクラスの組み立て・文言の分岐・複数のビューで同じ整形は、次に切り出す。
  - 状態でクラスが決まる部品：クラスベースのコンポーネント（`app/View/Components/`）
  - 整形：`App\Support` のクラス
  - 種類による文言の分岐：enum のメソッド
- Tailwind のクラスは完全な文字列で書く（連結で組み立てると Tailwind が検出できない）。
- 何度も出てくる部品は Blade コンポーネントにする。

## テスト（PHPUnit）

- テストメソッドには `test_` 接頭辞を付けず、`#[Test]` アトリビュートを付ける。メソッド名は日本語で、何を確認するかがわかる名前にする（例：`おすすめ商品は3件表示される()`）。クラス・メソッドに日本語の docblock を付ける。
- ルート単位の動作は `tests/Feature/`（機能ごとに1クラス）、ロジック単体は `tests/Unit/`。
- DB を使うテストは `RefreshDatabase` と Factory で作る。Seeder に依存しない。URL は `route()` で組み立てる。
- 1つのルートにつき、該当するものはすべて書く：正常系（ステータス・View・渡すデータ）、バリデーションエラー、未ログインのリダイレクト、境界値（件数の上限・並び順・0件）、金額の計算（期待値は config の値から組み立てる）。
- CSRF の検証はテストでスキップされるので、419 を確かめるテストでは `$this->app['env'] = 'local'` にする。
- 別ガードのルートを通したあと、同じテストで会員のリクエストを続けるときは `Auth::shouldUse('web')` で戻す。

## 品質の確認

- コードスタイルは Pint、静的解析は Larastan（レベル5以上、エラー0件を保つ）。カバレッジは80%以上（ドライバは PCOV）。
- マージ前に、Pint `--test`・Larastan・テスト・`composer audit`・`composer validate`・`route:cache`・`view:cache`（全 Blade のコンパイル。終わったらキャッシュを消す）・`npm run build`・`npm audit` を通す。
