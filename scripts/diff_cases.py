# -*- coding: utf-8 -*-
"""对比 AI 初稿 xmind 与用户定稿 xmind，输出差异报告到 learn/待消化/。

用法:
  python scripts/diff_cases.py <定稿.xmind> [初稿.xmind] [--out 报告.md]   出报告
  python scripts/diff_cases.py --confirm <报告.md>   用户核对完（删掉需求变更的行）后：重算保留率
  python scripts/diff_cases.py --finish <报告.md>    学完后：记为已学，挪到已消化

不传初稿时，在「生成用例」的产出目录（output/生成用例，含历史）里按「需求重合度」找：
定稿里能对上的需求（编号 → 去编号标题 → 标题相似）最多的那份初稿；
并列时优先文件名里项目 + 日期一致的，再取最新的。一条都对不上就不出报告。
忽略：优先级 / 红标等标记；定稿里整条新增的需求（用户自己手写的小需求）。
不传 --out 时：报告写到 待消化/<定稿名>.md，同一份定稿只留最新一份（用户已删的行沿用）；
保留率.md 同一份定稿只留一行；核对记录写到 learn/核对记录/<定稿名>.json。
目录都可在 config/生成用例.ini 里改（learn_pending / learn_done / learn_records）。
"""
import difflib
import hashlib
import json
import os
import re
import sys
import zipfile
from datetime import datetime

import common

TASK = "生成用例"
THIS_DIR = os.path.dirname(os.path.abspath(__file__))
REQ_ID_RE = re.compile(r"[A-Za-z]+-\d+")
SUPPLEMENT = "补充场景"
UNLIKELY = "大概率不要"
EXTRA_LABEL = {"sup": "补充场景（待挑选）", "unlikely": "大概率不要（仅参考）"}
RENAME_RATIO = 0.5


def pending_dir():
    return common.resolve(common.load_config(TASK).get("learn_pending")) or common.resolve("learn/待消化")


def trend_path():
    return os.path.join(os.path.dirname(pending_dir()), "保留率.md")


def load_root(path):
    with zipfile.ZipFile(path) as z:
        content = json.loads(z.read("content.json").decode("utf-8"))
    return content[0]["rootTopic"]


def norm(text):
    text = re.sub(r"【\s*[Pp][0-3]\s*】", "", text or "")
    return re.sub(r"\s+", " ", text).strip()


def kids(node):
    return (node.get("children") or {}).get("attached") or []


def _date_match(name):
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", name)
    if not m:
        m = re.search(r"(?<!\d)(\d{4})(\d{2})(\d{2})(?!\d)", name)
    return m


def parse_name(path):
    """文件名 → (项目, YYYY-MM-DD)。兼容 2026-10-08 / 2026-9-7 / 20260921 / 迭代20260907-0913。"""
    base = os.path.splitext(os.path.basename(path))[0]
    base = re.sub(r"_testcase$", "", base, flags=re.I)
    m = _date_match(base)
    if not m:
        return None, None
    y, mo, d = (int(x) for x in m.groups())
    project = base[: m.start()]
    project = project.replace("迭代", "")
    project = re.sub(r"[\s·\-_—]+", "", project).lower()
    return project, "%04d-%02d-%02d" % (y, mo, d)


