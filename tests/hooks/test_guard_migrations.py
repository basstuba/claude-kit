"""guard-migrations.py のテスト

既存のマイグレーションの書き換えを止める。
- BASE_BRANCH にコミット済み：止める
- DBに適用済み（migrate:status が Ran）：止める
- 適用状況を確認できない：止める
- 存在しないファイルの作成・未適用のファイルの編集：通す
docker を呼ぶ分岐は、PATH の先頭に置いた偽の docker（migrate:status の出力を差し替える）で確かめる。
"""

import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kit_helpers import bin_with_git_only, git, install_kit, make_fake_docker, make_repo, read_log, run_hook, write_file  # noqa: E402

HOOK = "guard-migrations.py"
MIGRATION = "2025_01_01_000000_create_items_table"
OTHER = "2025_01_02_000000_add_price_to_items_table"

STATUS_RAN = f"""
  Migration name .................................................... Batch / Status
  {MIGRATION} ................................................... [1] Ran
  {OTHER} ................................................. Pending
"""
STATUS_PENDING = f"""
  Migration name .................................................... Batch / Status
  {MIGRATION} ................................................... Pending
  {OTHER} ................................................. Pending
"""


def edit(path, tool="Edit"):
    return {"tool_name": tool, "tool_input": {"file_path": path}}


class GuardMigrationsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.project = install_kit(self.tmp)
        self.bin = os.path.join(self.tmp, "bin")
        self.migrations = os.path.join(self.project, "src/database/migrations")
        make_repo(self.project)

    def migration_path(self, name=MIGRATION):
        return os.path.join(self.migrations, f"{name}.php")

    def commit_on_main(self, name=MIGRATION):
        write_file(self.migration_path(name), "<?php\n")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "-m", name)

    def create_on_branch_only(self, name=MIGRATION):
        """main にはないファイル（作業ブランチで作った、まだコミットしていないマイグレーション）"""
        write_file(self.migration_path(name), "<?php\n")

    def run_hook(self, name=MIGRATION, **kwargs):
        return run_hook(self.project, HOOK, edit(self.migration_path(name)), **kwargs)

    # --- docker を呼ばない分岐 ---

    def test_まだ存在しないファイルの作成は通す(self):
        log = make_fake_docker(self.bin, exit_code=1)
        result = self.run_hook(path_dirs=[self.bin])
        self.assertEqual(0, result.returncode)
        self.assertEqual([], read_log(log), "docker は呼ばない")

    def test_mainにコミット済みのマイグレーションは止める(self):
        self.commit_on_main()
        log = make_fake_docker(self.bin, stdout=STATUS_PENDING)
        result = self.run_hook(path_dirs=[self.bin])
        self.assertEqual(2, result.returncode)
        self.assertIn(f"{MIGRATION}.php は main にコミット済みのマイグレーションのため書き換えできません", result.stderr)
        self.assertIn("修正用のマイグレーション", result.stderr)
        self.assertEqual([], read_log(log), "コミット済みなら docker は呼ばない")

    def test_作業ブランチ上でもmainにコミット済みなら止める(self):
        self.commit_on_main()
        git(self.project, "switch", "-q", "-c", "feat/x")
        make_fake_docker(self.bin, stdout=STATUS_PENDING)
        self.assertEqual(2, self.run_hook(path_dirs=[self.bin]).returncode)

    def test_マイグレーション以外のファイルは通す(self):
        log = make_fake_docker(self.bin, exit_code=1)
        for rel in ("src/app/Models/Item.php", "src/database/seeders/DatabaseSeeder.php", "docs/a.md", "src/database/migrations/note.txt"):
            with self.subTest(rel=rel):
                path = os.path.join(self.project, rel)
                write_file(path)
                result = run_hook(self.project, HOOK, edit(path), path_dirs=[self.bin])
                self.assertEqual(0, result.returncode)
        self.assertEqual([], read_log(log))

    def test_マイグレーションのフォルダの下のフォルダは対象外(self):
        path = os.path.join(self.migrations, "sub", f"{MIGRATION}.php")
        write_file(path)
        self.assertEqual(0, run_hook(self.project, HOOK, edit(path)).returncode)

    def test_ファイルのパスがない入力は通す(self):
        self.assertEqual(0, run_hook(self.project, HOOK, {"tool_name": "Edit", "tool_input": {}}).returncode)

    # --- docker（migrate:status）を呼ぶ分岐 ---

    def test_適用済みのマイグレーションは止める(self):
        self.create_on_branch_only()
        log = make_fake_docker(self.bin, stdout=STATUS_RAN)
        result = self.run_hook(path_dirs=[self.bin])
        self.assertEqual(2, result.returncode)
        self.assertIn(f"{MIGRATION}.php はDBに適用済みのマイグレーションのため書き換えできません", result.stderr)
        self.assertEqual(1, len(read_log(log)))

    def test_未適用のマイグレーションは通す(self):
        self.create_on_branch_only()
        make_fake_docker(self.bin, stdout=STATUS_PENDING)
        self.assertEqual(0, self.run_hook(path_dirs=[self.bin]).returncode)

    def test_適用済みの別のマイグレーションがあっても自分が未適用なら通す(self):
        self.create_on_branch_only(OTHER)
        make_fake_docker(self.bin, stdout=STATUS_RAN)
        self.assertEqual(0, self.run_hook(OTHER, path_dirs=[self.bin]).returncode)

    def test_名前が前方一致するだけのマイグレーションは適用済みと見なさない(self):
        # create_items_table が Ran でも、create_items_table_v2 は別のファイル
        name = MIGRATION + "_v2"
        self.create_on_branch_only(name)
        make_fake_docker(self.bin, stdout=STATUS_RAN)
        self.assertEqual(0, self.run_hook(name, path_dirs=[self.bin]).returncode)

    def test_migrationsテーブルがまだなければ通す(self):
        self.create_on_branch_only()
        make_fake_docker(self.bin, stdout="   INFO  Migration table not found.\n", exit_code=1)
        self.assertEqual(0, self.run_hook(path_dirs=[self.bin]).returncode)

    def test_dockerが失敗したら安全のため止める(self):
        self.create_on_branch_only()
        make_fake_docker(self.bin, stdout="Error response from daemon\n", exit_code=1)
        result = self.run_hook(path_dirs=[self.bin])
        self.assertEqual(2, result.returncode)
        self.assertIn("適用状況を確認できなかった", result.stderr)

    def test_dockerがなければ安全のため止める(self):
        self.create_on_branch_only()
        only_git = bin_with_git_only(os.path.join(self.tmp, "git-only"))
        result = self.run_hook(path_dirs=[only_git], only_path_dirs=True)
        self.assertEqual(2, result.returncode)
        self.assertIn("適用状況を確認できなかった", result.stderr)

    def test_docker_compose_execでPHPのサービスのmigrate_statusを呼ぶ(self):
        self.create_on_branch_only()
        log = make_fake_docker(self.bin, stdout=STATUS_PENDING)
        self.run_hook(path_dirs=[self.bin])
        self.assertEqual(["compose exec -T php php artisan migrate:status"], read_log(log))


