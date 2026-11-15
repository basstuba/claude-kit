"""guard-merge.py のテスト

保護するブランチ（BASE_BRANCH）の上で、検証済み（.git/verified-commits に記録）でないコミットの git merge を止める。
"""

import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kit_helpers import git, install_kit, make_repo, run_hook, write_file  # noqa: E402

HOOK = "guard-merge.py"


def bash(command):
    return {"tool_name": "Bash", "tool_input": {"command": command}}


class GuardMergeTest(unittest.TestCase):
    """main 上に、feat/a（先頭コミットは未検証）と feat/b を持つリポジトリ"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = install_kit(tmp.name)
        make_repo(self.project)
        self.heads = {}
        for name in ("feat/a", "feat/b"):
            git(self.project, "switch", "-q", "-c", name, "main")
            write_file(os.path.join(self.project, f"{name.split('/')[1]}.txt"))
            git(self.project, "add", "-A")
            git(self.project, "commit", "-q", "-m", name)
            self.heads[name] = git(self.project, "rev-parse", "HEAD").stdout.strip()
        git(self.project, "switch", "-q", "main")

    def verify(self, *branches):
        """branch の先頭コミットを、検証済みとして記録する（scripts/verify.sh と同じ形式）"""
        path = git(self.project, "rev-parse", "--git-path", "verified-commits").stdout.strip()
        path = os.path.join(self.project, path)
        with open(path, "a", encoding="utf-8") as f:
            for name in branches:
                f.write(self.heads[name] + "\n")

    def run_hook(self, command):
        return run_hook(self.project, HOOK, bash(command))

    def test_検証済みのコミットのマージは通す(self):
        self.verify("feat/a")
        self.assertEqual(0, self.run_hook("git merge feat/a").returncode)

    def test_記録のないコミットのマージは止める(self):
        result = self.run_hook("git merge feat/a")
        self.assertEqual(2, result.returncode)
        self.assertIn("マージ前の検証がまだです", result.stderr)
        self.assertIn(self.heads["feat/a"][:7], result.stderr)
        self.assertIn("./scripts/verify.sh", result.stderr)

    def test_別のコミットが検証済みでも止める(self):
        self.verify("feat/b")
        self.assertEqual(2, self.run_hook("git merge feat/a").returncode)

    def test_検証のあとにコミットを足したら止める(self):
        self.verify("feat/a")
        git(self.project, "switch", "-q", "feat/a")
        write_file(os.path.join(self.project, "late.txt"))
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "-m", "late")
        git(self.project, "switch", "-q", "main")
        self.assertEqual(2, self.run_hook("git merge feat/a").returncode)

    def test_オプション付きでも対象のブランチを見る(self):
        for command in (
            "git merge --no-ff feat/a",
            'git merge --no-ff feat/a -m "Merge branch feat/a"',
            'git merge -m "msg" feat/a',
            "git -C . merge feat/a",
            "git status && git merge feat/a",
            "git merge feat/a && git log",
        ):
            with self.subTest(command=command):
                self.assertEqual(2, self.run_hook(command).returncode)

    def test_複数のブランチは全部が検証済みのときだけ通す(self):
        self.verify("feat/a")
        self.assertEqual(2, self.run_hook("git merge feat/a feat/b").returncode)
        self.verify("feat/b")
        self.assertEqual(0, self.run_hook("git merge feat/a feat/b").returncode)

    def test_マージの続きと取り消しは通す(self):
        for command in ("git merge --abort", "git merge --continue", "git merge --quit"):
            with self.subTest(command=command):
                self.assertEqual(0, self.run_hook(command).returncode)

    def test_mergeでないコマンドは通す(self):
        for command in ("git status", "git commit -m 'merge feat/a'", "echo merge", "ls", ""):
            with self.subTest(command=command):
                self.assertEqual(0, self.run_hook(command).returncode)

    def test_存在しないブランチはgitのエラーに任せる(self):
        self.assertEqual(0, self.run_hook("git merge no-such-branch").returncode)

    def test_作業ブランチ上のマージは検証なしでも通す(self):
        git(self.project, "switch", "-q", "feat/b")
        self.assertEqual(0, self.run_hook("git merge feat/a").returncode)

    def test_記録のファイルがなくても止める(self):
        path = os.path.join(self.project, git(self.project, "rev-parse", "--git-path", "verified-commits").stdout.strip())
        self.assertFalse(os.path.exists(path))
        self.assertEqual(2, self.run_hook("git merge feat/a").returncode)


class GuardMergeCustomBranchTest(unittest.TestCase):
    """BASE_BRANCH を変えた設定が反映されること"""

    def test_設定したブランチだけを保護する(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = install_kit(tmp, BASE_BRANCH="trunk")
            make_repo(project, branch="trunk")
            git(project, "switch", "-q", "-c", "feat/a")
            write_file(os.path.join(project, "a.txt"))
            git(project, "add", "-A")
            git(project, "commit", "-q", "-m", "a")
            git(project, "switch", "-q", "trunk")
            self.assertEqual(2, run_hook(project, HOOK, bash("git merge feat/a")).returncode)
            # main という名前のブランチは保護の対象ではない
            git(project, "switch", "-q", "-c", "main")
            self.assertEqual(0, run_hook(project, HOOK, bash("git merge feat/a")).returncode)


if __name__ == "__main__":
    unittest.main()