def _md5(path):
    with open(path, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


def req_id(title):
    m = REQ_ID_RE.search(title or "")
    return m.group(0).upper() if m else None


def req_title(title):
    t = REQ_ID_RE.sub("", norm(title))
    t = re.sub(r"^需求\s*\d+\s*[:：、.]?\s*", "", t.strip())
    return re.sub(r"[\s，,。.：:（）()]+", "", t).lower()


def match_reqs(d_root, f_root):
    """初稿需求 ↔ 定稿需求：编号相同 → 去编号后标题相同 → 标题相似度 ≥ 0.7。返回 (配对列表, 定稿独有)。"""
    d_list, f_left = list(kids(d_root)), list(kids(f_root))
    pairs = {}
    for rule in ("id", "title", "fuzzy"):
        for i, d in enumerate(d_list):
            if i in pairs:
                continue
            dt = d.get("title")
            best, best_r = None, 0.7
            for f in f_left:
                ft = f.get("title")
                if rule == "id":
                    ok = req_id(dt) and req_id(dt) == req_id(ft)
                elif rule == "title":
                    ok = req_title(dt) == req_title(ft)
                else:
                    r = difflib.SequenceMatcher(None, req_title(dt), req_title(ft)).ratio()
                    ok = r >= best_r
                    if ok:
                        best, best_r = f, r
                    continue
                if ok:
                    best = f
                    break
            if best is not None:
                pairs[i] = best
                f_left.remove(best)
    return [(d, pairs.get(i)) for i, d in enumerate(d_list)], f_left


def find_draft(final_path):
    f_root = load_root(final_path)
    f_name = parse_name(final_path)
    found = {}
    for dp, _, fns in os.walk(common.output_dir(TASK)):
        for fn in fns:
            if fn.lower().endswith(".xmind"):
                p = os.path.join(dp, fn)
                found.setdefault(_md5(p), p)

    best = []
    for p in found.values():
        try:
            hit = sum(1 for _, f in match_reqs(load_root(p), f_root)[0] if f is not None)
        except Exception:
            continue
        if hit:
            best.append((hit, parse_name(p) == f_name and f_name[0] is not None, os.path.getmtime(p), p))
    if not best:
        print("[提示] 没找到需求能对上的 AI 初稿，跳过差异报告: " + os.path.basename(final_path))
        return None
    best.sort(reverse=True)
    return best[0][3]


def collect(node, prefix, out):
    """按 DFS 顺序收集 (路径, 节点)。路径不含需求节点本身。"""
    for c in kids(node):
        path = prefix + (norm(c.get("title")),)
        out.append((path, c))
        collect(c, path, out)


def leaves(node, prefix=()):
    res = []
    for c in kids(node):
        path = prefix + (norm(c.get("title")),)
        if kids(c):
            res.extend(leaves(c, path))
        else:
            res.append(path)
    return res


def top_most(paths_in_order, diff):
    res = []
    for p, n in paths_in_order:
        if p in diff and not any(p[:i] in diff for i in range(1, len(p))):
            res.append((p, n))
    return res


def outline(node, depth=0):
    lines = ["  " * depth + "- " + norm(node.get("title"))]
    for c in kids(node):
        lines.extend(outline(c, depth + 1))
    return lines


def signature(node):
    return tuple(outline(node))


def count_nodes(node):
    return sum(1 + count_nodes(c) for c in kids(node))


def branch_kind(node):
    t = norm(node.get("title"))
    if SUPPLEMENT in t:
        return "sup"
    if UNLIKELY in t:
        return "unlikely"
    return "trunk"


def split_supplement(req):
    """返回 (主体, {"sup": [分支节点], "unlikely": [分支节点]})。"""
    trunk = {"children": {"attached": [c for c in kids(req) if branch_kind(c) == "trunk"]}}
    extra = {"sup": [], "unlikely": []}
    for c in kids(req):
        k = branch_kind(c)
        if k != "trunk":
            extra[k].append(c)
    return trunk, extra


def _extra_fate(branches, f_trunk_titles, f_extra_titles):
    """附加分支每条的去向：挪进主体 / 留在附加分支 / 删。"""
    items = [c for b in branches for c in kids(b)]
    fate = {"promoted": [], "kept": [], "dropped": []}
    for c in items:
        t = norm(c.get("title"))
        if t in f_trunk_titles:
            fate["promoted"].append(c)
        elif t in f_extra_titles:
            fate["kept"].append(c)
        else:
            fate["dropped"].append(c)
    return items, fate


NUM_RE = re.compile(r"(?:^|\s)(\d+)\.\s+")


def numbered_parts(title):
    """「1. a 2. b」→ [a, b]；不是从 1 连续编号的返回 None。"""
    t = norm(title)
    ms = list(NUM_RE.finditer(t))
    if len(ms) < 2 or [int(m.group(1)) for m in ms] != list(range(1, len(ms) + 1)) or t[:ms[0].start()].strip():
        return None
    return [t[m.end(): (ms[k + 1].start() if k + 1 < len(ms) else len(t))].strip() for k, m in enumerate(ms)]


def match_merges(removed, added):
    """几个末端结果合成「1. 2. 3.」一个节点（或反过来拆开）：内容相同只是形式不同。
    返回 (合并列表 [(初稿节点们, 定稿节点们)], 剩下的 removed, 剩下的 added, 初稿里因此算保留的末端数)。"""
    merges, kept = [], 0
    for many, one, many_is_draft in ((removed, added, True), (added, removed, False)):
        for op, on in list(one):
            parts = numbered_parts(on.get("title")) if not kids(on) else None
            if not parts:
                continue
            hit = [(p, n) for p, n in many
                   if p[:-1] == op[:-1] and not kids(n) and norm(n.get("title")) in parts]
            if len(hit) < 2:
                continue
            for x in hit:
                many.remove(x)
            one.remove((op, on))
            if many_is_draft:
                merges.append(([n for _, n in hit], [on]))
                kept += len(hit)
            else:
                merges.append(([on], [n for _, n in hit]))
                kept += 1
    return merges, removed, added, kept


def _path_label(path):
    return " > ".join(path) if path else "（需求下第一层）"


def diff_requirement(d_req, f_req):
    """返回 (按位置分组的改动, 挪位置列表, 主体保留数, 主体末端数, {附加分支: (条目, 去向)})。"""
    d_trunk, d_extra = split_supplement(d_req)
    f_trunk, f_extra = split_supplement(f_req)
    d_list, f_list = [], []
    collect(d_trunk, (), d_list)
    collect(f_trunk, (), f_list)
    d_set = {p for p, _ in d_list}
    f_set = {p for p, _ in f_list}
    removed = top_most(d_list, d_set - f_set)
    added = top_most(f_list, f_set - d_set)
    merges, removed, added, merge_kept = match_merges(removed, added)

    moves = []
    added_by_sig = {}
    for p, n in added:
        added_by_sig.setdefault(signature(n), []).append((p, n))
    rest_removed = []
    for p, n in removed:
        cands = added_by_sig.get(signature(n))
        if cands:
            ap, an = cands.pop(0)
            moves.append((p, ap, n))
            added = [(x, y) for x, y in added if y is not an]
        else:
            rest_removed.append((p, n))

    groups, order = {}, []

    def group(key):
        if key not in groups:
            groups[key] = {"renamed": [], "removed": [], "added": []}
            order.append(key)
        return groups[key]

    added_left = list(added)
    for p, n in rest_removed:
        g = group(p[:-1])
        best, best_ratio = None, RENAME_RATIO
        for ap, an in added_left:
            if ap[:-1] != p[:-1]:
                continue
            r = difflib.SequenceMatcher(None, p[-1], ap[-1]).ratio()
            if r >= best_ratio:
                best, best_ratio = (ap, an), r
        if best:
            added_left.remove(best)
            g["renamed"].append((n, best[1]))
        else:
            g["removed"].append(n)
    for p, n in added_left:
        group(p[:-1])["added"].append(n)

    d_leaves = leaves(d_trunk)
    kept = sum(1 for p in d_leaves if p in f_set) + merge_kept

    f_trunk_titles = {p[-1] for p, _ in f_list}
    f_extra_list = []
    for b in f_extra["sup"] + f_extra["unlikely"]:
        collect(b, (), f_extra_list)
    f_extra_titles = {p[-1] for p, _ in f_extra_list}
    extra = {k: _extra_fate(d_extra[k], f_trunk_titles, f_extra_titles) for k in ("sup", "unlikely")}
    return order, groups, moves, kept, len(d_leaves), extra, merges


def _outline_block(node):
    return ["```"] + outline(node) + ["```"]


def _n_leaves(node):
    return len(leaves(node)) or 1


def req_items(d_req, f_req):
    """一条需求的差异条目。每条：key（跨版本稳定）、sec（报告里的小标题）、line、block、leaves（算进分母、没保留的初稿末端数）。
    返回 (条目, 主体末端数, 原样保留数)。"""
    title = norm(d_req.get("title"))
    items = []

    def add(sec, sec_key, key, line, n=0, block=None):
        items.append({"key": "%s｜%s｜%s" % (title, sec_key, key), "sec": sec, "line": line,
                      "block": block or [], "leaves": n})

    if f_req is None:
        trunk, _ = split_supplement(d_req)
        n = len(leaves(trunk))
        add(None, "", "整条", "- 整条需求被删除（初稿 %d 个节点）" % count_nodes(d_req), n)
        return items, n, 0

    order, groups, moves, kept, n_leaves, extra, merges = diff_requirement(d_req, f_req)
    for src, dst in merges:
        s = " ｜ ".join(norm(n.get("title")) for n in src)
        d = " ｜ ".join(norm(n.get("title")) for n in dst)
        add("### 合并 / 拆开结果（内容相同，算保留）", "合并", s, "- %s → %s" % (s, d))
    for parent in order:
        g, sec = groups[parent], "### 位置：" + _path_label(parent)
        for old, new in g["renamed"]:
            o, nw = norm(old.get("title")), norm(new.get("title"))
            block = ["  改后整块："] + _outline_block(new) if signature(old)[1:] != signature(new)[1:] else []
            add(sec, sec, "改:" + o, "- 改：%s → %s" % (o, nw), _n_leaves(old), block)
        for n in g["removed"]:
            sub_n = count_nodes(n)
            t = norm(n.get("title"))
            add(sec, sec, "删:" + t, "- 删：%s%s" % (t, "（含 %d 个子节点）" % sub_n if sub_n else ""), _n_leaves(n))
        for n in g["added"]:
            t = norm(n.get("title"))
            sub_n = count_nodes(n)
            add(sec, sec, "增:" + t, "- 增：%s%s" % (t, "（含 %d 个子节点）" % sub_n if sub_n else ""),
                block=_outline_block(n) if sub_n else [])
    for src, dst, n in moves:
        line = "- %s：%s → %s" % (src[-1], _path_label(src[:-1]), _path_label(dst[:-1]))
        add("### 挪位置", "挪", line, line, _n_leaves(n))
    for k, (_, fate) in extra.items():
        for f, label in (("promoted", "挪进主体"), ("kept", "留在附加分支"), ("dropped", "删")):
            for c in fate[f]:
                t = norm(c.get("title"))
                add("### " + EXTRA_LABEL[k], k, t, "- %s：%s" % (label, t))
    return items, n_leaves, kept


def build_report(draft_path, final_path, record=None):
    """record 里的 excluded（用户核对时删掉的需求变更条目）不列出、不计入分母；learned（上一版已学过的）不再列出。
    返回 (报告文本, 统计, 条目列表)。"""
    record = record or {}
    excluded, learned = set(record.get("excluded", [])), set(record.get("learned", []))
    d_root, f_root = load_root(draft_path), load_root(final_path)
    pairs, f_only = match_reqs(d_root, f_root)

    stats = {"kept": 0, "leaves": 0, "excluded": 0, "learned": 0}
    shown, body = [], []
    for d_req, f_req in pairs:
        items, n_leaves, kept = req_items(d_req, f_req)
        rows = []
        for it in items:
            if it["key"] in excluded:
                n_leaves -= it["leaves"]
                stats["excluded"] += 1
            elif it["key"] in learned:
                stats["learned"] += 1
            else:
                rows.append(it)
        stats["kept"] += kept
        stats["leaves"] += n_leaves
        body += ["## %s" % norm(d_req.get("title")), "", "主体末端 %d 条，原样保留 %d 条" % (n_leaves, kept), ""]
        if not rows:
            body += ["无改动", ""]
        secs = []
        for it in rows:
            it["req"] = norm(d_req.get("title"))
            if it["sec"] and it["sec"][4:] in EXTRA_LABEL.values():
                it["sec"] += "（不计入保留率）"
            if it["sec"] not in secs:
                secs.append(it["sec"])
        for sec in secs:
            if sec:
                body.append(sec)
            for it in rows:
                if it["sec"] == sec:
                    body.append(it["line"])
                    body += it["block"]
                    shown.append(it)
            body.append("")

    lines = [
        "# 差异报告",
        "",
        "- 状态：待消化",
        "- 生成时间：" + datetime.now().strftime("%Y-%m-%d %H:%M"),
        "- AI 初稿：" + _disp(draft_path),
        "- 用户定稿：" + _disp(final_path),
        "- 根节点：`%s` → `%s`" % (norm(d_root.get("title")), norm(f_root.get("title"))),
        "",
        "说明：路径从需求下一级开始。",
        "「改」是同一位置标题改写（看措辞习惯）；「删」「增」是内容取舍；「挪」是整块原样换了位置（看结构习惯）。",
        "**核对**：因为需求变更（书面或口头）才改的条目，直接删掉那一行（「- 」开头的行），存盘后告诉 AI「核对完了」。"
        "删掉的不计入保留率、也不学；这份定稿以后的新版报告会自动沿用。",
        "",
        "## 汇总",
        "",
    ]
    if stats["leaves"]:
        lines.append("- 主体末端 %d 条，原样保留 %d 条（%s）" % (stats["leaves"], stats["kept"], _pct(stats["kept"], stats["leaves"])))
    if stats["excluded"]:
        lines.append("- 已剔除需求变更 %d 条（不计入保留率、不学）" % stats["excluded"])
    if stats["learned"]:
        lines.append("- 上一版已学过的 %d 条不再列出" % stats["learned"])
    ignored = [norm(n.get("title")) for n in f_only]
    if ignored:
        lines.append("- 定稿新增的整条需求（用户手写，不算漏写，学习时忽略）：" + "；".join(ignored))
    lines.append("")
    return "\n".join(lines + body), stats, shown


def _pct(a, b):
    return "%.0f%%" % (100.0 * a / b) if b else "-"


TREND_HEAD = ("# 保留率趋势\n\n每次出差异报告写一行，同一份定稿只留最新一行；核对剔除需求变更后会重算。"
              "只算主体；补充场景、大概率不要不计入。主体保留率越高，说明初稿越贴近你的习惯。\n\n"
              "| 时间 | 定稿 | 初稿 | 主体保留 |\n|---|---|---|---|\n")


def write_trend(final_path, draft_path, stats):
    """同一份定稿只留一行：先删旧行再追加。"""
    path = trend_path()
    old = open(path, encoding="utf-8").read() if os.path.exists(path) else TREND_HEAD
    name = os.path.basename(final_path)
    kept_lines = [l for l in old.splitlines() if not (l.startswith("|") and l.split("|")[2].strip() == name)]
    row = "| %s | %s | %s | %d/%d（%s）%s |" % (
        datetime.now().strftime("%Y-%m-%d %H:%M"), name, os.path.basename(draft_path),
        stats["kept"], stats["leaves"], _pct(stats["kept"], stats["leaves"]),
        "，剔除变更 %d 条" % stats["excluded"] if stats["excluded"] else "")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(kept_lines + [row]) + "\n")


