#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""XMind → xlsx（测试管理平台「用例导入」常见格式）。

列：标题 / 目录 / 负责人 / 前置条件 / 步骤描述 / 预期结果 / 关联工作项 / 优先级 / 类型 / 标签。
规则：叶子节点 = 预期结果，根到叶子之间的节点 = 步骤。你的平台列不一样，改 create_excel() 里的 headers 和写入部分即可。

用法：
  python scripts/convert_xmind_to_excel.py <定稿.xmind> [输出目录] [负责人] [--split]
默认值读 config/转xlsx.ini（没有就用内置默认）。--split：每个一级需求一个 xlsx。
依赖：openpyxl（pip install -r scripts/requirements.txt）
"""
import json
import os
import re
import sys
import zipfile

import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

TASK_NAME = "转xlsx"
DEFAULT_OWNER = "tester"
DEFAULT_CATEGORY = "示例项目"


def pick_single_input():
    """没指定文件时：input 目录里只有 1 个 .xmind 就用它。"""
    folder = common.input_dir(TASK_NAME)
    files = [os.path.join(folder, n) for n in os.listdir(folder) if n.lower().endswith(".xmind")] if os.path.isdir(folder) else []
    if len(files) == 1:
        return files[0]
    if not files:
        raise SystemExit("没找到 .xmind：请把文件路径作为参数，或放进 " + folder)
    raise SystemExit("input 里有多个 .xmind，请指定其中一个：" + ", ".join(os.path.basename(p) for p in files))


def extract_xmind_content(xmind_path):
    """提取XMind文件的内容"""
    with zipfile.ZipFile(xmind_path, 'r') as z:
        content_str = z.read('content.json').decode('utf-8')
        content = json.loads(content_str)
        return content

def clean_text(text):
    """清理文本：去除优先级标记和多余空白"""
    if not text:
        return ""
    # 去除优先级标记【Px】（旧稿兼容）
    text = re.sub(r'【[Pp][0-3]】', '', text)
    # 去除多余空白
    text = re.sub(r'\s+', ' ', text).strip()
    return text

def sanitize_filename(name):
    """清理需求名，生成合法的文件名（去除Windows非法字符）"""
    name = clean_text(name)
    # 去除Windows文件名非法字符 \/:*?"<>|
    name = re.sub(r'[\\/:*?"<>|]', '', name)
    # 去除首尾空格和末尾的点
    name = name.strip().rstrip('.')
    if not name:
        name = '未命名需求'
    return name

def extract_date_from_filename(filename):
    """从 xmind 文件名提取日期，兼容 2026-08-31 / 2026-9-7 / 20260921，统一返回 YYYY-MM-DD。"""
    name = os.path.basename(filename)
    match = re.search(r'(\d{4})-(\d{1,2})-(\d{1,2})', name)
    if match:
        y, m, d = match.groups()
        return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"
    match = re.search(r'(?<!\d)(\d{4})(\d{2})(\d{2})(?!\d)', name)
    if match:
        y, m, d = match.groups()
        return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"
    return None

def extract_priority_from_title(title):
    """从标题中提取优先级"""
    priority_match = re.search(r'【([Pp][0-3])】', title)
    if priority_match:
        return priority_match.group(1).upper()
    return None

def determine_priority(title):
    """根据标题确定优先级"""
    # 通用关键词表：不想要优先级列，就把 determine_priority 改成 return None（create_excel 里已兼容空值）
    p0_keywords = ['核心', '关键', '阻塞', '故障', '重大', '失败', '异常', '隐私', '脱敏']
    p1_keywords = ['登录', '注册', '支付', '下单', '提交', '验证', '确认', '识别', '成功', '关闭', '执行']
    p2_keywords = ['查询', '列表', '详情', '编辑', '修改', '删除', '取消', '显示', '跳转', '查看', '页面', '按钮', '点击', '检测']
    p3_keywords = ['边界', '兼容', 'UI', '界面', '样式', '格式', '空白']

    for keyword in p0_keywords:
        if keyword in title:
            return 'P0'
    for keyword in p1_keywords:
        if keyword in title:
            return 'P1'
    for keyword in p2_keywords:
        if keyword in title:
            return 'P2'
    for keyword in p3_keywords:
        if keyword in title:
            return 'P3'
    return 'P2'

def parse_test_cases(root_topic, skip_root=True):
    """解析测试用例 - 根据规范：叶子节点=预期结果，中间节点=步骤

    skip_root=True: 根节点不作为步骤（单文件模式）
    skip_root=False: 根节点也作为步骤（按需求拆分模式，需求名作为步骤第一条）
    """
    test_cases = []

    def dfs(topic, path):
        """深度优先遍历，收集所有从根到叶子的路径"""
        title = topic.get('title', '').replace('\n', ' ')
        current_path = path + [title]
        children = topic.get('children', {}).get('attached', [])

        if not children:
            # 叶子节点 = 预期结果
            # 中间节点（除根节点外）= 步骤
            if len(current_path) >= 2:
                # 步骤：skip_root 时去掉根节点；否则根节点也保留为步骤第一条
                if skip_root:
                    steps_raw = current_path[1:-1]
                else:
                    steps_raw = current_path[:-1]
                steps = [f"{i+1}.{clean_text(step)}" for i, step in enumerate(steps_raw)]

                # 预期结果：叶子节点，清理后保留原有编号格式
                expected_result_raw = current_path[-1]
                expected_result_clean = clean_text(expected_result_raw)
                
                # 如果预期结果已经包含编号格式（如"1.xxx\n2.yyy"），直接使用
                if re.match(r'^\d+\.', expected_result_clean):
                    expected_result = expected_result_clean
                else:
                    expected_result = f"1.{expected_result_clean}"

                # 提取优先级：沿路径搜索【Px】标记
                priority = None
                for node_title in current_path:
                    p = extract_priority_from_title(node_title)
                    if p:
                        priority = p
                        break

                # 如果没有找到优先级标记，根据标题判断
                if not priority:
                    priority = determine_priority(expected_result_raw)

                # 标题：根据完整步骤路径生成唯一标题
                # 策略：使用完整的中间节点路径，确保唯一性
                if len(steps_raw) >= 1:
                    # 使用所有步骤节点组合（去掉根节点）
                    title_parts = [clean_text(step) for step in steps_raw]
                    title_from_parent = ' > '.join([p for p in title_parts if p])
                else:
                    title_from_parent = clean_text(expected_result_raw)

                # 如果标题还是空，使用预期结果
                if not title_from_parent:
                    title_from_parent = clean_text(expected_result_raw)

                test_case = {
                    'title': title_from_parent,
                    'priority': priority,
                    'steps': steps,
                    'expected_results': expected_result,
                    'path': ' > '.join(current_path)
                }
                test_cases.append(test_case)
        else:
            # 非叶子节点，继续递归
            for child in children:
                dfs(child, current_path)

    dfs(root_topic, [])
    return test_cases

def create_excel(test_cases, output_path, owner=DEFAULT_OWNER, category=DEFAULT_CATEGORY, related=None, case_type=None, tags=None):
    """创建Excel文件 - 按模板格式"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = '测试用例导入模板'

    # 按模板顺序设置表头
    headers = ['标题', '目录', '负责人', '前置条件', '步骤描述', '预期结果', '关联工作项', '优先级', '类型', '标签']

    # 设置列宽
    ws.column_dimensions['A'].width = 30
    ws.column_dimensions['B'].width = 20
    ws.column_dimensions['C'].width = 12
    ws.column_dimensions['D'].width = 30
    ws.column_dimensions['E'].width = 60
    ws.column_dimensions['F'].width = 60
    ws.column_dimensions['G'].width = 20
    ws.column_dimensions['H'].width = 10
    ws.column_dimensions['I'].width = 10
    ws.column_dimensions['J'].width = 20

    # 设置表头样式
    header_font = Font(name='微软雅黑', size=12, bold=True, color='FFFFFF')
    header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
    header_alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)

    # 写入表头
    for col_num, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_num, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment

    # 设置数据样式
    data_font = Font(name='微软雅黑', size=10)
    data_alignment = Alignment(horizontal='left', vertical='top', wrap_text=True)

    # 写入数据
    for row_num, test_case in enumerate(test_cases, start=2):
        # 标题
        cell = ws.cell(row=row_num, column=1, value=test_case['title'])
        cell.font = data_font
        cell.alignment = data_alignment

        # 目录
        cell = ws.cell(row=row_num, column=2, value=category)
        cell.font = data_font

        # 负责人
        cell = ws.cell(row=row_num, column=3, value=owner)
        cell.font = data_font
        cell.alignment = Alignment(horizontal='center', vertical='center')

        # 前置条件 - 空
        cell = ws.cell(row=row_num, column=4, value=None)
        cell.font = data_font

        # 步骤描述
        steps_text = '\n'.join(test_case['steps'])
        cell = ws.cell(row=row_num, column=5, value=steps_text)
        cell.font = data_font
        cell.alignment = data_alignment

        # 预期结果
        cell = ws.cell(row=row_num, column=6, value=test_case['expected_results'])
        cell.font = data_font
        cell.alignment = data_alignment

        # 关联工作项
        cell = ws.cell(row=row_num, column=7, value=related or None)
        cell.font = data_font

        # 优先级
        cell = ws.cell(row=row_num, column=8, value=test_case['priority'])
        cell.font = data_font
        cell.alignment = Alignment(horizontal='center', vertical='center')

        # 类型
        cell = ws.cell(row=row_num, column=9, value=case_type or None)
        cell.font = data_font

        # 标签
        cell = ws.cell(row=row_num, column=10, value=tags or None)
        cell.font = data_font

        # 设置行高
        ws.row_dimensions[row_num].height = 120

    # 添加边框
    thin_border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )

    for row in ws.iter_rows(min_row=1, max_row=len(test_cases) + 1, min_col=1, max_col=10):
        for cell in row:
            cell.border = thin_border

    wb.save(output_path)
    print(f"Excel文件已创建: {output_path}")
    print(f"共生成 {len(test_cases)} 条测试用例")

