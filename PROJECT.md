# Workflow Agent — 项目实现记录

## 项目概览

| 属性 | 值 |
|------|---|
| 项目名称 | workflow-agent |
| 版本 | v0.1.0 (MVP) |
| 定位 | 基于 LangGraph 的任务编排 Agent |
| 语言 | Python 3.11+ |
| 核心框架 | LangGraph + LangChain |
| LLM 后端 | 千问 (DashScope) / Kimi (Moonshot) |
| 代码规模 | 12 个源文件, 943 行 |
| 父项目 | `code_agent` (基于 ReAct 循环的 CLI 编程助手) |

## 架构对比：从 ReAct 到 StateGraph

```
code_agent (旧)                    workflow-agent (新)
─────────────────                  ──────────────────
while True:                        START
    LLM.think()                    ┌─ plan_node    ← 任务分解
    tool = pick()                  ├─ tool_node    ← 工具执行 ⇄
    result = tool.run()            └─ report_node  ← 生成报告
    if done: break                    END
```

**关键变化**：
- 执行引擎：`while True` 手动循环 → LangGraph `StateGraph` 有向图
- 状态管理：松散的 `messages` 列表 → 强类型 `AgentState(TypedDict)`，带 `Annotated` reducer
- 流程控制：单一线性 → 条件边 (`should_continue`) 决定下一步
- 可恢复性：无 → MemorySaver Checkpointer（可选 SqliteSaver 持久化）

## 项目结构

```
workflow-agent/
├── pyproject.toml              # 项目元数据 + 依赖声明
├── main.py                     # 入口脚本 (python main.py "任务")
├── PLAN.md                     # 原始设计文档
├── PROJECT.md                  # 本文件
├── tests/                      # 测试目录 (待填充)
└── workflow_agent/             # 主包
    ├── __init__.py             # (1 行)
    ├── state.py                # AgentState TypedDict 定义 (26 行)
    ├── graph.py                # StateGraph 组装 (56 行)
    ├── nodes.py                # plan_node / tool_node / report_node (210 行)
    ├── router.py               # should_continue 条件路由 (19 行)
    ├── prompt.py               # 三个节点的 Prompt 模板 (70 行)
    ├── llm.py                  # LLM 客户端封装 (59 行)
    ├── cli.py                  # argparse CLI 入口 (171 行)
    ├── checkpoint.py           # Checkpoint 管理 (82 行)
    └── tools/
        ├── __init__.py         # 工具导出 (13 行)
        ├── file.py             # read/write/list/search (136 行)
        ├── command.py          # run_command (40 行)
        └── web.py              # fetch_url (55 行)
```

### 复用关系

| 文件 | 来源 | 改动 |
|------|------|------|
| `llm.py` | `code_agent/code_agent/llm.py` | 无改动，直接复制 |
| `tools/file.py` | `code_agent/code_agent/tools/file.py` | 无改动，直接复制 |
| `tools/command.py` | `code_agent/code_agent/tools/command.py` | 无改动，直接复制 |
| `cli.py` | `code_agent/code_agent/main.py` | 参考改写，适配 StateGraph 执行模式 |
| `tools/web.py` | — | **新增**，fetch_url 工具 |

## 构建过程

### 第 1 步：项目骨架搭建

创建目录结构、`pyproject.toml`、`main.py`、包初始化文件。
从 `code_agent` 复制 `llm.py`、`tools/file.py`、`tools/command.py`，零改动。
新增 `tools/web.py`，实现 `fetch_url` 工具（requests + 正则提取文本）。

### 第 2 步：StateGraph 核心实现

按以下顺序创建 4 个核心模块：

1. **`state.py`** — 定义 `AgentState(TypedDict)`，六个字段：
   - `messages`（`operator.add` 累加）、`user_query`、`plan`、`current_step`、`step_results`、`final_report`
   - 注：`needs_human_approval` 字段计划中但 MVP 未使用，留到 v0.3.0

2. **`prompt.py`** — 三个 Prompt 模板：
   - `PLANNER_PROMPT`：指导 LLM 将任务分解为 JSON 步骤数组
   - `TOOL_EXECUTOR_PROMPT`：指导 LLM 根据步骤描述 + 上下文选择工具
   - `REPORTER_PROMPT`：指导 LLM 根据执行结果生成结构化报告

3. **`nodes.py`** — 三个图节点函数：
   - `plan_node`：调用 LLM → 解析 JSON → 写入 `plan[]`
   - `tool_node`：读取当前步骤 → 调用 LLM (bind_tools) → 执行工具 → 写入 `step_results`
   - `report_node`：汇总所有步骤结果 → 调用 LLM 生成最终报告

4. **`router.py`** — `should_continue(state) → "tool_node" | "report_node"`

5. **`graph.py`** — 组装 `StateGraph`：
   - `add_node` × 3
   - `set_entry_point("plan_node")`
   - `add_edge("plan_node", "tool_node")`
   - `add_conditional_edges("tool_node", should_continue, ...)`
   - `add_edge("report_node", END)`

### 第 3 步：Checkpoint 断点续跑

实现 `checkpoint.py`，封装多层降级策略：
1. 尝试 `langgraph.checkpoint.sqlite.SqliteSaver`
2. 尝试 `langgraph_checkpoint_sqlite.SqliteSaver`
3. 降级使用 `langgraph.checkpoint.memory.MemorySaver`

### 第 4 步：CLI + Prompt 集成