def _disp(path):
    """报告里显示的文件路径：在仓库里的写成相对仓库根目录，否则只写文件名（不暴露本机目录）。"""
    if not path:
        return ""
    ap = os.path.abspath(path)
    try:
        rel = os.path.relpath(ap, common.ROOT)
    except ValueError:  # Windows 上跨盘符
        return os.path.basename(ap)
    return rel.replace(os.sep, "/") if not rel.startswith("..") else os.path.basename(ap)


def _stem(final_path):
    return os.path.splitext(os.path.basename(final_path))[0]


def _report_path(final_path):
    folder = pending_dir()
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, _stem(final_path) + ".md")


def done_dir():
    return common.resolve(common.load_config(TASK).get("learn_done")) or common.resolve("learn/已消化")


def _record_path(stem):
    folder = common.resolve(common.load_config(TASK).get("learn_records")) or common.resolve("learn/核对记录")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, stem + ".json")


def load_record(stem):
    p = _record_path(stem)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}


def save_record(stem, record):
    with open(_record_path(stem), "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=1)


def read_report(path):
    """返回 (状态, 报告里还在的条目 {(需求, 小标题, 行)})。"""
    status, req, sec, seen = None, None, None, set()
    for raw in open(path, encoding="utf-8"):
        l = raw.rstrip("\n")
        if l.startswith("- 状态："):
            status = l[len("- 状态："):].strip()
        elif l.startswith("## "):
            req, sec = l[3:].strip(), None
        elif l.startswith("### "):
            sec = l.strip()
        elif l.startswith("- "):
            seen.add((req, sec, l.strip()))
    return status, seen


def collect_deleted(report_path, record):
    """报告里被用户删掉的条目 → 加进 record["excluded"]。返回新增数。"""
    if not os.path.exists(report_path) or not record.get("items"):
        return 0
    _, seen = read_report(report_path)
    ex = set(record.get("excluded", []))
    new = [it["key"] for it in record["items"]
           if (it["req"], it["sec"], it["line"]) not in seen and it["key"] not in ex]
    record["excluded"] = sorted(ex | set(new))
    return len(new)


def _write(final_path, draft_path, record, report_path, status):
    report, stats, shown = build_report(draft_path, final_path, record)
    report = report.replace("- 状态：待消化", "- 状态：" + status, 1)
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report)
    record.update({"final": _disp(final_path), "draft": _disp(draft_path), "final_md5": _md5(final_path),
                   "report": _disp(report_path),
                   "items": [{k: it[k] for k in ("key", "req", "sec", "line", "leaves")} for it in shown]})
    save_record(_stem(final_path), record)
    write_trend(final_path, draft_path, stats)
    return stats