def main():
    import sys
    from datetime import datetime

    cfg = common.load_config(TASK_NAME)
    output_dir = common.output_dir(TASK_NAME)
    owner = cfg.get("default_owner") or DEFAULT_OWNER
    category = cfg.get("default_category") or DEFAULT_CATEGORY
    extra = {
        "related": (cfg.get("default_related_work_item") or "").strip(),
        "case_type": (cfg.get("default_case_type") or "").strip(),
        "tags": (cfg.get("default_tags") or "").strip(),
    }
    split_flag = (cfg.get("default_split_by_requirement") or "false").lower()
    split_by_requirement = split_flag in ("true", "1", "yes")

    # 命令行参数解析
    # 单文件模式: python convert_xmind_to_excel.py [xmind文件] [输出目录] [负责人]
    # 按需求拆分: python convert_xmind_to_excel.py [xmind文件] [输出目录] [负责人] --split
    args = sys.argv[1:]
    if '--split' in args:
        split_by_requirement = True
        args.remove('--split')
    if '-s' in args:
        split_by_requirement = True
        args.remove('-s')

    if len(args) >= 1:
        xmind_file = args[0]
    elif cfg.get("default_xmind_file"):
        xmind_file = common.resolve(cfg["default_xmind_file"])
    else:
        xmind_file = pick_single_input()
    if len(args) >= 2:
        output_dir = args[1]
    if len(args) >= 3:
        owner = args[2]

    # Excel「目录」：文件名带日期时写成 default_category|YYYY-MM-DD（兼容未补零如 2026-9-7）
    date_suffix = extract_date_from_filename(xmind_file)
    if date_suffix:
        category = f"{category}|{date_suffix}"

    os.makedirs(output_dir, exist_ok=True)

    print(f"正在读取XMind文件: {xmind_file}")
    content = extract_xmind_content(xmind_file)
    root_topic = content[0]['rootTopic']

    if split_by_requirement:
        # 按一级节点（需求）拆分，每个需求生成独立xlsx
        date_str = datetime.now().strftime('%Y%m%d')
        split_output_dir = output_dir
        os.makedirs(split_output_dir, exist_ok=True)

        requirements = root_topic.get('children', {}).get('attached', [])
        print(f"\n检测到 {len(requirements)} 个需求（一级节点），开始拆分转换...\n")

        total_files = 0
        for req in requirements:
            req_name = req.get('title', '').replace('\n', ' ')
            req_name_clean = sanitize_filename(req_name)
            test_cases = parse_test_cases(req, skip_root=False)

            if not test_cases:
                print(f"[跳过] 需求「{req_name}」下没有可用测试用例")
                continue

            output_name = f"{req_name_clean}_{date_str}.xlsx"
            output_file = os.path.join(split_output_dir, output_name)
            create_excel(test_cases, output_file, owner, category, **extra)
            print(f"[生成] {output_name} ({len(test_cases)} 条用例)")
            total_files += 1

        print(f"\n拆分转换完成！共生成 {total_files} 个文件，输出目录: {split_output_dir}")
    else:
        # 原单文件模式
        xmind_name = os.path.basename(xmind_file)
        output_name = os.path.splitext(xmind_name)[0] + '.xlsx'
        output_file = os.path.join(output_dir, output_name)

        print("正在解析测试用例...")
        test_cases = parse_test_cases(root_topic, skip_root=True)

        print(f"\n找到 {len(test_cases)} 条测试用例")
        print("前10条示例:")
        for i, tc in enumerate(test_cases[:10], 1):
            print(f"\n{i}. [{tc['priority']}] {tc['title']}")
            print(f"   步骤: {tc['steps']}")
            print(f"   预期: {tc['expected_results']}")

        print(f"\n正在创建Excel文件: {output_file}")
        create_excel(test_cases, output_file, owner, category, **extra)

        print("转换完成！")

if __name__ == '__main__':
    main()