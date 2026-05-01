"""CLI 入口"""
import argparse
import sys
import uuid

from .state import AgentState
from .graph import build_graph
from .checkpoint import create_checkpointer, list_checkpoints


def main():
    parser = argparse.ArgumentParser(
        description="Workflow Agent - 基于 LangGraph 的任务编排 Agent",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python main.py "分析当前目录的项目结构，列出所有 Python 文件"
  python main.py "创建一个 hello.py 并运行它"
  python main.py "抓取 https://httpbin.org/get 的内容并总结"
  python main.py --resume      # 列出可恢复的 checkpoint
  python main.py --resume <id> # 从指定 checkpoint 恢复执行
        """
    )

    parser.add_argument(
        "task",
        nargs="?",
        help="要执行的任务",
    )

    parser.add_argument(
        "-m", "--model",
        default="qwen3.5-plus",
        help="使用的模型 (默认: qwen3.5-plus)",
    )

    parser.add_argument(
        "-p", "--provider",
        default="qwen",
        choices=["qwen", "kimi"],
        help="LLM 提供商 (默认: qwen)",
    )

    parser.add_argument(
        "--max-steps",
        type=int,
        default=10,
        help="最大执行步骤数 (默认: 10)",
    )

    parser.add_argument(
        "-q", "--quiet",
        action="store_true",
        help="安静模式，不显示详细输出",
    )

    parser.add_argument(
        "--no-checkpoint",
        action="store_true",
        help="禁用 checkpoint 断点续跑",
    )

    parser.add_argument(
        "--resume",
        nargs="?",
        const="list",
        help="从 checkpoint 恢复执行。不带参数列出所有可用 checkpoint，带参数指定 checkpoint_id",
    )

    args = parser.parse_args()

    # 处理 --resume
    if args.resume is not None:
        _handle_resume(args)
        return

    # 检查任务参数
    if not args.task:
        parser.print_help()
        sys.exit(1)

    # 执行任务
    _run_task(args)


def _run_task(args):
    """执行任务"""
    thread_id = str(uuid.uuid4())

    initial_state: AgentState = {
        "messages": [],
        "user_query": args.task,
        "plan": [],
        "current_step": 0,
        "step_results": {},
        "final_report": "",
    }

    print("=" * 60)
    print("Workflow Agent v0.1.0")
    print("=" * 60)
    print(f"任务: {args.task}")
    print(f"模型: {args.provider}/{args.model}")
    print(f"Thread ID: {thread_id}")
    print(f"最大步骤数: {args.max_steps}")

    try:
        graph = build_graph()

        if args.no_checkpoint:
            workflow = graph.compile()
            config = {"configurable": {"thread_id": thread_id}, "recursion_limit": args.max_steps * 3 + 10}
        else:
            checkpointer = create_checkpointer()
            workflow = graph.compile(checkpointer=checkpointer)
            config = {"configurable": {"thread_id": thread_id}, "recursion_limit": args.max_steps * 3 + 10}

        if args.quiet:
            _run_quiet(workflow, initial_state, config)
        else:
            result = workflow.invoke(initial_state, config)

        # 输出最终报告
        if not args.quiet:
            print("\n" + "=" * 60)
            print("执行完成")
            print("=" * 60)
            final_report = result.get("final_report", "无报告")
            print(f"\n{final_report}")

    except KeyboardInterrupt:
        print(f"\n\n任务已中断。可通过以下命令恢复:")
        print(f"  python main.py --resume {thread_id}")
        sys.exit(1)
    except Exception as e:
        print(f"错误: {str(e)}", file=sys.stderr)
        sys.exit(1)


def _run_quiet(workflow, initial_state, config):
    """安静模式执行"""
    try:
        result = workflow.invoke(initial_state, config)
        final_report = result.get("final_report", "")
        if final_report:
            print(final_report)
    except KeyboardInterrupt:
        print("\n任务已中断")
        sys.exit(1)


def _handle_resume(args):
    """处理断点续跑"""
    if args.resume == "list":
        checkpoints = list_checkpoints()
        if not checkpoints:
            print("没有可用的 checkpoint")
            return

        print("可用的 checkpoint:")
        print("-" * 60)
        for cp in checkpoints:
            print(f"  Thread: {cp['thread_id']}")
            print(f"  Checkpoint: {cp['checkpoint_id']}")
            print("-" * 60)
        print(f"\n使用 'python main.py --resume <checkpoint_id>' 恢复执行")
    else:
        print(f"从 checkpoint 恢复: {args.resume}")
        # TODO: 恢复执行逻辑 - LangGraph 的断点续跑需要保持同一个 workflow 实例
        # MVP 版本留到后续实现
        print("恢复功能将在 v0.2.0 中完善")
