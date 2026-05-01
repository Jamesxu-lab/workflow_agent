"""Agent State 定义"""
from typing import TypedDict, Annotated, Sequence
from langchain_core.messages import BaseMessage
import operator


class AgentState(TypedDict):
    """工作流 Agent 的全局状态"""

    # 消息历史（累加模式：新消息追加到末尾）
    messages: Annotated[Sequence[BaseMessage], operator.add]

    # 用户原始任务
    user_query: str

    # 任务计划（由 plan_node 生成的步骤列表）
    plan: list[str]

    # 当前执行步骤索引
    current_step: int

    # 步骤执行结果（key: step_index, value: 工具返回的结果字符串）
    step_results: dict[int, str]

    # 最终报告
    final_report: str
