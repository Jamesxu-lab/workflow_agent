# Workflow Agent — 项目结构与 MVP 计划

## 一、项目定位

将现有 `code_agent` 从**线性的 ReAct 循环**升级为**结构化的图状态机工作流**。

| 对比维度 | code_agent（现状） | workflow-agent（目标） |
|----------|-------------------|----------------------|
| 执行引擎 | `while True` 循环 | `StateGraph` 有向图 |
| 流程控制 | 单一顺序 | 分支 / 并行 / 回退 / 条件 |
| 状态管理 | `messages` 列表 | 强类型 `State` dict |
| 可恢复性 | 无 | SQLite Checkpointer 断点续跑 |
| 工具编排 | 串联调用 | 并行调度 + 依赖分析 |
| 可观测性 | print 打日志 | Structured log + 节点级状态追踪 |

## 二、项目目录结构

```
workflow-agent/
├── pyproject.toml                 # 项目元数据 + 依赖
├── main.py                        # 入口脚本 (python main.py)
├── PLAN.md                        # 本文件
├── workflow_agent/                # 主包
│   ├── __init__.py
│   ├── cli.py                     # CLI 入口 (argparse)
│   ├── graph.py                   # ★ 核心：StateGraph 定义
│   ├── state.py                   # ★ 核心：State / Schema 定义
│   ├── nodes.py                   # 图节点函数（工具执行节点等）
│   ├── router.py                  # 条件路由（决定下一步走哪个节点）
│   ├── checkpoint.py              # SQLite Checkpointer 封装
│   │
│   ├── llm.py                     # LLM 客户端（从 code_agent 复用，不变）
│   ├── prompt.py                  # Prompt 模板（改造为图节点模式）
│   │
│   └── tools/                     # 工具模块（从 code_agent 复用 + 新增）
│       ├── __init__.py
│       ├── file.py                # 复用：read_file, write_file, list_directory, search_files
│       ├── command.py             # 复用：run_command
│       ├── web.py                 # ★ 新增：fetch_url（网页抓取）
│       └── python.py              # ★ 新增：run_python_code（沙箱执行）
│
└── tests/                         # 测试
    ├── test_graph.py
    └── test_tools.py
```

### 复用清单

| 来源 (code_agent) | 目标 (workflow-agent) | 方式 |
|-------------------|----------------------|------|
| `code_agent/llm.py` | `workflow_agent/llm.py` | 直接复制，不改 |
| `code_agent/tools/file.py` | `workflow_agent/tools/file.py` | 直接复制，不改 |
| `code_agent/tools/command.py` | `workflow_agent/tools/command.py` | 直接复制，不改 |
| `code_agent/main.py` (CLI 骨架) | `workflow_agent/cli.py` | 参考改写 |
| `pyproject.toml` 依赖项 | `pyproject.toml` | 参考 + 添加 `langgraph` |

### 新增项

| 模块 | 用途 | 复杂度 |
|------|------|--------|
| `state.py` | 定义 AgentState TypedDict，是整个图的"数据结构" | 低 |
| `graph.py` | 用 StateGraph 构建有向图，定义节点和边 | 中 |
| `nodes.py` | 各个节点的执行逻辑（plan_node / tool_node / report_node） | 中 |
| `router.py` | `should_continue()` 条件函数，决定工具调用后走哪条边 | 低 |
| `checkpoint.py` | 封装 SqliteSaver，实现断点续跑 | 低 |
| `tools/web.py` | fetch_url 工具，让 Agent 能抓取网页信息 | 低 |
| `tools/python.py` | 安全的 Python 代码执行沙箱 | 中 |

## 三、核心架构：StateGraph 设计

### 3.1 State 定义 (`state.py`)

```python
from typing import TypedDict, Annotated, Sequence
from langchain_core.messages import BaseMessage
import operator

class AgentState(TypedDict):
    # 消息历史（累加模式，新消息追加到末尾）
    messages: Annotated[Sequence[BaseMessage], operator.add]

    # 任务计划（由 plan_node 生成）
    plan: list[str]

    # 当前执行步骤索引
    current_step: int

    # 步骤执行结果（key: step_index, value: result_str）
    step_results: dict[int, str]

    # 最终报告
    final_report: str

    # 是否需要人工确认（安全操作前的闸门）
    needs_human_approval: bool
```

### 3.2 图结构 (`graph.py`)

```
            ┌─────────────┐
            │   START     │
            └──────┬──────┘
                   │
                   ▼
            ┌─────────────┐
            │  plan_node  │  模型分析任务 → 分解为步骤列表
            └──────┬──────┘
                   │
                   ▼
            ┌─────────────┐
            │  tool_node  │  执行当前步骤 → 调用工具
            └──────┬──────┘
                   │
                   ▼
         ┌────────────────────┐
         │  should_continue   │  条件路由
         │  (router)          │
         └──┬────────┬────────┘
            │        │
   还有步骤  │        │  全部完成
            │        │
            ▼        ▼
    tool_node    ┌─────────────┐
    (循环)       │ report_node │  汇总结果 → 生成最终报告
                 └──────┬──────┘
                        │
                        ▼
                 ┌─────────────┐
                 │    END      │
                 └─────────────┘
```

### 3.3 节点职责

