"""图节点函数"""
import json
from langchain_core.messages import HumanMessage, AIMessage

from .state import AgentState
from .llm import create_llm
from .prompt import PLANNER_PROMPT, TOOL_EXECUTOR_PROMPT, REPORTER_PROMPT
from .tools import read_file, write_file, list_directory, search_files, run_command, fetch_url


# 工具映射
TOOLS_MAP = {
    "read_file": read_file,
    "write_file": write_file,
    "list_directory": list_directory,
    "search_files": search_files,
    "run_command": run_command,
    "fetch_url": fetch_url,
}

ALL_TOOLS = [
    read_file,
    write_file,
    list_directory,
    search_files,
    run_command,
    fetch_url,
]


def plan_node(state: AgentState) -> dict:
    """
    Planner 节点：分析用户任务，分解为可执行步骤。

    调用 LLM（不带工具）生成步骤列表。
    """
    print("\n" + "=" * 60)
    print("[Plan Node] 分析任务，生成执行计划...")
    print("=" * 60)

    llm = create_llm()
    prompt = PLANNER_PROMPT.replace("{user_query}", state["user_query"])

    messages = [HumanMessage(content=prompt)]
    response = llm.invoke(messages)
    content = response.content if hasattr(response, 'content') else str(response)

    print(f"LLM 响应:\n{content}")

    # --- 稳健的 JSON 解析 ---
    steps = _parse_plan_json(content)

    if not steps:
        # 降级：整个任务作为一步执行
        print("[Plan Node] 无法解析步骤，降级为单步执行")
        steps = [state["user_query"]]

    print(f"\n[Plan Node] 分解为 {len(steps)} 个步骤:")
    for i, step in enumerate(steps):
        print(f"  {i + 1}. {step}")

    return {
        "plan": steps,
        "current_step": 0,
        "step_results": {},
        "messages": [AIMessage(content=content)],
    }


def _parse_plan_json(content: str) -> list[str]:
    """从 LLM 响应中稳健地解析步骤 JSON 数组。"""
    steps = None
    # 尝试 1：匹配 ```json ... ``` 代码块
    if "```json" in content:
        try:
            section = content.split("```json")[1].split("```")[0].strip()
            steps = json.loads(section).get("steps")
        except (json.JSONDecodeError, IndexError, KeyError):
            pass

    # 尝试 2：匹配 ``` ... ``` 代码块
    if steps is None and "```" in content:
        try:
            section = content.split("```")[1].split("```")[0].strip()
            steps = json.loads(section).get("steps")
        except (json.JSONDecodeError, IndexError, KeyError):
            pass

    # 尝试 3：直接解析整段 JSON
    if steps is None:
        try:
            steps = json.loads(content).get("steps")
        except (json.JSONDecodeError, KeyError):
            pass

    # 验证格式
    if isinstance(steps, list) and len(steps) > 0:
        return [str(s) for s in steps]
    return []


def tool_node(state: AgentState) -> dict:
    """
    Tool Executor 节点：执行当前步骤，调用工具完成任务。
    """
    current_step = state["current_step"]
    plan = state["plan"]
    step_description = plan[current_step]

    print(f"\n{'=' * 60}")
    print(f"[Tool Node] 执行第 {current_step + 1}/{len(plan)} 步: {step_description}")
    print("=" * 60)

    # 构建上下文
    previous_results = state.get("step_results", {})
    context_lines = []
    for step_idx, result in sorted(previous_results.items()):
        truncated = result[:500] + "..." if len(result) > 500 else result
        context_lines.append(f"步骤 {step_idx + 1}: {plan[step_idx]}\n结果: {truncated}")
    context = "\n\n".join(context_lines) if context_lines else "(无，这是第一步)"

    # 构建 prompt 并调用带工具的 LLM
    llm = create_llm()
    agent = llm.bind_tools(ALL_TOOLS)

    prompt = (TOOL_EXECUTOR_PROMPT
              .replace("{current_step_description}", step_description)
              .replace("{context}", context))

    messages = [HumanMessage(content=prompt)]
    response = agent.invoke(messages)

    # 检查工具调用
    content = response.content if hasattr(response, 'content') else str(response)
    tool_result = ""

    if hasattr(response, 'tool_calls') and response.tool_calls:
        for tool_call in response.tool_calls:
            if isinstance(tool_call, dict):
                tool_name = tool_call.get("name")
                tool_args = tool_call.get("args", {})
            else:
                tool_name = getattr(tool_call, 'name', None)
                tool_args = getattr(tool_call, 'args', {})

            print(f"  工具: {tool_name}")
            print(f"  参数: {tool_args}")

            if tool_name in TOOLS_MAP:
                try:
                    tool_result = TOOLS_MAP[tool_name].invoke(tool_args)
                except Exception as e:
                    tool_result = f"工具执行失败: {str(e)}"
                truncated = tool_result[:300] + "..." if len(tool_result) > 300 else tool_result
                print(f"  结果: {truncated}")
            else:
                tool_result = f"未知工具: {tool_name}"
                print(f"  警告: 未知工具 {tool_name}")
    else:
        # LLM 没有调用工具，直接用文本回复作为结果
        tool_result = content
        print(f"  LLM 直接回复: {content[:300]}")

    # 更新 step_results
    step_results = dict(state.get("step_results", {}))
    step_results[current_step] = str(tool_result)

    return {
        "current_step": current_step + 1,
        "step_results": step_results,
        "messages": [AIMessage(content=str(tool_result))],
    }


def report_node(state: AgentState) -> dict:
    """
    Reporter 节点：汇总所有步骤结果，生成最终报告。
    """
    print(f"\n{'=' * 60}")
    print("[Report Node] 生成最终报告...")
    print("=" * 60)

    plan = state["plan"]
    step_results = state.get("step_results", {})

    # 构建步骤结果摘要
    step_summary_lines = []
    for i in range(len(plan)):
        result = step_results.get(i, f"(步骤 {i + 1} 未执行)")
        truncated = result[:400] + "..." if len(result) > 400 else result
        step_summary_lines.append(f"步骤 {i + 1}: {plan[i]}\n结果: {truncated}")

    llm = create_llm()
    plan_summary = "\n".join(f"  {i + 1}. {s}" for i, s in enumerate(plan))
    step_results_text = "\n\n".join(step_summary_lines)

    prompt = (REPORTER_PROMPT
              .replace("{user_query}", state["user_query"])
              .replace("{plan_summary}", plan_summary)
              .replace("{step_results}", step_results_text))

    messages = [HumanMessage(content=prompt)]
    response = llm.invoke(messages)
    final_report = response.content if hasattr(response, 'content') else str(response)

    print(final_report)
    return {
        "final_report": final_report,
        "messages": [AIMessage(content=final_report)],
    }