def run(final_path, draft_path=None, out_path=None):
    """出报告。同一份定稿只留一份待消化报告：旧报告里已删掉的条目先记下来，新报告沿用。"""
    final_path = os.path.abspath(final_path)
    draft_path = draft_path or find_draft(final_path)
    if not draft_path:
        return None
    draft_path = os.path.abspath(draft_path)
    if out_path:
        report, _, _ = build_report(draft_path, final_path, load_record(_stem(final_path)))
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(report)
        print("已生成差异报告: " + out_path)
        return out_path
    record = load_record(_stem(final_path))
    path = _report_path(final_path)
    n = collect_deleted(path, record)
    _write(final_path, draft_path, record, path, "待消化")
    print("已生成差异报告: " + path + ("（沿用上一版删掉的 %d 条）" % n if n else ""))
    return path


def _locate(record):
    final, draft = (common.resolve(record.get(k)) or None for k in ("final", "draft"))
    if not final or not os.path.exists(final):
        raise SystemExit("找不到定稿：%s" % final)
    if not draft or not os.path.exists(draft):
        draft = find_draft(final)
        if not draft:
            raise SystemExit("找不到初稿")
    return final, draft


def confirm(report_path):
    """用户核对完：删掉的行记为需求变更，重算保留率，报告状态改为已核对。定稿在报告之后又改过，就按新定稿重出、仍待核对。"""
    report_path = os.path.abspath(report_path)
    stem = os.path.splitext(os.path.basename(report_path))[0]
    record = load_record(stem)
    if not record:
        raise SystemExit("没有这份报告的核对记录：" + stem)
    n = collect_deleted(report_path, record)
    final, draft = _locate(record)
    if _md5(final) != record.get("final_md5"):
        _write(final, draft, record, report_path, "待消化")
        print("定稿在报告生成后又改过，已按最新定稿重出报告（已删的 %d 条沿用），请再核对一遍" % n)
        return False
    stats = _write(final, draft, record, report_path, "已核对")
    print("已核对：剔除需求变更 %d 条（累计 %d 条），主体保留 %d/%d（%s）" % (
        n, stats["excluded"], stats["kept"], stats["leaves"], _pct(stats["kept"], stats["leaves"])))
    return True


