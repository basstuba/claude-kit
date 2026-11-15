"""テストの共通の部品（キットの設定の読み込み、install.sh の実行、hook の実行、一時の git リポジトリ、偽の docker）

テストは次の流れで進める。
1. 一時フォルダに install.sh でテスト用の設定を入れて、雛形を配置する。
2. 配置された hook やスクリプトを、subprocess で実行する。
3. 終了コード（0＝通す、2＝止める）や、実行の記録を確かめる。
一時フォルダの後片付けは tempfile.TemporaryDirectory に任せる。
"""

import json
import os
import re
import shutil
import stat
import subprocess
import sys

sys.dont_write_bytecode = True

KIT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALL_SH = os.path.join(KIT_ROOT, "install.sh")
CONF_EXAMPLE = os.path.join(KIT_ROOT, "kit.conf.example")


def read_conf(path):
    """KEY=値 の形の設定ファイルを辞書にする（install.sh と同じく、前後の引用符を外す）"""
    conf = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, _, value = line.partition("=")
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            conf[key] = value
    return conf


def write_conf(path, conf):
    """辞書を設定ファイルに書く（値はすべて引用符で囲む）"""
    with open(path, "w", encoding="utf-8") as f:
        for key, value in conf.items():
            f.write(f'{key}="{value}"\n')


def example_conf(**overrides):
    """kit.conf.example の値に、overrides を上書きした辞書。値に None を渡したキーは除く"""
    conf = read_conf(CONF_EXAMPLE)
    conf.update(overrides)
    return {k: v for k, v in conf.items() if v is not None}


def clean_env(**extra):
    """テストを動かす環境の変数（開発中のセッションの値を引き継がない）"""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "GIT_"))}
    env.update(
        {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
        }
    )
    env.update(extra)
    return env


def run_install(conf_path, project):
    """install.sh を実行する。CompletedProcess を返す"""
    return subprocess.run(
        ["bash", INSTALL_SH, conf_path, project],
        capture_output=True,
        text=True,
        env=clean_env(),
    )


def install_kit(workdir, **overrides):
    """workdir の中に、設定ファイルと空のプロジェクトを作り、install.sh で雛形を配置する。プロジェクトのパスを返す"""
    project = os.path.join(workdir, "project")
    os.makedirs(project, exist_ok=True)
    conf_path = os.path.join(workdir, "kit.conf")
    write_conf(conf_path, example_conf(**overrides))
    result = run_install(conf_path, project)
    if result.returncode != 0:
        raise RuntimeError(f"install.sh が失敗した:\n{result.stdout}\n{result.stderr}")
    return project


def git(project, *args, check=True):
    """プロジェクトで git を実行する（設定は隔離する）"""
    result = subprocess.run(["git", "-C", project, *args], capture_output=True, text=True, env=clean_env())
    if check and result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} が失敗した: {result.stderr}")
    return result


def make_repo(project, branch="main"):
    """プロジェクトを git リポジトリにして、いまあるファイルを最初のコミットにする"""
    git(project, "init", "-q", "-b", branch)
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "initial")


def write_file(path, text="x\n"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def hook_path(project, name):
    return os.path.join(project, ".claude", "hooks", name)


def run_hook(project, name, payload, path_dirs=None, only_path_dirs=False, extra_env=None):
    """配置された hook に JSON を標準入力で渡して実行する。CompletedProcess を返す

    path_dirs：PATH の先頭に足すフォルダ（偽の docker を置く）
    only_path_dirs：True なら PATH をそのフォルダだけにする
    """
    env = clean_env(CLAUDE_PROJECT_DIR=project)
    if path_dirs:
        dirs = list(path_dirs)
        env["PATH"] = os.pathsep.join(dirs) if only_path_dirs else os.pathsep.join(dirs + [env.get("PATH", "")])
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, hook_path(project, name)],
        input=json.dumps(payload) if not isinstance(payload, str) else payload,
        capture_output=True,
        text=True,
        env=env,
        cwd=project,
    )


def make_fake_docker(bin_dir, stdout="", exit_code=0, log_name="docker.log", script=None):
    """bin_dir に偽の docker を作る。呼ばれた引数は bin_dir/<log_name> に1行ずつ記録する

    script を渡さなければ、stdout を出して exit_code で終わる。
    """
    os.makedirs(bin_dir, exist_ok=True)
    log = os.path.join(bin_dir, log_name)
    out = os.path.join(bin_dir, "docker.out")
    with open(out, "w", encoding="utf-8") as f:
        f.write(stdout)
    body = script or f'cat "{out}"\nexit {exit_code}\n'
    path = os.path.join(bin_dir, "docker")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f'#!/bin/sh\necho "$*" >> "{log}"\n{body}')
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return log


def read_log(log):
    if not os.path.exists(log):
        return []
    with open(log, encoding="utf-8") as f:
        return [line.rstrip("\n") for line in f]


def bin_with_git_only(bin_dir):
    """git だけを置いた bin_dir を作る（docker がない環境の再現用）"""
    os.makedirs(bin_dir, exist_ok=True)
    os.symlink(shutil.which("git"), os.path.join(bin_dir, "git"))
    return bin_dir


LEFTOVER = re.compile(r"\{\{[A-Z][A-Z0-9_]*\}\}")
