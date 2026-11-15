"""guard-main-branch.py のテスト

保護するブランチ（BASE_BRANCH）の上で、アプリのフォルダ（APP_DIR）の編集を止める。作業ブランチ上と、アプリのフォルダの外は通す。
一時フォルダに git リポジトリを作って確かめる（テストの中での git init は可）。
"""

import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kit_helpers import git, install_kit, make_repo, run_hook  # noqa: E402

HOOK = "guard-main-branch.py"


def edit(path, key="file_path", tool="Edit"):
    return {"tool_name": tool, "tool_input": {key: path}}


class GuardMainBranchTest(unittest.TestCase):
    """既定の設定（APP_DIR=src、BASE_BRANCH=main）での判定"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = install_kit(tmp.name)
        make_repo(self.project)

    def path(self, rel):
        return os.path.join(self.project, rel)

    def run_hook(self, data, **kwargs):
        return run_hook(self.project, HOOK, data, **kwargs)

    def test_mainでアプリのフォルダの編集は止める(self):
        result = self.run_hook(edit(self.path("src/app/Models/User.php")))
        self.assertEqual(2, result.returncode)
        self.assertIn("main ブランチ上では src/ を編集できません", result.stderr)

    def test_mainで新しいファイルの作成も止める(self):
        result = self.run_hook(edit(self.path("src/app/NewClass.php"), tool="Write"))
        self.assertEqual(2, result.returncode)

    def test_mainで深い階層も止める(self):
        self.assertEqual(2, self.run_hook(edit(self.path("src/resources/views/a/b/c.blade.php"))).returncode)

    def test_NotebookEditのnotebook_pathも止める(self):
        result = self.run_hook(edit(self.path("src/x.ipynb"), key="notebook_path", tool="NotebookEdit"))
        self.assertEqual(2, result.returncode)

    def test_相対パスはcwdから解決して止める(self):
        data = {"cwd": self.project, "tool_name": "Edit", "tool_input": {"file_path": "src/app/X.php"}}
        self.assertEqual(2, self.run_hook(data).returncode)

    def test_アプリのフォルダの外は通す(self):
        for rel in ("docs/design.md", "CLAUDE.md", ".claude/rules/uat.md", "scripts/verify.sh", "README.md"):
            with self.subTest(rel=rel):
                self.assertEqual(0, self.run_hook(edit(self.path(rel))).returncode)

    def test_名前が前方一致するだけのフォルダは通す(self):
        for rel in ("srcfoo/x.php", "src2/x.php"):
            with self.subTest(rel=rel):
                self.assertEqual(0, self.run_hook(edit(self.path(rel))).returncode)

    def test_作業ブランチ上では通す(self):
        git(self.project, "switch", "-q", "-c", "feat/item-index")
        self.assertEqual(0, self.run_hook(edit(self.path("src/app/Models/User.php"))).returncode)

    def test_ファイルのパスがない入力は通す(self):
        self.assertEqual(0, self.run_hook({"tool_name": "Edit", "tool_input": {}}).returncode)
        self.assertEqual(0, self.run_hook({"tool_name": "Edit"}).returncode)

    def test_プロジェクトの外のファイルは通す(self):
        self.assertEqual(0, self.run_hook(edit("/tmp/some-other-project/src/x.php")).returncode)


class GuardMainBranchCustomConfTest(unittest.TestCase):
    """APP_DIR・BASE_BRANCH を変えた設定が hook に反映されること"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = install_kit(tmp.name, APP_DIR="backend/laravel", BASE_BRANCH="trunk")
        make_repo(self.project, branch="trunk")

    def test_設定したブランチとフォルダで止める(self):
        path = os.path.join(self.project, "backend/laravel/app/X.php")
        result = run_hook(self.project, HOOK, edit(path))
        self.assertEqual(2, result.returncode)
        self.assertIn("trunk ブランチ上では backend/laravel/ を編集できません", result.stderr)

    def test_既定のフォルダ名は対象外になる(self):
        path = os.path.join(self.project, "src/app/X.php")
        self.assertEqual(0, run_hook(self.project, HOOK, edit(path)).returncode)

    def test_mainという名前のブランチは保護しない(self):
        git(self.project, "switch", "-q", "-c", "main")
        path = os.path.join(self.project, "backend/laravel/app/X.php")
        self.assertEqual(0, run_hook(self.project, HOOK, edit(path)).returncode)


if __name__ == "__main__":
    unittest.main()