def finish(report_path):
    """学完：报告里剩下的条目记为已学（新版报告不再列出），报告挪到已消化。"""
    report_path = os.path.abspath(report_path)
    status, _ = read_report(report_path)
    if status != "已核对":
        raise SystemExit("报告还没核对，先跑 --confirm")
    stem = os.path.splitext(os.path.basename(report_path))[0]
    record = load_record(stem)
    record["learned"] = sorted(set(record.get("learned", [])) | {it["key"] for it in record.get("items", [])})
    record["items"] = []
    save_record(stem, record)
    os.makedirs(done_dir(), exist_ok=True)
    dst = os.path.join(done_dir(), os.path.basename(report_path))
    if os.path.exists(dst):
        dst = os.path.join(done_dir(), stem + datetime.now().strftime("_%Y%m%d_%H%M") + ".md")
    os.replace(report_path, dst)
    print("已消化：" + dst)


USAGE = """用法:
  python scripts/diff_cases.py <定稿.xmind> [初稿.xmind] [--out 报告.md]   出报告
  python scripts/diff_cases.py --confirm <报告.md>   用户核对完（删掉了需求变更的行）后跑：重算保留率
  python scripts/diff_cases.py --finish <报告.md>    学完后跑：记为已学，挪到已消化"""


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    if len(args) == 2 and args[0] in ("--confirm", "--finish"):
        (confirm if args[0] == "--confirm" else finish)(args[1])
        sys.exit(0)
    out = None
    if "--out" in args:
        i = args.index("--out")
        out = args[i + 1]
        del args[i : i + 2]
    if not args:
        print(USAGE)
        sys.exit(1)
    run(args[0], args[1] if len(args) > 1 else None, out)
