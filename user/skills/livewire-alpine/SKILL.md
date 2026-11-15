---
name: livewire-alpine
description: Livewire（3 以降）と、Livewire 同梱の Alpine.js で画面の動きを書くときの規約（素の JS を書かない、Livewire コンポーネントの層の扱い、パスワードなどサーバーに送らない値、Livewire の起動前の操作を止める方法、モーダルのフォーカス）。Livewire コンポーネント・wire:click / wire:model・x-data を書く、直す、レビューするときに使う。
---

# Livewire と同梱 Alpine の規約

## 方針

- 言語は PHP に絞る。画面の動きは Livewire と、**Livewire 同梱の Alpine.js** で書き、素の JS は書かない。Alpine を npm などで別に入れない。
- Alpine の `x-data` の JS は Blade に残す。`Alpine.data` で `resources/js` に移さない（Blade の外に JS ファイルを増やさないため）。
- Alpine を使うレイアウトには `@livewireStyles` / `@livewireScripts` を読み込む（`[x-cloak]` の CSS もここから出る）。Livewire のコンポーネントがない画面（認証画面など）のレイアウトも同じ。

## Livewire コンポーネントの層

- `app/Livewire` のコンポーネントは Controller と同じ層として扱う。Service だけに依存し、リポジトリや Eloquent の問い合わせを直接書かない（モデルは Service から受け取った値として使うだけ）。
- Service は `mount()` / `render()` / アクションのメソッドインジェクションで受け取る。
- 複数のコンポーネントで共通の処理は `app/Livewire/Concerns` のトレイト（`WithXxx`）にする。型の違う値を扱うトレイトは `@template` を付け、使う側で `@use WithXxx<Detail>` と型を指定する。
- 一覧のボタンからモーダルのコンポーネントを開くときは `Livewire.dispatch('open-xxx', { id })` と `#[On('open-xxx')]` を使い、イベント名は1か所（enum のメソッドなど）で決める。

## サーバーに送らない値

- パスワードの表示切り替えのように、サーバーに送るべきでない値を扱う部品は Livewire コンポーネントにせず、Alpine の `x-data` で書く（例：`x-data="{ shown: false }"` と `x-bind:type`）。初期の HTML は安全な状態（`type="password"`）にし、Alpine の起動前は `x-cloak` で切り替えボタンを隠す。
- 送信時・ブラウザの戻る（bfcache の復元。`pageshow`）では伏せ字に戻す。

## Livewire の起動前の操作を止める

回線の遅いスマホでは、Livewire の起動前に押しても反応しない。起動前は操作できないようにし、Alpine の起動後に外す。属性は1つのヘルパー（例：`App\Support\LivewireBoot`）から出し、Blade で手書きしない。

| 要素 | 起動前 | 起動後 | 理由 |
|---|---|---|---|
| `wire:click` のボタン | `disabled` | `x-bind:disabled="false"` | |
| 入力欄（`wire:model`。`.live` の有無を問わない） | `readonly`（`disabled` にしない） | `x-bind:readonly="false"` | `disabled` の欄はフォーム送信に含まれない。起動時に Livewire が値を欄へ書き戻すので、起動前に打った文字が消えるおそれもある |
| `wire:model.live` のラジオボタン・選択欄 | `inert`＋`aria-disabled="true"` | `x-bind:inert="false"` | readonly が効かず、disabled だと送信されない |

- `wire:cloak` で隠す方法は使わない。
- 起動後の Livewire の更新リクエストの描画では、これらの属性を付けない（morph で付き直して操作できなくなるため）。
- 通常のフォーム送信の確定ボタンは、起動前でも押せるまま残す。
- もともと押せない条件（ページ送りの端など）はヘルパーに渡し、起動後も外れないようにする。
- 付け忘れを防ぐテストを書く：`resources/views` 以下の全 Blade から `wire:click`・`wire:change`・`wire:model` の要素を探し、属性がなければ失敗させる。付けない要素は、理由つきの除外リストに足す（例：起動後でないと開けないモーダルの中）。

## モーダル・開閉

- 確認のモーダルは `x-trap`（同梱の Alpine の Focus プラグイン）でフォーカスを閉じ込める。最初のフォーカスは安全な側（「キャンセル」）にし、閉じたら開いたボタンへ戻す。
- 背景のクリックと Esc で閉じる。
- 開閉の状態を保存したいもの（サイドメニューなど）は `$persist(...).as('キー')` を使う。保存された状態と違う見た目が一瞬出ないよう、起動まで `x-cloak` で隠す。サーバーが出す class は初期状態と同じにする。
- アニメーションは Alpine の起動後に transition のクラスを付け（再読み込み・ページ移動では動かさない）、`motion-safe:` を付ける。閉じている側は `invisible` にして Tab でフォーカスが入らないようにする。
- 二重送信は、送信中フラグ（`sending`）でボタンを押せなくして防ぎ、`pageshow` で戻す。

## テスト

- コンポーネントは `Livewire::test(...)` で、アクション・イベント・検証エラーを確かめる。
- 起動前の属性は、最初の描画（HTTP のレスポンス）に付いていて、更新リクエストの描画に付かないことをテストする。
