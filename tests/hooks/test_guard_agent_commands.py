"""guard-agent-commands.py のテスト

サブエージェント（標準入力の JSON に agent_id がある）の Bash のコマンドを、表の（コマンド, 期待）で確かめる。
期待は終了コード：0＝通す、2＝止める。メインセッション（agent_id なし）は何でも通す。
"""

import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kit_helpers import install_kit, run_hook  # noqa: E402

HOOK = "guard-agent-commands.py"
BLOCK = 2
ALLOW = 0

# 止めるもの
BLOCKED = [
    # git の書き込み
    "git commit -m x",
    'git commit -am "メッセージ"',
    "git push",
    "git push origin main",
    "git push --force",
    "git add .",
    "git add -A",
    "git reset --hard",
    "git reset HEAD~1",
    "git checkout main",
    "git checkout -b feat/x",
    "git switch -c feat/x",
    "git merge feat/x",
    "git rebase main",
    "git stash",
    "git mv a b",
    "git rm a",
    "git clean -fd",
    "git branch -D x",
    "git branch newbranch",
    "git tag v1",
    "git restore .",
    "git cherry-pick abc",
    "git config user.name x",
    "git apply x.patch",
    "git -C /tmp commit -m x",
    "git -c core.pager=cat push",
    "git status && git commit -m x",
    "git diff | git apply",
    "git status; git add .",
    "git status\ngit commit -m x",
    # gh は読み取りも含めて不可
    "gh pr list",
    "gh pr create --title x",
    "gh api repos/x/y",
    "gh --version",
    # 削除
    "rm -rf x",
    "rm -r x",
    "rm -fr x",
    "rm -R x",
    "rm -f x",
    "rm --recursive x",
    "rm --force x",
    "sudo rm -rf x",
    "echo x | xargs rm -rf",
    "find . -delete",
    "find . -name '*.log' -exec rm {} ;",
    "truncate -s 0 x",
    "shred x",
    "dd if=/dev/zero of=x",
    # docker・DB の破壊
    "docker compose down -v",
    "docker compose down --volumes",
    "docker-compose down -v",
    "docker compose rm -v",
    "docker volume rm x",
    "docker volume prune",
    "docker system prune",
    "docker compose exec php php artisan migrate:fresh",
    "docker compose exec -T php php artisan migrate:fresh --seed",
    "docker compose exec php php artisan migrate:reset",
    "docker compose exec php php artisan migrate:rollback",
    "docker compose exec php php artisan db:wipe",
    "php artisan migrate:fresh",
    "docker compose exec php git commit -m x",
    "docker compose exec mysql mysql -uroot -e 'DROP DATABASE x'",
    'mysql -e "DROP TABLE users"',
    'mysql -e "truncate table users"',
    # 別のシェル・入れ子・間接実行
    'bash -c "git commit -m x"',
    "sh -c 'git push'",
    'bash -lc "git add ."',
    "$(git push)",
    "echo $(git push)",
    "echo `git push`",
    'echo "$(git commit -m x)"',
    'eval "git push"',
    "env GIT_X=1 git push",
    "timeout 10 git commit -m x",
    "nohup git push",
    "bash <<EOF\ngit commit -m x\nEOF",
    "$CMD git push",
    'echo "閉じていない; git push',
    # npx など
    "npx playwright test",
    "bunx x",
    "npm exec foo",
    "pnpm dlx x",
    "docker compose exec node npx playwright test",
    # tinker の中でDBを壊す
    "docker compose exec php php artisan tinker --execute 'Schema::drop(\"users\");'",
    "docker compose exec php php artisan tinker --execute 'Schema::dropIfExists(\"users\");'",
    "docker compose exec php php artisan tinker --execute 'Schema::dropAllTables();'",
    "docker compose exec php php artisan tinker --execute 'DB::table(\"users\")->truncate();'",
    "docker compose exec php php artisan tinker --execute 'DB::statement(\"DROP TABLE users\");'",
    "docker compose exec -T php php artisan tinker <<'EOF'\nSchema::drop('users');\nEOF",
    "php artisan tinker --execute 'Schema::drop(\"users\")'",
    "php -r 'Schema::drop(\"users\");'",
]

