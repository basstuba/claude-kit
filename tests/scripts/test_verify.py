"""scripts/verify.sh のテスト

偽の docker（呼ばれた引数を記録して、決めた条件で失敗する）で、検証が通ったときだけ
コミットを .git/verified-commits に記録すること、記録したコミットを guard-merge.py が通すことを確かめる。
"""

import os
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kit_helpers import clean_env, git, install_kit, make_fake_docker, make_repo, read_log, run_hook, write_file  # noqa: E402

# 引数に FAIL_ON の語を含む docker の呼び出しだけ失敗する偽の docker
FAIL_SCRIPT = 'case "$*" in *"$FAKE_FAIL_ON"*) [ -n "$FAKE_FAIL_ON" ] && exit 1 ;; esac\nexit 0\n'


class VerifyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.bin = os.path.join(self.tmp, "bin")
        self.log = make_fake_docker(self.bin, script=FAIL_SCRIPT)

    def setup_project(self, **overrides):
        self.project = install_kit(self.tmp, **overrides)
        make_repo(self.project)
        git(self.project, "switch", "-q", "-c", "feat/a")
        write_file(os.path.join(self.project, "a.txt"))
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "-m", "a")
        self.head = git(self.project, "rev-parse", "HEAD").stdout.strip()

    def verify(self, fail_on=""):
        env = clean_env(PATH=self.bin + os.pathsep + os.environ["PATH"], FAKE_FAIL_ON=fail_on)
        return subprocess.run(
            ["bash", os.path.join(self.project, "scripts/verify.sh")],
            capture_output=True,
            text=True,
            env=env,
            cwd=self.tmp,  # どこから呼んでも、リポジトリ直下に移動して動くこと
        )

    def recorded(self):
        path = os.path.join(self.project, ".git", "verified-commits")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return [line.strip() for line in f if line.strip()]

    def test_すべて通ればコミットを記録する(self):
        self.setup_project()
        result = self.verify()
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual([self.head], self.recorded())
        self.assertIn("検証済みとして記録しました", result.stdout)

    def test_設定したサービス名とカバレッジの下限で実行する(self):
        self.setup_project(PHP_SERVICE="app", NODE_SERVICE="web", COVERAGE_MIN="90")
        self.assertEqual(0, self.verify().returncode)
        calls = read_log(self.log)
        self.assertIn("compose exec -T app php artisan test --coverage --min=90", calls)
        self.assertIn("compose exec -T web npm run build", calls)
        self.assertIn("compose exec -T web npm audit", calls)
        self.assertFalse([c for c in calls if "exec -T php " in c], "既定のサービス名が残っていない")

    def test_どの項目が失敗しても記録しない(self):
        self.setup_project()
        for item in ("composer validate", "pint --test", "phpstan analyse", "artisan test", "composer audit", "route:cache", "view:cache", "npm run build", "npm audit"):
            with self.subTest(item=item):
                result = self.verify(fail_on=item)
                self.assertNotEqual(0, result.returncode)
                self.assertEqual([], self.recorded())

    def test_失敗してもルートとBladeのキャッシュは消す(self):
        self.setup_project()
        self.verify(fail_on="view:cache")
        calls = read_log(self.log)
        self.assertTrue(any("route:clear" in c for c in calls))
        self.assertTrue(any("view:clear" in c for c in calls))

    def test_未コミットの変更があれば止める(self):
        self.setup_project()
        write_file(os.path.join(self.project, "dirty.txt"))
        result = self.verify()
        self.assertEqual(1, result.returncode)
        self.assertIn("未コミットの変更があります", result.stderr)
        self.assertEqual([], self.recorded())
        self.assertEqual([], read_log(self.log), "検証の項目は1つも実行しない")

    def test_記録したコミットはguard_mergeが通す(self):
        self.setup_project()
        payload = {"tool_name": "Bash", "tool_input": {"command": "git merge feat/a"}}
        git(self.project, "switch", "-q", "main")
        self.assertEqual(2, run_hook(self.project, "guard-merge.py", payload).returncode, "検証前は止まる")
        git(self.project, "switch", "-q", "feat/a")
        self.assertEqual(0, self.verify().returncode)
        git(self.project, "switch", "-q", "main")
        self.assertEqual(0, run_hook(self.project, "guard-merge.py", payload).returncode, "検証後は通る")

    def test_検証後にコミットを足すとguard_mergeが止める(self):
        self.setup_project()
        self.assertEqual(0, self.verify().returncode)
        write_file(os.path.join(self.project, "b.txt"))
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "-m", "b")
        git(self.project, "switch", "-q", "main")
        payload = {"tool_name": "Bash", "tool_input": {"command": "git merge feat/a"}}
        self.assertEqual(2, run_hook(self.project, "guard-merge.py", payload).returncode)


if __name__ == "__main__":
    unittest.main()