class GuardMigrationsCustomConfTest(unittest.TestCase):
    """APP_DIR・BASE_BRANCH・PHP_SERVICE を変えた設定が反映されること"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.project = install_kit(self.tmp, APP_DIR="backend", BASE_BRANCH="trunk", PHP_SERVICE="app")
        make_repo(self.project, branch="trunk")
        self.bin = os.path.join(self.tmp, "bin")

    def test_設定したブランチのコミット済みを止める(self):
        path = os.path.join(self.project, "backend/database/migrations", f"{MIGRATION}.php")
        write_file(path, "<?php\n")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "-m", "m")
        result = run_hook(self.project, HOOK, edit(path))
        self.assertEqual(2, result.returncode)
        self.assertIn("trunk にコミット済み", result.stderr)

    def test_設定したサービス名でdockerを呼ぶ(self):
        path = os.path.join(self.project, "backend/database/migrations", f"{MIGRATION}.php")
        write_file(path, "<?php\n")
        log = make_fake_docker(self.bin, stdout=STATUS_RAN)
        result = run_hook(self.project, HOOK, edit(path), path_dirs=[self.bin])
        self.assertEqual(2, result.returncode)
        self.assertEqual(["compose exec -T app php artisan migrate:status"], read_log(log))

    def test_既定のフォルダ名のマイグレーションは対象外(self):
        path = os.path.join(self.project, "src/database/migrations", f"{MIGRATION}.php")
        write_file(path, "<?php\n")
        make_fake_docker(self.bin, stdout=STATUS_RAN)
        self.assertEqual(0, run_hook(self.project, HOOK, edit(path), path_dirs=[self.bin]).returncode)


if __name__ == "__main__":
    unittest.main()