#### Plan Node
```
输入：用户任务描述
处理：
  1. 构造 prompt："将以下任务分解为可执行步骤，每步对应一个工具调用"
  2. 调用 LLM（不带工具），获取步骤列表
  3. 解析为 list[str]，写入 state["plan"]
输出：更新后的 state
```

#### Tool Node
```
输入：state（含 plan + current_step + messages）
处理：
  1. 取出 plan[current_step]，构造工具调用 prompt
  2. 调用 LLM（带工具），获取 tool_call
  3. 执行工具，结果写入 step_results[current_step]
  4. current_step += 1
输出：更新后的 state
```

#### Report Node
```
输入：state（含 plan + all step_results）
处理：
  1. 构造 prompt："根据以下执行结果生成任务完成报告"
  2. 调用 LLM 生成结构化报告
  3. 写入 state["final_report"]
输出：更新后的 state
```

#### Router (`should_continue`)
```python
def should_continue(state: AgentState) -> str:
    if state["current_step"] < len(state["plan"]):
        return "tool_node"    # 还有步骤，继续执行
    return "report_node"      # 全部完成，生成报告
```

## 四、MVP 范围（v0.1.0）

### 目标功能

1. **单任务串行执行**：接受一个自然语言任务，Planner 拆解 → Tool 逐步执行 → Reporter 生成报告
2. **自带 6 个工具**：4 个文件工具 + 命令执行 + 网页抓取
3. **CLI 使用方式**：与 code_agent 相同体验，一行命令搞定
4. **Checkpoint 恢复**：中断后可从中断点继续

### MVP 不做的（留到后续版本）

- 并行工具调用（v0.2.0）
- 动态重规划（v0.2.0）
- Human-in-the-loop 审批节点（v0.3.0）
- 流式输出（v0.3.0）
- Python 沙箱执行工具（v0.2.0）

### 验收标准

| # | 场景 | 预期结果 |
|---|------|---------|
| 1 | `"分析当前目录的项目结构，列出所有 Python 文件"` | Plan 2-3 步，工具执行成功，生成结构化报告 |
| 2 | `"创建一个 hello.py 文件并运行它"` | 分步执行，文件创建 + 命令执行都成功 |
| 3 | Ctrl+C 中断后重新运行 `--resume` | 从中断点继续，不重复已完成步骤 |
| 4 | `"抓取 example.com 并提取标题"` | web tool 成功获取，报告包含页面标题 |

## 五、分步实施计划

### 第 1 步：搭建项目骨架 (MVP 基础)

要创建的文件：
- `pyproject.toml` — 项目元数据 + 依赖
- `main.py` — 入口脚本
- `workflow_agent/__init__.py`
- `workflow_agent/llm.py` — 从 code_agent 复制
- `workflow_agent/tools/__init__.py`
- `workflow_agent/tools/file.py` — 从 code_agent 复制
- `workflow_agent/tools/command.py` — 从 code_agent 复制
- `workflow_agent/tools/web.py` — 新增 fetch_url 工具

### 第 2 步：实现 StateGraph 核心 (MVP 核心)

要创建的文件：
- `workflow_agent/state.py` — AgentState TypedDict
- `workflow_agent/nodes.py` — plan_node / tool_node / report_node
- `workflow_agent/router.py` — should_continue 条件函数
- `workflow_agent/graph.py` — 组装 StateGraph

### 第 3 步：实现 Checkpoint 中断恢复 (MVP 可选增强)

要创建的文件：
- `workflow_agent/checkpoint.py` — SqliteSaver 封装

### 第 4 步：实现 CLI + Prompt (MVP 入口)

要创建的文件：
- `workflow_agent/prompt.py` — 图节点用的 prompt 模板
- `workflow_agent/cli.py` — argparse CLI 入口

### 第 5 步：端到端测试

```bash
# 测试 1：文件分析任务
python main.py "分析当前目录的项目结构，列出所有 Python 文件"

# 测试 2：文件创建 + 运行任务
python main.py "创建一个 hello.py 文件，内容为 print('hello world')，然后运行它"

# 测试 3：网页抓取任务
python main.py "抓取 https://httpbin.org/get 的内容并总结"

# 测试 4：断点续跑
python main.py --resume abc123  # 从 checkpoint ID 恢复
```

## 六、依赖 (`pyproject.toml`)

```toml
[project]
name = "workflow-agent"
version = "0.1.0"
description = "基于 LangGraph 的工作流 Agent - 自动化任务编排"
requires-python = ">=3.10"
dependencies = [
    "langchain>=0.3.0",
    "langchain-openai>=0.2.0",
    "langgraph>=0.2.0",       # ★ 新增
    "openai>=1.0.0",
    "requests>=2.31.0",        # ★ 新增：web tool 依赖
]

[project.scripts]
workflow-agent = "workflow_agent.cli:main"
```

## 七、与后续阶段的衔接

```
workflow-agent (v0.1.0)          ← MVP：串行图状态机
    │
    ├── v0.2.0: 并行工具调用 + 动态重规划 + Python 沙箱
    │
    ▼
tool-orchestrator (v0.1.0)       ← 阶段二：通用工具编排引擎
    │                               动态路由 / 工具链串联 / 错误恢复
    │
    ▼
multi-agent-system (v0.1.0)      ← 阶段三：多 Agent 协作
                                    Supervisor + Workers + 消息传递
```

每个阶段的项目都是独立运行、可演示的 CLI 工具，同时为下一阶段积累模块和经验。
