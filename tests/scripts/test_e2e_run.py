"""e2e/run.sh のテスト

E2E 用アプリの接続先DBが E2E_DB でなければ、DBを作り直す前に止まることを、偽の docker で確かめる。
（開発用のDBを指したまま migrate:fresh すると、全データが消えるため）
"""

import os
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kit_helpers import clean_env, install_kit, make_fake_docker, read_log  # noqa: E402

# tinker の呼び出しには、環境変数 FAKE_DB の値（接続先のDB名）を出す
SCRIPT = 'case "$*" in *tinker*) printf "%s" "$FAKE_DB" ;; esac\nexit 0\n'


class E2eRunTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.bin = os.path.join(self.tmp, "bin")
        self.log = make_fake_docker(self.bin, script=SCRIPT)

    def run_e2e(self, database, *args, **conf):
        self.project = install_kit(self.tmp, **conf)
        env = clean_env(PATH=self.bin + os.pathsep + os.environ["PATH"], FAKE_DB=database)
        return subprocess.run(
            ["bash", os.path.join(self.project, "e2e/run.sh"), *args],
            capture_output=True,
            text=True,
            env=env,
            cwd=self.tmp,
        )

    def fresh_calls(self):
        return [c for c in read_log(self.log) if "migrate:fresh" in c]

    def test_接続先がE2E用のDBならDBを作り直してテストを流す(self):
        result = self.run_e2e("app_e2e")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(["compose exec -T php-e2e php artisan migrate:fresh --seed --force"], self.fresh_calls())
        self.assertTrue(any("playwright npm test" in c for c in read_log(self.log)))

    def test_接続先が違えばDBを作り直さずに止まる(self):
        result = self.run_e2e("app_dev")
        self.assertEqual(1, result.returncode)
        self.assertIn("app_e2e ではありません（app_dev）", result.stderr)
        self.assertEqual([], self.fresh_calls())
        self.assertFalse(any("npm test" in c for c in read_log(self.log)), "テストも流さない")

    def test_接続先の名前が前方一致するだけでも止まる(self):
        for database in ("app_e2e_old", "app_e2", "", "APP_E2E"):
            with self.subTest(database=database):
                result = self.run_e2e(database)
                self.assertEqual(1, result.returncode)
                self.assertEqual([], self.fresh_calls())

    def test_設定したDB名とサービス名を使う(self):
        result = self.run_e2e("shop_test", E2E_DB="shop_test", E2E_SERVICE="php-test", E2E_PROFILE="ci", E2E_WEB_SERVICE="web-test", E2E_PLAYWRIGHT_SERVICE="pw")
        self.assertEqual(0, result.returncode, result.stderr)
        calls = read_log(self.log)
        self.assertIn("compose --profile ci up -d php-test web-test", calls)
        self.assertEqual(["compose exec -T php-test php artisan migrate:fresh --seed --force"], self.fresh_calls())
        self.assertTrue(any(c.startswith("compose --profile ci run --rm pw npm test") for c in calls))

    def test_引数はplaywrightにそのまま渡す(self):
        self.run_e2e("app_e2e", "tests/auth.spec.ts", "-g", "E-1")
        self.assertTrue(any(c.endswith("npm test -- tests/auth.spec.ts -g E-1") for c in read_log(self.log)))


if __name__ == "__main__":
    unittest.main()
