# -*- coding: utf-8 -*-
"""用例 md 交付前自查。AI 生成 md 后先跑它，按提示改完、再跑到「通过」，才转 xmind。

用法:
  python scripts/lint_cases.py <用例.md>

查的内容：
  - 词表读 用例习惯.md「自查词表」（路径看 config/生成用例.ini 的 habits，默认 rules/用例习惯.md；读不到用内置默认）
    普通类别全文都不许有；「[提醒]」类别只查主干、只提醒，需求本身就讲这个可保留
  - 优先级、树形符号：全文都不许有
  - 「补充场景（待挑选）」「大概率不要（仅参考）」必须是需求下最后的分支、按这个顺序，且不和主干重复
  - 列表缩进必须是 2 空格的倍数，且一次只进一层
  - 一个步骤下只能有一个结果（末端节点）：几个结果合成一个「1. 2. 3.」节点；不同场景拆成不同步骤
有「必须改」的问题时退出码为 1；只有提醒时算通过。
"""
import os
import re
import sys

import common

SUPPLEMENT = "补充场景"
UNLIKELY = "大概率不要"
WORDLIST_HEADING = "自查词表"
REMIND = "[提醒]"

DEFAULT_BANNED = {
    "含糊词": ["若有", "若支持", "按产品约定", "或等价", "有明确结果", "视情况", "等相关", "相关功能正常", "如有"],
    "待确认标记": ["⚠️", "待确认", "TODO", "TBD"],
    "实现细节": ["XSS", "富文本编辑器", "脏数据", "半截", "可观测"],
    "泛化回归": ["其他功能不受影响", "其他模块不受影响", "原有功能不受影响"],
}
DEFAULT_TRUNK_ONLY = {
    "常删类型（放大概率不要）": ["并发", "快速连点", "连续点击", "重试", "降级", "超时", "环境变量",
                     "cron", "定时补跑", "浏览器", "日志", "越权"],
}
PRIORITY_RE = re.compile(r"【\s*[Pp][0-3]\s*】")
TREE_RE = re.compile(r"[├└│┬┴┼─]")


def load_wordlists():
    """读 用例习惯.md 的「自查词表」：`- 类别：词1、词2`。返回 (全文禁用, 只查主干的提醒)。"""
    path = common.resolve(common.load_config("生成用例").get("habits")) or common.resolve("rules/用例习惯.md")
    if not os.path.exists(path):
        return DEFAULT_BANNED, DEFAULT_TRUNK_ONLY
    banned, remind, in_section = {}, {}, False
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s.startswith("#"):
                in_section = WORDLIST_HEADING in s
                continue
            m = re.match(r"^-\s*(.+?)[：:]\s*(.+)$", s) if in_section else None
            if not m:
                continue
            kind, words = m.group(1).strip(), [w.strip() for w in re.split(r"[、，,]", m.group(2)) if w.strip()]
            if kind.startswith(REMIND):
                remind[kind[len(REMIND):].strip()] = words
            else:
                banned[kind] = words
    if not banned and not remind:
        return DEFAULT_BANNED, DEFAULT_TRUNK_ONLY
    return banned, remind


def multi_results(lines):
    """同一步骤下有 2 个以上末端子节点的，返回 [(行号, 末端数, 步骤文字)]。"""
    blocks, cur = [], []
    for no, raw in enumerate(lines, 1):
        s = raw.strip()
        if not s or s.startswith("<!--"):
            continue
        if s.startswith("#"):
            blocks.append(cur)
            cur = []
            continue
        m = re.match(r"^[-*]\s+(.+)$", s)
        if m:
            raw2 = raw.replace("\t", "  ")
            cur.append((no, len(raw2) - len(raw2.lstrip(" ")), m.group(1).strip()))
    blocks.append(cur)

    res = []
    for items in blocks:
        for i, (no, ind, text) in enumerate(items):
            leaf_n = 0
            for j in range(i + 1, len(items)):
                cind = items[j][1]
                if cind <= ind:
                    break
                if cind == ind + 2:
                    is_leaf = j + 1 >= len(items) or items[j + 1][1] <= cind
                    leaf_n += is_leaf
            if leaf_n >= 2:
                res.append((no, leaf_n, text))
    return res


