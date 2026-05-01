"""StateGraph 组装"""

from langgraph.graph import StateGraph, END

from .state import AgentState
from .nodes import plan_node, tool_node, report_node
from .router import should_continue


def build_graph() -> StateGraph:
    """
    构建工作流 Agent 的状态图。

    图结构:
        START → plan_node → tool_node → [条件路由]
                            ↑             │
                            └── 还有步骤 ─┘
                                          │
                                    全部完成
                                          │
                                          ▼
                                     report_node → END
    """
    graph = StateGraph(AgentState)

    # 添加节点
    graph.add_node("plan_node", plan_node)
    graph.add_node("tool_node", tool_node)
    graph.add_node("report_node", report_node)

    # 设置入口
    graph.set_entry_point("plan_node")

    # 添加边
    graph.add_edge("plan_node", "tool_node")

    # tool_node 后的条件路由
    graph.add_conditional_edges(
        "tool_node",
        should_continue,
        {
            "tool_node": "tool_node",
            "report_node": "report_node",
        },
    )

    # report_node 后结束
    graph.add_edge("report_node", END)

    return graph


def create_workflow():
    """创建工作流实例（编译后的图）"""
    graph = build_graph()
    return graph.compile()
