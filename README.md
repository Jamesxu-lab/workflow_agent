# Workflow Agent

> 基于 LangGraph 的任务编排 Agent — 从"单步工具调用"到"图状态机工作流"的进化

## 开发故事

这个项目的起点是 [code_agent](https://github.com/Jamesxu-lab/code_agent) — 一个基于 ReAct 模式的 CLI 编程助手，核心逻辑是一个 `while True` 循环：LLM 思考 → 调用工具 → 观察结果 → 再思考，直到任务完成。

在实际使用中，ReAct 循环暴露出几个问题：

- **流程不可控**：LLM 自主决定何时结束，面对复杂任务容易过早终止或无限循环
- **状态不可见**：只有一串 messages 列表，无法知道任务处在哪个阶段
- **中断无法恢复**：Ctrl+C 后所有进度丢失，必须从头开始
- **无法做任务分解**：所有决策都在"当下"做出，缺乏全局规划视角

于是有了 workflow-agent — 用 **LangGraph StateGraph** 替换线性 ReAct 循环，引入显式的三阶段工作流：

```
Planner（分解任务） → Tool（逐步执行） ⇄ Reporter（生成报告）
```

这个项目也是我在 Agent 技术方向探索的**阶段一**项目：从传统 ReAct 到图状态机的基础升级。后续还会构建 Tool Orchestrator（通用工具编排引擎）和 Multi-Agent System（多 Agent 协作系统）。

## 项目用处

| 场景 | 示例 |
|------|------|
| **文件批处理** | "找出所有超过 100 行的 Python 文件，在每个文件头部加上作者注释" |
| **项目初始化** | "创建一个 Flask 项目骨架，包含 app.py、requirements.txt 和基础路由" |
| **信息采集** | "抓取 3 个目标网页，提取标题和发布日期，汇总到一个 json 文件中" |
| **开发辅助** | "列出当前项目的所有测试文件，运行它们，把失败的测试整理成报告" |

本质上，workflow-agent 是一个**把你的自然语言任务描述自动分解、逐步执行、汇总报告的 CLI 工具**。

## 主要面向对象

- **AI Agent 学习者**：想理解从 ReAct 到 LangGraph 的进化路径，这个项目提供了一个清晰的对比案例
- **Python 开发者**：希望在日常工作中用自然语言驱动批处理任务
- **Agent 技术探索者**：以此为基础项目，快速验证工作流编排、工具链串联等想法

## 快速开始

### 环境要求

- Python 3.10+
- 千问 API Key（[DashScope](https://dashscope.console.aliyun.com/)）或 Kimi API Key（[Moonshot](https://platform.moonshot.cn/)）

### 安装

```bash
git clone git@github.com:Jamesxu-lab/workflow_agent.git
cd workflow_agent
python3 -m venv .venv
source .venv/bin/activate
pip install langchain langchain-openai langgraph openai requests
```

### 配置 API Key

```bash
# 千问（推荐）
export DASHSCOPE_API_KEY="your-api-key"

# 或 Kimi
export KIMI_API_KEY="your-api-key"
```

### 运行

```bash
# 基本使用
python main.py "列出当前目录的所有文件"

# 多步骤任务
python main.py "创建一个 hello.py 文件，内容为 print('hello')，然后运行它"

# 网页抓取
python main.py "抓取 https://httpbin.org/get 的内容并总结"

# 指定模型和提供商
python main.py -p kimi -m kimi "你的任务"

# 安静模式（只输出最终报告）
python main.py -q "你的任务"
```

### 执行流程示例

```
$ python main.py "创建一个 hello.py 并运行它"

============================================================
[Plan Node] 分解为 2 个步骤:
  1. 调用 write_file 写出 hello.py
  2. 调用 run_command 运行 python hello.py

[Tool Node] 第 1/2 步... 成功写入文件: hello.py
[Tool Node] 第 2/2 步... stdout: hello world from agent (exit: 0)

[Report Node] 任务圆满完成
============================================================
```

## 架构

```
START → plan_node → tool_node ⇄ router → report_node → END
```

三个图节点各司其职：

| 节点 | 职责 | LLM 模式 |
|------|------|---------|
| `plan_node` | 将自然语言任务分解为可执行步骤列表 | 纯思考（不带工具） |
| `tool_node` | 选择合适工具执行当前步骤，传入上下文 | 带工具调用 |
| `report_node` | 汇总所有步骤结果，生成结构化报告 | 纯思考（不带工具） |

`router` 判断当前步骤索引是否 < plan 长度，决定继续 `tool_node` 还是进入 `report_node`。

## 工具清单

| 工具 | 功能 |
|------|------|
| `read_file` | 读取文件内容 |
| `write_file` | 写入内容到文件 |
| `list_directory` | 列出目录内容 |
| `search_files` | 按模式搜索文件 |
| `run_command` | 执行 shell 命令 |
| `fetch_url` | 抓取网页内容 |

## 项目结构

```
workflow_agent/          # 主包
├── cli.py               # CLI 入口
├── graph.py             # StateGraph 组装
├── state.py             # AgentState 定义
├── nodes.py             # 三个图节点
├── router.py            # 条件路由
├── checkpoint.py        # 断点续跑
├── prompt.py            # Prompt 模板
├── llm.py               # LLM 客户端
└── tools/               # 工具模块
    ├── file.py
    ├── command.py
    └── web.py
```

## 后续计划

- **v0.2.0**：并行工具调用、动态重规划、Python 沙箱执行
- **v0.3.0**：Human-in-the-loop 审批、流式输出、工具注册机制
- **阶段二**：Tool Orchestrator — 通用工具编排引擎
- **阶段三**：Multi-Agent System — 多 Agent 协作

## License

MIT