def lint(path):
    banned_words, trunk_only = load_wordlists()
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()

    issues = [(no, "一个步骤下有 %d 个结果，合成一个「1. 2. 3.」节点；是不同场景就拆成不同步骤" % n, t)
              for no, n, t in multi_results(lines)]
    branch = "trunk"
    req_title, req_line = None, 0
    trunk_titles, extra_items, order_bad = set(), [], False
    prev_indent = None
    rank = {"trunk": 0, "sup": 1, "unlikely": 2}

    def branch_of(title):
        if SUPPLEMENT in title:
            return "sup"
        if UNLIKELY in title:
            return "unlikely"
        return "trunk"

    def close_req():
        for ln, kind, t in extra_items:
            if t in trunk_titles:
                issues.append((ln, "%s和主干重复" % ("补充场景" if kind == "sup" else "大概率不要"), t))
        if order_bad:
            issues.append((req_line, "补充场景、大概率不要必须是需求下最后的分支，且补充场景在前", req_title))

    for no, raw in enumerate(lines, 1):
        s = raw.strip()
        if not s or s.startswith("<!--"):
            continue
        h = re.match(r"^(#{1,6})\s+(.+)$", s)
        if h:
            level, title = len(h.group(1)), h.group(2).strip()
            prev_indent = None
            if level <= 2:
                if req_title is not None:
                    close_req()
                req_title, req_line = title, no
                trunk_titles, extra_items, branch, order_bad = set(), [], "trunk", False
            elif level == 3:
                nxt = branch_of(title)
                if rank[nxt] < rank[branch] or (nxt == branch and nxt != "trunk"):
                    order_bad = True
                branch = nxt
            text = title
        else:
            m = re.match(r"^[-*]\s+(.+)$", s)
            if not m:
                continue
            text = m.group(1).strip()
            indent = len(raw.replace("\t", "  ")) - len(raw.replace("\t", "  ").lstrip(" "))
            if indent % 2:
                issues.append((no, "缩进不是 2 空格的倍数", text))
            if prev_indent is not None and indent > prev_indent + 2:
                issues.append((no, "缩进一次跳了多层", text))
            if prev_indent is None and indent > 0:
                issues.append((no, "标题下第一项不该缩进", text))
            prev_indent = indent

        if PRIORITY_RE.search(text):
            issues.append((no, "不写优先级", text))
        if TREE_RE.search(text):
            issues.append((no, "不用树形符号", text))
        for kind, words in banned_words.items():
            for w in words:
                if w in text:
                    issues.append((no, "%s「%s」" % (kind, w), text))
        if branch == "trunk" and not h:
            for kind, words in trunk_only.items():
                for w in words:
                    if w.lower() in text.lower():
                        issues.append((no, "[提醒] %s「%s」" % (kind, w), text))
        if not h:
            (trunk_titles.add(text) if branch == "trunk" else extra_items.append((no, branch, text)))

    if req_title is not None:
        close_req()
    return sorted(issues)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python lint_cases.py <用例.md>")
        sys.exit(2)
    sys.stdout.reconfigure(encoding="utf-8")
    found = lint(sys.argv[1])
    for no, kind, text in found:
        print("第 %d 行 %s：%s" % (no, kind, text))
    hard = [x for x in found if not x[1].startswith("[提醒]")]
    if hard:
        print("共 %d 处必须改，%d 处提醒" % (len(hard), len(found) - len(hard)))
        sys.exit(1)
    print("通过" + ("（%d 处提醒：需求本身就讲这个可保留，否则挪到大概率不要（仅参考））" % (len(found)) if found else ""))
    sys.exit(0)
