"""
Markdown -> XMind 转换器
将符合规范的 Markdown 测试用例文件转换为 .xmind 文件。

层级映射：
  # 标题              -> XMind 中心主题（根节点）
  ## 模块/端           -> 一级分支
  ### 场景分类          -> 二级分支
  #### 前置条件/操作链   -> 三级分支
  ##### 子场景（可选）   -> 四级分支
  - 列表项             -> 挂在最近的标题下
    - 缩进列表项（2 空格或 1 Tab 一层） -> 挂在上一层列表项下，可无限嵌套
  标题或列表末尾的【Px】仍兼容转成优先级标记，不写也可以。

用法：
  python scripts/gen_xmind.py <用例Markdown文件路径> [输出.xmind] [--template 模板.xmind]
  不指定输出时写到 config/生成用例.ini 的 output_path（默认 output/生成用例）。
  --template 只复用模板的配色主题，结构固定为逻辑图（向右）。

默认结构：逻辑图（向右，org.xmind.ui.logic.right）
"""

import json, os, re, sys, zipfile, uuid
import common

# XMind 画布「逻辑图」向右（与客户端「逻辑图」一致）
DEFAULT_STRUCTURE_CLASS = "org.xmind.ui.logic.right"


def gid():
    return uuid.uuid4().hex[:16]


def make_topic(title, children=None):
    t = {"id": gid(), "class": "topic", "title": title}
    if children:
        t["children"] = {"attached": children}
    return t


def extract_priority(title):
    """从标题末尾提取优先级标签，返回 (纯净标题, 优先级或None)"""
    m = re.search(r'【\s*(P[0-3])\s*】\s*$', title)
    if m:
        return title[:m.start()].rstrip(), m.group(1)
    return title, None


def load_template(template_path):
    """读取模板 .xmind 的 theme、structureClass、metadata"""
    if not template_path or not os.path.exists(template_path):
        return None
    try:
        with zipfile.ZipFile(template_path, 'r') as z:
            content = json.loads(z.read("content.json").decode("utf-8"))
            sheet = content[0] if content else {}
            theme = sheet.get("theme", {})
            sc = sheet.get("rootTopic", {}).get("structureClass")
            meta_raw = z.read("metadata.json").decode("utf-8") if "metadata.json" in z.namelist() else "{}"
            metadata = json.loads(meta_raw)
        return {"theme": theme, "structureClass": sc, "metadata": metadata}
    except Exception as e:
        print(f"[警告] 读取模板失败: {e}")
        return None


def parse_markdown(md_path):
    """解析 Markdown 为 XMind 节点树"""
    with open(md_path, encoding='utf-8') as f:
        lines = f.readlines()

    root = None
    heading_stack = []
    list_stack = []

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith('<!--') or stripped.startswith('---'):
            continue

        # 标题行
        m = re.match(r'^(#{1,6})\s+(.+)$', stripped)
        if m:
            level = len(m.group(1))
            title = m.group(2).strip()

            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            list_stack = []

            node = make_topic(title)

            if not heading_stack:
                root = node
            else:
                parent = heading_stack[-1][1]
                parent.setdefault('children', {'attached': []})['attached'].append(node)

            heading_stack.append((level, node))
            continue

        # 列表项：按缩进嵌套
        list_m = re.match(r'^[-*]\s+(.+)$', stripped)
        if list_m and heading_stack:
            raw = line.rstrip('\n').replace('\t', '  ')
            indent = len(raw) - len(raw.lstrip(' '))
            text = list_m.group(1).strip()
            clean_title, priority = extract_priority(text)
            topic = make_topic(clean_title)
            if priority:
                marker_id = f"priority-{int(priority[1]) + 1}"
                topic["markers"] = [{"markerId": marker_id}]
            while list_stack and list_stack[-1][0] >= indent:
                list_stack.pop()
            parent = list_stack[-1][1] if list_stack else heading_stack[-1][1]
            parent.setdefault('children', {'attached': []})['attached'].append(topic)
            list_stack.append((indent, topic))
            continue

    return root


def write_xmind(root_topic, output_path, template_info=None):
    """写入 XMind 文件（结构固定为逻辑图向右）"""
    if template_info:
        theme = template_info.get("theme", {})
        metadata = template_info.get("metadata", {})
    else:
        theme = {}
        metadata = {"creator": {"name": "ai-testcase-gen", "version": "1.0"}}

    # 始终使用逻辑图；模板只复用主题配色，不覆盖结构
    root_topic["structureClass"] = DEFAULT_STRUCTURE_CLASS

    content = [{
        "id": gid(), "class": "sheet",
        "title": root_topic.get("title", "测试用例"),
        "rootTopic": root_topic,
        "theme": theme, "extensions": []
    }]
    manifest = {"file-entries": {"content.json": {}, "metadata.json": {}}}

    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("content.json", json.dumps(content, ensure_ascii=False, indent=2))
        zf.writestr("metadata.json", json.dumps(metadata, ensure_ascii=False, indent=2))
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

    print(f"生成: {output_path}")
    print(f"结构: 逻辑图（向右）")
    print(f"大小: {os.path.getsize(output_path):,} bytes")


def md_to_xmind(md_path, template_path=None, output_path=None):
    """Markdown -> XMind 转换入口。默认写入 ini 的 output_path。"""
    md_path = os.path.abspath(md_path)
    if not os.path.exists(md_path):
        raise FileNotFoundError(f"找不到文件: {md_path}")

    tpl = template_path or common.resolve(common.load_config("生成用例").get("template_xmind"))
    template_info = load_template(tpl) if tpl else None
    print(f"模板配色: {tpl if template_info else '无（仅默认逻辑图）'}")

    if output_path:
        output_path = os.path.abspath(output_path)
    else:
        out_dir = common.output_dir("生成用例")
        os.makedirs(out_dir, exist_ok=True)
        output_path = os.path.join(out_dir, os.path.splitext(os.path.basename(md_path))[0] + ".xmind")
    print(f"解析: {md_path}")
    root = parse_markdown(md_path)
    if root is None:
        raise ValueError("Markdown 文件中未找到 # 标题")

    write_xmind(root, output_path, template_info=template_info)

    def count_cases(node):
        """用例数 = 叶子节点数（和转 xlsx 时的条数一致）；不写优先级，不能再数 markers。"""
        kids = node.get('children', {}).get('attached', [])
        return sum(count_cases(k) for k in kids) if kids else (1 if node is not root else 0)

    print(f"用例数: {count_cases(root)}")
    return output_path


if __name__ == "__main__":
    args = sys.argv[1:]
    tpl = None
    if "--template" in args:
        k = args.index("--template")
        if k + 1 >= len(args):
            print("--template 后面要跟模板 .xmind 路径")
            sys.exit(1)
        tpl = args[k + 1]
        del args[k:k + 2]
    if not args:
        print("用法: python scripts/gen_xmind.py <用例Markdown文件路径> [输出.xmind] [--template 模板.xmind]")
        sys.exit(1)
    md_to_xmind(args[0], template_path=tpl, output_path=args[1] if len(args) > 1 else None)