# 通すもの
ALLOWED = [
    # git の読み取り
    "git status",
    "git status --short",
    "git diff",
    "git diff --stat HEAD~1",
    "git log",
    "git log --oneline -5",
    'git log --grep="git commit"',
    "git show HEAD",
    "git blame x.php",
    "git grep foo",
    "git ls-files",
    "git rev-parse HEAD",
    "git branch",
    "git branch --show-current",
    "git branch --list",
    "git branch -a",
    "git -C /tmp status",
    "git status && git diff",
    "git log | head -5",
    "git --version",
    # 引用符の中は、実行されるコマンドではない
    'echo "git add"',
    "echo 'git push'",
    'echo "rm -rf x"',
    'grep "git commit" docs/x.md',
    "cat <<'EOF'\nhello git push\nEOF",
    "ls # git push",
    # アプリの通常のコマンド
    "docker compose exec php php artisan test",
    "docker compose exec -T php php artisan test --coverage --min=80",
    "docker compose exec php php artisan migrate",
    "docker compose exec php php artisan migrate:status",
    "docker compose exec php php artisan route:list --name=x",
    "docker compose exec php php artisan tinker --execute 'echo 1;'",
    "docker compose exec php php artisan tinker --execute 'User::count();'",
    "docker compose exec -T php ./vendor/bin/pint",
    "docker compose exec php composer install",
    "docker compose exec node npm run build",
    "docker compose ps",
    "docker compose up -d",
    "docker compose down",
    "docker compose logs php",
    'mysql -e "SELECT 1"',
    "php artisan test",
    "npm run build",
    "npm ci",
    "npm test",
    # 一般のコマンド
    "ls -la",
    "pwd",
    "rm x.log",
    "mkdir -p x/y",
    "cp a b",
    "mv a b",
    "cat docs/x.md",
    "sed -n 1,10p x",
    "find . -name '*.php'",
    "find . -name x -print",
    'python3 -c "print(1)"',
    "curl -s http://localhost",
    "ls && echo done",
    "echo hi | grep h",
    "",
]


def payload(command, agent_id="agent-1"):
    data = {"tool_name": "Bash", "tool_input": {"command": command}}
    if agent_id is not None:
        data["agent_id"] = agent_id
    return data


class GuardAgentCommandsTest(unittest.TestCase):
    """サブエージェントの Bash のコマンドの判定"""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.project = install_kit(tmp.name)

    def run_hook(self, data):
        return run_hook(self.project, HOOK, data)

    def test_止めるコマンド(self):
        for command in BLOCKED:
            with self.subTest(command=command):
                result = self.run_hook(payload(command))
                self.assertEqual(BLOCK, result.returncode, f"通ってしまった: {command!r}")
                self.assertIn("サブエージェントには許可していない操作", result.stderr)

    def test_通すコマンド(self):
        for command in ALLOWED:
            with self.subTest(command=command):
                result = self.run_hook(payload(command))
                self.assertEqual(ALLOW, result.returncode, f"止まってしまった: {command!r}\n{result.stderr}")

    def test_メインセッションは何でも通す(self):
        # agent_id がない・空のときはメインセッション
        for command in BLOCKED:
            for agent_id in (None, ""):
                with self.subTest(command=command, agent_id=agent_id):
                    result = self.run_hook(payload(command, agent_id=agent_id))
                    self.assertEqual(ALLOW, result.returncode)

    def test_止めるときは理由とメインセッションへの報告を促す(self):
        result = self.run_hook(payload("git commit -m x"))
        self.assertEqual(BLOCK, result.returncode)
        self.assertIn("git commit", result.stderr)
        self.assertIn("メインセッションに報告", result.stderr)

    def test_壊れた入力は判定しない(self):
        for raw in ("", "not json", "[]", "null", '{"agent_id": "a"}', '{"agent_id": "a", "tool_input": "x"}'):
            with self.subTest(raw=raw):
                result = self.run_hook(raw)
                self.assertEqual(ALLOW, result.returncode)

    def test_Bash以外のツール入力でcommandがなければ通す(self):
        data = {"agent_id": "a", "tool_name": "Read", "tool_input": {"file_path": "x"}}
        self.assertEqual(ALLOW, self.run_hook(data).returncode)

    def test_深い入れ子でもエラーで落ちない(self):
        command = "git status"
        for _ in range(10):
            command = f'bash -c "{command.replace(chr(34), chr(92) + chr(34))}"'
        # 深さの上限を超えて止めるか、中身まで判定して通すかのどちらでもよい。例外で落ちないことを確かめる
        result = self.run_hook(payload(command))
        self.assertIn(result.returncode, (ALLOW, BLOCK))
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
