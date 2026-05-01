"""条件路由函数"""

from .state import AgentState


def should_continue(state: AgentState) -> str:
    """
    决定图执行的下一个节点。

    Returns:
        "tool_node" 如果还有步骤需要执行
        "report_node" 如果所有步骤已完成
    """
    current_step = state.get("current_step", 0)
    plan = state.get("plan", [])

    if current_step < len(plan):
        return "tool_node"
    return "report_node"
