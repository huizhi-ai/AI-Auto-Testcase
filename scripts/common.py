# -*- coding: utf-8 -*-
"""脚本共用：读 config/*.ini、把相对路径解析到仓库根目录、归档上次产出。

约定：
  - 仓库根目录 = 本文件所在目录的上一级
  - 配置文件在 config/<任务名>.ini，格式 `key = value`，# 开头为注释
  - ini 里的路径可写相对路径（相对仓库根目录）或绝对路径
  - 想用别处的配置目录：设环境变量 CASEGEN_CONFIG_DIR

命令行：
  python scripts/common.py archive <任务名>   # 把该任务产出目录里的旧文件搬进 历史/日期/
"""
from __future__ import print_function

import os
import shutil
import sys
from datetime import datetime

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
CONFIG_DIR = os.environ.get("CASEGEN_CONFIG_DIR") or os.path.join(ROOT, "config")
HISTORY_NAME = "历史"

# 没写 ini 时的默认目录
DEFAULT_INPUT = {"生成用例": "input/生成用例", "转xlsx": "input/转xlsx"}
DEFAULT_OUTPUT = {"生成用例": "output/生成用例", "转xlsx": "output/转xlsx"}


def resolve(path):
    """相对路径 → 仓库根目录下的绝对路径；空值返回空字符串。"""
    path = (path or "").strip()
    if not path:
        return ""
    return path if os.path.isabs(path) else os.path.normpath(os.path.join(ROOT, path))


def load_ini(path):
    data = {}
    with open(path, "r", encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or line.startswith(";") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            data[key.strip()] = value.strip()
    return data


def load_config(task):
    """读 config/<task>.ini；找不到就返回空字典（各脚本有内置默认值）。"""
    path = os.path.join(CONFIG_DIR, task + ".ini")
    return load_ini(path) if os.path.isfile(path) else {}


def input_dir(task):
    return resolve(load_config(task).get("input_path")) or resolve(DEFAULT_INPUT[task])


def output_dir(task):
    return resolve(load_config(task).get("output_path")) or resolve(DEFAULT_OUTPUT[task])


def archive_output(task):
    """把产出目录里的旧文件（不含「历史」）搬进 历史/日期/。没有文件就什么都不做。"""
    folder = output_dir(task)
    if not os.path.isdir(folder):
        return None
    entries = [os.path.join(folder, n) for n in os.listdir(folder) if n != HISTORY_NAME]
    if not entries:
        return None
    base = os.path.join(folder, HISTORY_NAME)
    dest = os.path.join(base, datetime.now().strftime("%Y-%m-%d"))
    for fmt in ("%Y-%m-%d_%H%M", "%Y-%m-%d_%H%M%S"):
        if not os.path.exists(dest):
            break
        dest = os.path.join(base, datetime.now().strftime(fmt))
    os.makedirs(dest, exist_ok=True)
    for src in entries:
        shutil.move(src, os.path.join(dest, os.path.basename(src)))
    print("已归档上次产出: " + dest)
    return dest


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "archive" and sys.argv[2] in DEFAULT_OUTPUT:
        archive_output(sys.argv[2])
    else:
        print("用法: python scripts/common.py archive <生成用例|转xlsx>")
        sys.exit(2)
