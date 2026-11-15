#!/usr/bin/env bash
# claude-kit の雛形（template/）を、設定（kit.conf）の値で置き換えて、プロジェクトに置く。
#   ./install.sh <kit.conf のパス> <プロジェクトのパス>
#
# - template/ の全ファイルの {{KEY}} を kit.conf の値に置き換えて、プロジェクトの同じ相対パスに置く。
# - 置き換えたあとに {{KEY}} が残っていたら（kit.conf の書き漏れ）、何も置かずにエラーで止める。
# - プロジェクトに同じファイルがすでにあれば、上書きせず、差分（diff）を表示してスキップする。
# - 新しく置いた .sh と .py には実行権限を付ける。
set -euo pipefail

# bash 5.2 では、置換後の文字列の & が特別扱いされることがあるため、切っておく（古い bash では無視される）
shopt -u patsub_replacement 2>/dev/null || true

die() {
    echo "エラー: $*" >&2
    exit 1
}

if [ "$#" -ne 2 ]; then
    echo "使い方: $0 <kit.conf のパス> <プロジェクトのパス>" >&2
    exit 2
fi

conf=$1
project=$2
kit_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
template_dir=$kit_dir/template

[ -f "$conf" ] || die "設定ファイルが見つかりません: $conf"
[ -d "$project" ] || die "プロジェクトのフォルダが見つかりません: $project"
[ -d "$template_dir" ] || die "template/ が見つかりません: $template_dir"

# ---- 設定の読み込み（source はせず、KEY=値 の行だけを読む） ----
keys=()
values=()

set_value() {
    local key=$1 value=$2 i
    for i in "${!keys[@]}"; do
        if [ "${keys[$i]}" = "$key" ]; then
            die "$conf: $key が2回書かれています"
        fi
    done
    keys+=("$key")
    values+=("$value")
}

get_value() {
    local i
    for i in "${!keys[@]}"; do
        if [ "${keys[$i]}" = "$1" ]; then
            printf '%s' "${values[$i]}"
            return 0
        fi
    done
    return 1
}

lineno=0
while IFS= read -r line || [ -n "$line" ]; do
    lineno=$((lineno + 1))
    line=${line%$'\r'}
    trimmed=${line#"${line%%[![:space:]]*}"}
    case $trimmed in
        '' | '#'*) continue ;;
    esac
    if [[ $trimmed =~ ^([A-Z][A-Z0-9_]*)=(.*)$ ]]; then
        key=${BASH_REMATCH[1]}
        value=${BASH_REMATCH[2]}
    else
        die "$conf:$lineno: KEY=値 の形ではありません: $line"
    fi
    # 前後の空白を除く
    value=${value%"${value##*[![:space:]]}"}
    value=${value#"${value%%[![:space:]]*}"}
    # 前後が同じ引用符なら外す
    if [[ $value =~ ^\"(.*)\"$ ]] || [[ $value =~ ^\'(.*)\'$ ]]; then
        value=${BASH_REMATCH[1]}
    fi
    [ -n "$value" ] || die "$conf:$lineno: $key の値が空です"
    case $value in
        *'{{'*) die "$conf:$lineno: $key の値に {{ は使えません" ;;
    esac
    set_value "$key" "$value"
done <"$conf"

# ---- 値の確認と、派生する値 ----
if app_dir=$(get_value APP_DIR); then
    while [ "${app_dir%/}" != "$app_dir" ]; do
        app_dir=${app_dir%/}
    done
    case $app_dir in
        '' | . | /* | .. | ../* | */.. | */../*)
            die "$conf: APP_DIR は、リポジトリ直下からの相対パスで、. や .. を含まないフォルダ名にしてください（例：src）: $app_dir"
            ;;
    esac
    for i in "${!keys[@]}"; do
        if [ "${keys[$i]}" = APP_DIR ]; then
            values[i]=$app_dir
        fi
    done
fi

if coverage=$(get_value COVERAGE_MIN); then
    [[ $coverage =~ ^[0-9]{1,3}$ ]] && [ "$coverage" -le 100 ] || die "$conf: COVERAGE_MIN は 0〜100 の整数にしてください: $coverage"
fi

# UAT_AREAS（admin,user）から、パスの書き方用の UAT_AREAS_OR（admin|user）を作る
if areas=$(get_value UAT_AREAS); then
    areas=${areas// /}
    set_value UAT_AREAS_OR "${areas//,/|}"
fi

# ---- 雛形の置き換え（すべて置き換えて、確認してから置く） ----
rels=()
contents=()
problems=()

while IFS= read -r -d '' file; do
    rel=${file#"$template_dir"/}
    content=
    IFS= read -r -d '' content <"$file" || true
    for i in "${!keys[@]}"; do
        pattern="{{${keys[$i]}}}"
        replacement=${values[$i]}
        content=${content//"$pattern"/"$replacement"}
    done
    left=$(printf '%s' "$content" | grep -oE '\{\{[A-Z][A-Z0-9_]*\}\}' | sort -u | tr '\n' ' ' || true)
    if [ -n "$left" ]; then
        problems+=("$rel: $left")
    fi
    rels+=("$rel")
    contents+=("$content")
done < <(find "$template_dir" -type f ! -path '*/__pycache__/*' ! -name '*.pyc' -print0 | sort -z)

[ "${#rels[@]}" -gt 0 ] || die "template/ にファイルがありません"

if [ "${#problems[@]}" -gt 0 ]; then
    echo "エラー: 置き換えできない {{KEY}} が残っています。$conf に追加してください（何も置いていません）。" >&2
    for p in "${problems[@]}"; do
        echo "  $p" >&2
    done
    exit 1
fi

# ---- 配置 ----
installed=()
skipped=0
same=0

for idx in "${!rels[@]}"; do
    rel=${rels[$idx]}
    dest=$project/$rel
    if [ -d "$dest" ]; then
        die "$dest はフォルダです（ファイルを置けません）"
    fi
    if [ -e "$dest" ] || [ -L "$dest" ]; then
        if printf '%s' "${contents[$idx]}" | cmp -s - "$dest"; then
            echo "スキップ（同じ内容）: $rel"
            same=$((same + 1))
        else
            echo "スキップ（すでにファイルがあるため、上書きしません）: $rel"
            diff -u --label "既存: $rel" --label "キット: $rel" "$dest" <(printf '%s' "${contents[$idx]}") || true
            skipped=$((skipped + 1))
        fi
        continue
    fi
    mkdir -p "$(dirname "$dest")"
    printf '%s' "${contents[$idx]}" >"$dest"
    case $rel in
        *.sh | *.py) chmod +x "$dest" ;;
    esac
    echo "配置: $rel"
    installed+=("$rel")
done

echo
echo "完了：配置 ${#installed[@]} 件、同じ内容でスキップ ${same} 件、既存のファイルがありスキップ ${skipped} 件"

# 空欄（（ここに書く））が残っている、配置したファイルを知らせる
blank=()
for rel in "${installed[@]+"${installed[@]}"}"; do
    if grep -q '（ここに書く' "$project/$rel"; then
        blank+=("$rel")
    fi
done
if [ "${#blank[@]}" -gt 0 ]; then
    echo "次の作業：次のファイルの「（ここに書く）」を、プロジェクトに合わせて埋めてください。"
    for rel in "${blank[@]}"; do
        echo "  $rel"
    done
fi
