"""install.sh のテスト

置き換え、書き漏れの検出、既存のファイルを上書きしないこと、実行権限、構文を確かめる。
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kit_helpers import KIT_ROOT, LEFTOVER, example_conf, run_install, write_conf, write_file  # noqa: E402

TEMPLATE = os.path.join(KIT_ROOT, "template")


def template_files():
    found = []
    for root, _dirs, files in os.walk(TEMPLATE):
        for name in files:
            found.append(os.path.relpath(os.path.join(root, name), TEMPLATE))
    return sorted(found)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def list_files(root):
    found = []
    for base, _dirs, files in os.walk(root):
        for name in files:
            found.append(os.path.relpath(os.path.join(base, name), root))
    return sorted(found)


class InstallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.conf = os.path.join(self.tmp, "kit.conf")
        self.project = os.path.join(self.tmp, "project")
        os.makedirs(self.project)

    def install(self, **overrides):
        write_conf(self.conf, example_conf(**overrides))
        return run_install(self.conf, self.project)

    # --- 配置と置き換え ---

    def test_雛形の全ファイルが同じ相対パスに置かれる(self):
        result = self.install()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(template_files(), list_files(self.project))
        self.assertGreaterEqual(len(template_files()), 14)

    def test_置き換えの印が残らない(self):
        self.install()
        for rel in list_files(self.project):
            with self.subTest(rel=rel):
                self.assertIsNone(LEFTOVER.search(read(os.path.join(self.project, rel))))

    def test_設定の値が入る(self):
        self.install(APP_DIR="backend", BASE_BRANCH="trunk", PHP_SERVICE="app", NODE_SERVICE="web", COVERAGE_MIN="90", E2E_DB="my_e2e")
        guard = read(os.path.join(self.project, ".claude/hooks/guard-main-branch.py"))
        self.assertIn('PROTECTED_BRANCHES = {"trunk"}', guard)
        self.assertIn('PROTECTED_DIR = "backend"', guard)
        verify = read(os.path.join(self.project, "scripts/verify.sh"))
        self.assertIn("docker compose exec -T app php artisan test --coverage --min=90", verify)
        self.assertIn("docker compose exec -T web npm run build", verify)
        ci = read(os.path.join(self.project, ".github/workflows/ci.yml"))
        self.assertIn("working-directory: backend", ci)
        self.assertIn("branches: [trunk]", ci)
        self.assertIn("--min=90", ci)
        self.assertIn("hashFiles('backend/composer.lock')", ci)
        e2e = read(os.path.join(self.project, "e2e/run.sh"))
        self.assertIn('"$database" != "my_e2e"', e2e)

    def test_GitHub_Actionsの式は置き換えの印と見なさない(self):
        self.install()
        ci = read(os.path.join(self.project, ".github/workflows/ci.yml"))
        self.assertIn("${{ hashFiles(", ci)

    def test_UAT_AREASからパス用の区切りを作る(self):
        self.install(UAT_AREAS="admin, user ,partner")
        skill = read(os.path.join(self.project, ".claude/skills/add-feature/SKILL.md"))
        self.assertIn("docs/uat/<admin|user|partner>/", skill)
        rules = read(os.path.join(self.project, ".claude/rules/uat.md"))
        self.assertIn("区分は `admin, user ,partner`", rules)

    def test_値の中の記号や空白がそのまま入る(self):
        url = "http://app.example.test:8000/a?x=1&y=2\\3"
        self.install(APP_URL=url, PHP_EXTENSIONS="bcmath, gd & zip")
        tester = read(os.path.join(self.project, ".claude/agents/uat-tester.md"))
        self.assertIn(url, tester)
        ci = read(os.path.join(self.project, ".github/workflows/ci.yml"))
        self.assertIn("extensions: bcmath, gd & zip", ci)

    def test_引用符なしの値や行末の空白も読める(self):
        with open(self.conf, "w", encoding="utf-8") as f:
            for key, value in example_conf().items():
                if key == "APP_URL":
                    f.write("# コメント\n\n   APP_URL=http://plain.example   \r\n")
                elif key == "PHP_EXTENSIONS":
                    f.write("PHP_EXTENSIONS='bcmath, gd'\n")
                else:
                    f.write(f"{key}={value}\n" if " " not in value else f'{key}="{value}"\n')
        result = run_install(self.conf, self.project)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("で http://plain.example を操作し", read(os.path.join(self.project, ".claude/agents/uat-tester.md")))

    def test_APP_DIRの末尾のスラッシュは除く(self):
        self.install(APP_DIR="backend//")
        self.assertIn('PROTECTED_DIR = "backend"', read(os.path.join(self.project, ".claude/hooks/guard-main-branch.py")))

    # --- 書き漏れ・不正な設定 ---

    def test_書き漏れがあれば何も置かずにエラーで止まる(self):
        result = self.install(NODE_VERSION=None, E2E_DB=None)
        self.assertEqual(1, result.returncode)
        self.assertIn("{{NODE_VERSION}}", result.stderr)
        self.assertIn("{{E2E_DB}}", result.stderr)
        self.assertIn("ci.yml", result.stderr)
        self.assertEqual([], list_files(self.project))

    def test_不正な設定はエラーで止まる(self):
        cases = {
            "APP_DIR=.": "APP_DIR",
            "APP_DIR=/abs/path": "APP_DIR",
            "APP_DIR=../up": "APP_DIR",
            "APP_DIR=a/../b": "APP_DIR",
            "COVERAGE_MIN=abc": "COVERAGE_MIN",
            "COVERAGE_MIN=101": "COVERAGE_MIN",
            "PHP_SERVICE=": "空",
            "PHP_SERVICE={{X}}": "{{",
            "not a setting": "KEY=値",
            "php_service=php": "KEY=値",
        }
        for line, expected in cases.items():
            with self.subTest(line=line):
                base = example_conf()
                base.pop(line.partition("=")[0], None)
                with open(self.conf, "w", encoding="utf-8") as f:
                    for key, value in base.items():
                        f.write(f'{key}="{value}"\n')
                    f.write(line + "\n")
                result = run_install(self.conf, self.project)
                self.assertNotEqual(0, result.returncode)
                self.assertIn(expected, result.stderr)
                self.assertEqual([], list_files(self.project))

    def test_同じKEYが2回あればエラー(self):
        write_conf(self.conf, example_conf())
        with open(self.conf, "a", encoding="utf-8") as f:
            f.write("APP_DIR=other\n")
        result = run_install(self.conf, self.project)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("2回", result.stderr)

    def test_引数や存在しないパスはエラー(self):
        no_args = subprocess.run(["bash", os.path.join(KIT_ROOT, "install.sh")], capture_output=True, text=True)
        self.assertEqual(2, no_args.returncode)
        write_conf(self.conf, example_conf())
        self.assertNotEqual(0, run_install(os.path.join(self.tmp, "none.conf"), self.project).returncode)
        self.assertNotEqual(0, run_install(self.conf, os.path.join(self.tmp, "no-such-dir")).returncode)

    # --- 既存のファイル ---

    def test_既存のファイルは上書きせず差分を表示してスキップする(self):
        mine = "# 自分で書いた CLAUDE.md\n"
        write_file(os.path.join(self.project, "CLAUDE.md"), mine)
        result = self.install()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(mine, read(os.path.join(self.project, "CLAUDE.md")))
        self.assertIn("スキップ（すでにファイルがあるため、上書きしません）: CLAUDE.md", result.stdout)
        self.assertIn("--- 既存: CLAUDE.md", result.stdout)
        self.assertIn("+++ キット: CLAUDE.md", result.stdout)
        self.assertIn("-# 自分で書いた CLAUDE.md", result.stdout)
        # ほかのファイルは置かれる
        self.assertTrue(os.path.exists(os.path.join(self.project, "scripts/verify.sh")))

    def test_2回目は全部スキップして内容を変えない(self):
        self.install()
        before = {rel: read(os.path.join(self.project, rel)) for rel in list_files(self.project)}
        result = self.install()
        self.assertEqual(0, result.returncode)
        self.assertEqual(len(template_files()), result.stdout.count("スキップ（同じ内容）"))
        self.assertNotIn("配置:", result.stdout)
        after = {rel: read(os.path.join(self.project, rel)) for rel in list_files(self.project)}
        self.assertEqual(before, after)

    def test_配置したあとに書き換えたファイルは差分を出してそのまま残す(self):
        self.install()
        path = os.path.join(self.project, "scripts/verify.sh")
        with open(path, "a", encoding="utf-8") as f:
            f.write("# プロジェクトで足した行\n")
        result = self.install()
        self.assertIn("スキップ（すでにファイルがあるため、上書きしません）: scripts/verify.sh", result.stdout)
        self.assertIn("-# プロジェクトで足した行", result.stdout)
        self.assertTrue(read(path).endswith("# プロジェクトで足した行\n"))

    def test_空白を含むパスでも動く(self):
        project = os.path.join(self.tmp, "my project dir")
        os.makedirs(project)
        write_conf(self.conf, example_conf())
        result = run_install(self.conf, project)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertTrue(os.path.exists(os.path.join(project, ".claude/hooks/guard-merge.py")))

    # --- 実行権限と構文 ---

    def test_shとpyに実行権限が付く(self):
        self.install()
        for rel in list_files(self.project):
            executable = os.access(os.path.join(self.project, rel), os.X_OK)
            with self.subTest(rel=rel):
                self.assertEqual(rel.endswith((".sh", ".py")), executable)

    def test_置いたファイルの構文が正しい(self):
        self.install()
        for rel in list_files(self.project):
            path = os.path.join(self.project, rel)
            with self.subTest(rel=rel):
                if rel.endswith(".sh"):
                    self.assertEqual(0, subprocess.run(["bash", "-n", path]).returncode)
                elif rel.endswith(".py"):
                    compile(read(path), path, "exec")
                elif rel.endswith(".json"):
                    json.loads(read(path))

    def test_settings_jsonにlanguageがなくhookが登録されている(self):
        self.install()
        settings = json.loads(read(os.path.join(self.project, ".claude/settings.json")))
        self.assertNotIn("language", settings)
        commands = [h["command"] for group in settings["hooks"]["PreToolUse"] for h in group["hooks"]]
        for name in ("guard-main-branch", "guard-migrations", "guard-merge", "guard-agent-commands"):
            self.assertTrue(any(name in c for c in commands), name)
        self.assertIn("Bash(*migrate:fresh*)", settings["permissions"]["ask"])
        self.assertIn("Bash(*npx*)", settings["permissions"]["ask"])


class TemplateTest(unittest.TestCase):
    def test_kit_conf_exampleが雛形の印をすべて満たす(self):
        """雛形の {{KEY}} がすべて kit.conf.example にあること（派生する UAT_AREAS_OR は除く）"""
        import re

        keys = set(example_conf())
        used = set()
        for rel in template_files():
            used |= set(re.findall(r"\{\{([A-Z][A-Z0-9_]*)\}\}", read(os.path.join(TEMPLATE, rel))))
        self.assertEqual(set(), used - keys - {"UAT_AREAS_OR"})

    def test_kit_conf_exampleの値は使われている(self):
        import re

        used = set()
        for rel in template_files():
            used |= set(re.findall(r"\{\{([A-Z][A-Z0-9_]*)\}\}", read(os.path.join(TEMPLATE, rel))))
        self.assertEqual(set(), set(example_conf()) - used)


if __name__ == "__main__":
    unittest.main()
