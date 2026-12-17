# AI-Auto-Testcase · AI 测试用例生成规则套件

一套让 AI（Cursor、Claude、ChatGPT 等任何能读文件的 AI）**按你的习惯**从需求生成功能测试用例的规则 + 小脚本。

它不是一个「一键出用例」的黑盒，而是把一个测试同学的写用例方法沉淀成文件：规则写下来、AI 照着写、脚本帮你自查和转格式、你改完的稿再反过来更新规则。

> 本仓库只含**通用方法**：不含任何真实项目、产品、公司的业务数据。所有示例都是虚构的（`examples/todo-approval/`）。

---

![整体流程](docs/images/workflow.png)

## 它解决什么问题

- AI 生成的用例**又多又虚**：带「若有 / 按产品约定」的拿不准条目，使用者基本都删。→ 主体宁少而真，拿不准的放「补充场景」
- AI 把用例写成**一个动作一句预期的平铺清单**，不像人在页面上点的链路。→ 前置条件**逐层嵌套**，结果后继续往下走
- 每次都要重新交代「我喜欢怎么写」。→ 习惯写进 `用例习惯.md`，AI 每次先读
- 需求常常**口头改、写得不全**，业务口径散在对话里。→ 口径单独记进项目口径文件，优先于需求文档

## 三段结构

每个需求下的用例分三块：

| 块 | 放什么 | 目标 |
|---|---|---|
| 主体 | 需求或使用者确认的口径里**写了预期**的真实业务分支 | 少而真，贴合习惯 |
| `### 补充场景（待挑选）` | 按 21 个发散角度想出来的、主体没覆盖的 | 越多越好，帮你扩展思路，你自己挑 |
| `### 大概率不要（仅参考）` | 你总是删的类型（并发连点、理论越权…） | 留作参考，不丢 |

![XMind 三段结构示例](docs/images/xmind.png)

主体、补充场景（待挑选）、大概率不要（仅参考）在 XMind 里的样子（REQ-102 已折叠）。

## 核心写法（详见 `rules/用例习惯.md`）

- **前置条件逐层嵌套**：一个条件一层，层层收窄，最后是结果；结果后可以继续往下走（保存 → 重新打开 → 实际提交）
- **并列 vs 往下收**：互不影响的条件各开一支；后续步骤才挂在结果下面
- **一个步骤只出一个结果节点**：几个结果合成 `1. … 2. … 3. …`
- **不写优先级**（P0–P3）；例外：主体里的主流程/核心分支可以在结果末尾标「（冒烟）」，给开发提测前自测
- **先问重要的疑问**：影响主流程预期、文档间冲突、可能建错数据的，写之前先问；不重要的按最合理的理解写进补充
- **措辞**：具体数据、预期写成页面上看得到的现象；跟已有数据挂钩的数字用 X/Y/Z，变化写 ±1
- **21 个发散角度**（并发、防重复、跨端、时间时区、统计口径一致性、撤销与反向操作……）+ 分阶段自查清单

## 目录

```
AI-Auto-Testcase/
├── README.md
├── LICENSE
├── rules/
│   ├── 生成流程.md              ← 步骤（唯一一份）、文件分工、优先级
│   ├── testcase_gen_rules.md    ← 通用写法规则：层级格式、读需求清单、21 个发散角度、自查
│   └── 用例习惯.md              ← 习惯（只放通用）+ 自查词表（lint 读取）
├── projects/                    ← 你的项目业务口径：<项目名>_口径.md（默认不提交）
├── templates/项目口径_模板.md   ← 口径文件模板
├── config/
│   ├── 生成用例.ini             ← 需求从哪来、目录、规则在哪（相对路径）
│   └── 转xlsx.ini               ← xlsx 的目录/负责人/标签等默认值
├── scripts/
│   ├── lint_cases.py            ← 交付前自查
│   ├── gen_xmind.py             ← Markdown → XMind
│   ├── convert_xmind_to_excel.py ← XMind → xlsx
│   ├── diff_cases.py            ← 习惯学习：AI 初稿 vs 使用者定稿 的差异报告、保留率
│   ├── common.py                ← 读 config、归档
│   └── requirements.txt
└── examples/
    ├── todo-approval/           ← 虚构需求 + 示例用例（md / xmind / xlsx）+ 口径填写示例
    └── habit-learning/          ← 虚构的初稿 / 定稿，用来试差异报告
```

## 谁说了算（优先级）

| 问题 | 顺序 |
|---|---|
| **怎么写** | `用例习惯.md` > `testcase_gen_rules.md` |
| **业务上预期是什么** | `projects/<项目>_口径.md`（使用者确认过）> 需求文档 > AI 自己的推断 |

两类互不相干：写法文件里**不放**业务口径；口径文件里**不放**通用写法。

