"""Checkpoint 管理 - 支持断点续跑"""

import os
import sqlite3
from typing import Optional
from langgraph.checkpoint.memory import MemorySaver


def create_checkpointer(db_path: Optional[str] = None) -> MemorySaver:
    """
    创建 Checkpointer。

    优先使用 SqliteSaver（需安装 langgraph-checkpoint-sqlite），
    降级使用 MemorySaver。

    Args:
        db_path: 数据库路径（仅在 SqliteSaver 模式下使用）

    Returns:
        Checkpointer 实例
    """
    # 尝试使用 SqliteSaver（持久化）
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver
        if db_path is None:
            default_dir = os.path.join(os.path.expanduser("~"), ".workflow-agent")
            os.makedirs(default_dir, exist_ok=True)
            db_path = os.path.join(default_dir, "checkpoints.db")
        conn = sqlite3.connect(db_path, check_same_thread=False)
        return SqliteSaver(conn)
    except ImportError:
        pass

    # 尝试 langgraph-checkpoint-sqlite 独立包
    try:
        from langgraph_checkpoint_sqlite import SqliteSaver
        if db_path is None:
            default_dir = os.path.join(os.path.expanduser("~"), ".workflow-agent")
            os.makedirs(default_dir, exist_ok=True)
            db_path = os.path.join(default_dir, "checkpoints.db")
        return SqliteSaver.from_conn_string(db_path)
    except ImportError:
        pass

    # 降级：内存 Checkpoint（进程重启后丢失）
    return MemorySaver()


def list_checkpoints(db_path: Optional[str] = None) -> list[dict]:
    """
    列出所有已保存的 checkpoint（仅 SqliteSaver 模式有效）。

    Returns:
        checkpoint 信息列表
    """
    if db_path is None:
        default_dir = os.path.join(os.path.expanduser("~"), ".workflow-agent")
        db_path = os.path.join(default_dir, "checkpoints.db")

    if not os.path.exists(db_path):
        return []

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT thread_id, checkpoint_id
            FROM checkpoints
            ORDER BY checkpoint_id DESC
            LIMIT 20
        """)
        rows = cursor.fetchall()

        return [
            {"thread_id": row[0], "checkpoint_id": row[1]}
            for row in rows
        ]
    except sqlite3.OperationalError:
        return []
    finally:
        conn.close()