实现 `cli.py`，支持：
- 位置参数 `task`（任务描述）
- `-m / --model`（模型名）
- `-p / --provider`（qwen / kimi）
- `--max-steps`（最大步骤数）
- `-q / --quiet`（安静模式）
- `--no-checkpoint`（禁用断点续跑）
- `--resume`（列出或恢复 checkpoint）

### 遇到的问题和解决方案

| 问题 | 原因 | 解决方案 |
|------|------|---------|
| `KeyError: '\n  "steps"'` (plan_node) | Prompt 模板中的 JSON `{}` 与 `str.format()` 冲突 | 全部改用 `.replace()` 代替 `.format()` |
| `ModuleNotFoundError: langgraph.checkpoint.sqlite` | LangGraph 1.x 把 SqliteSaver 移到了独立包 | 多层 try/except 降级，默认用 MemorySaver |
| pip 安装超时 | 网络访问 files.pythonhosted.org 超时 | 使用系统已安装包 + `--system-site-packages` venv |

## 验收测试结果

| # | 测试命令 | 步骤数 | 结果 |
|---|---------|--------|------|
| 1 | `"分析当前目录的项目结构，列出所有 Python 文件"` | 1 步 (search_files) | 通过 |
| 2 | `"创建一个 hello.py 文件并运行它"` | 2 步 (write_file → run_command) | 通过 |
| 3 | `"抓取 https://httpbin.org/get 的内容并总结"` | 1 步 (fetch_url) | 通过 |
| 4 | `--resume` 列出 checkpoint | N/A | 通过 |

**测试执行日志摘要 — 测试 2**：
```
[Plan Node] 分解为 2 个步骤:
  1. 调用 write_file 工具，参数 path 为 "hello.py"...
  2. 调用 run_command 工具，参数 command 为 "python hello.py"

[Tool Node] 执行第 1/2 步: 成功写入文件: hello.py
[Tool Node] 执行第 2/2 步: [stdout] hello world from agent [退出码: 0]

[Report Node] 任务圆满完成。生成文件 hello.py，运行输出符合预期。
```

## 使用方式

```bash
cd ~/05-Development/01-Projects/workflow-agent
source .venv/bin/activate

# 基本使用
python main.py "列出当前目录的所有文件"

# 创建文件 + 运行
python main.py "创建一个 hello.py 文件，内容为 print('hello')，然后运行它"

# 网页抓取
python main.py "抓取 https://httpbin.org/get 的内容并总结"

# 指定模型
python main.py -p kimi -m kimi "你的任务"

# 安静模式
python main.py -q "你的任务"

# 查看 checkpoint
python main.py --resume
```

## 待办事项

### v0.2.0 — 功能增强

| # | 待办 | 说明 | 涉及模块 |
|---|------|------|---------|
| 1 | **并行工具调用** | tool_node 中一次 LLM 调用返回多个 tool_call 时并行执行 | `nodes.py` `graph.py` |
| 2 | **动态重规划** | 工具执行失败时触发 replan_node，重新分解剩余步骤 | `nodes.py` `router.py` |
| 3 | **Python 沙箱执行** | 新增 `tools/python.py`：安全的 Python 代码执行（限制 import、超时控制） | `tools/python.py` |
| 4 | **Checkpoint 恢复完善** | `--resume <id>` 实现真正的中断恢复，保持同一 workflow 实例 | `cli.py` `checkpoint.py` |
| 5 | **单元测试** | `tests/test_graph.py`：测试 StateGraph 各节点独立逻辑 | `tests/` |

### v0.3.0 — 进阶特性

| # | 待办 | 说明 |
|---|------|------|
| 6 | **Human-in-the-loop** | 在 plan_node 后插入审批节点，危险操作前暂停等待确认 |
| 7 | **流式输出** | 使用 `workflow.stream()` 逐节点推送进度，替代 print 日志 |
| 8 | **工具注册机制** | 通过配置文件注册自定义工具，无需改代码 |

### 阶段二 — Tool Orchestrator

| # | 待办 | 说明 |
|---|------|------|
| 9 | **动态工具路由** | 根据任务类型自动选择工具集，而非始终绑定全部 6 个工具 |
| 10 | **工具链串联** | 前一个工具的输出自动映射为下一个工具的输入参数 |
| 11 | **错误恢复策略** | 可配置的重试/跳过/降级策略 |

### 阶段三 — Multi-Agent System

| # | 待办 | 说明 |
|---|------|------|
| 12 | **Supervisor + Worker 架构** | 一个调度 Agent + 多个专职 Worker Agent |
| 13 | **Agent 间通信** | 基于 LangGraph Send API 实现消息传递 |
| 14 | **共享状态池** | 多 Agent 可读写的全局状态，带并发控制 |

## 依赖清单

```
langchain >= 0.3.0        # LLM 抽象层
langchain-openai >= 0.2.0 # OpenAI 兼容客户端
langgraph >= 0.2.0        # 状态图引擎
openai >= 1.0.0           # OpenAI SDK
requests >= 2.31.0        # HTTP 请求 (web tool)
```

## 开发环境

- **Python**: 3.11.9 (系统安装)
- **虚拟环境**: `.venv` (使用 `--system-site-packages` 访问系统已安装包)
- **平台**: macOS (Intel x86_64)
- **LLM API**: 千问 DashScope (`DASHSCOPE_API_KEY` 环境变量)