## 怎么用

### 1. 准备

```bash
git clone <本仓库>
cd AI-Auto-Testcase
pip install -r scripts/requirements.txt   # 只有转 xlsx 需要 openpyxl；Python 3.8+
```

### 2. 给你的项目建口径文件（可选但推荐）

```bash
cp templates/项目口径_模板.md projects/<项目名>_口径.md
```

填项目简介、真实的状态名/术语、**口头改过的需求**。看 `examples/todo-approval/示例项目_口径.md`。

### 3. 让 AI 生成

把需求放进 `input/生成用例/`（或在对话里贴需求内容/链接），在 Cursor / 任何 AI 里发：

```
先读 config/生成用例.ini，按 rules/生成流程.md「二、生成流程」，
给下面这份需求生成测试用例（同时读 projects/<项目名>_口径.md）：
<贴需求，或 input/生成用例/ 下的文件名>
```

AI 会：读规则 → 先问重要疑问 → 先搭骨架 → 写 Markdown → 跑 `lint_cases.py` 自查到通过 → 转 XMind。

### 4. 自己跑脚本

```bash
python scripts/lint_cases.py output/生成用例/xxx_testcase.md     # 自查（有「必须改」退出码 1）
python scripts/gen_xmind.py  output/生成用例/xxx_testcase.md     # 转 XMind（逻辑图，向右）
python scripts/convert_xmind_to_excel.py 定稿.xmind              # 转 xlsx，--split 每个需求一个文件
```

![lint 自查输出示例](docs/images/lint.png)

对 `examples/lint-demo/待办审批_初稿_testcase.md` 自查会列出必须改的地方；改好的示例 `examples/todo-approval/待办审批_testcase.md` 显示「通过」。

### 5. 把你的改稿反馈回规则

你在 XMind 里挑选、修改后，把「AI 初稿 vs 你的定稿」里**有规律**的差异总结成几条，写进 `rules/用例习惯.md`（并在变更日志加一行）。这是整套规则越用越贴你的关键。单次偶然的改动不要写。

找差异可以让 `scripts/diff_cases.py` 帮你：

```bash
python scripts/diff_cases.py <定稿.xmind> [初稿.xmind]          # 出差异报告到 learn/待消化/
python scripts/diff_cases.py --confirm <报告.md>              # 你删掉因需求变更才改的行之后：重算保留率
python scripts/diff_cases.py --finish <报告.md>               # 学完：记为已学，挪到 learn/已消化/
```

报告列出「改 / 删 / 增 / 挪」和两个附加分支（补充场景、大概率不要）的去向，并给出主体保留率（只算主体，写进 `learn/保留率.md`）。试一下：`examples/habit-learning/`。

![差异报告示例](docs/images/diff.png)

差异报告示例（只截了汇总和 REQ-101 部分）。

### 先跑一遍示例

```bash
python scripts/lint_cases.py examples/todo-approval/待办审批_testcase.md
python scripts/gen_xmind.py examples/todo-approval/待办审批_testcase.md /tmp/demo.xmind
python scripts/convert_xmind_to_excel.py /tmp/demo.xmind /tmp
```

## 自查脚本查什么

`lint_cases.py`：词表（读 `用例习惯.md` 的「自查词表」，可自己加词）、优先级和树形符号、三块的顺序和不重复、缩进、一个步骤只出一个结果。「[提醒]」类词只提醒、只查主体。

## 提醒

- 规则是一个**起点**，是按一位测试同学的习惯提炼的；请按你自己的习惯改 `用例习惯.md`，别指望原样适配。
- 规则文件越长，AI 越可能忽略或打架。新增规则先看是否和已有的重复，写在**一个**文件里。
- AI 写的用例**一定要人审**：对照需求核对遗漏和多余，不确定的找人问。
- `convert_xmind_to_excel.py` 输出的是常见的「用例导入」列（标题/目录/负责人/前置条件/步骤描述/预期结果/关联工作项/优先级/类型/标签），你的平台列不同就改 `create_excel()`。
- `projects/` 下的真实口径默认被 `.gitignore` 排除，避免误把业务数据公开。

## 许可

MIT，见 `LICENSE`。

<div align="center">

# Huizhi AI Lab · About Us
汇智 AI 创新部 · 关于我们

**A small team in China building AI applications — focused on putting AI to work in real scenarios, for everyone. Open source, issues welcome.**

**Lightweight, local-first developer tools & AI-native instrumentation built in pure standard libraries.**

我们是来自中国的AI应用小团队——专注让AI在真实场景中发挥作用，普惠每一个人。开源项目，欢迎交个朋友。

基于纯标准库构建的轻量级、本地优先的开发者工具与AI原生仪表盘。
</div>


