"""命令执行工具"""
import subprocess
from langchain_core.tools import tool


@tool
def run_command(command: str, shell: bool = True, timeout: int = 60) -> str:
    """
    执行 shell 命令。

    Args:
        command: 要执行的命令
        shell: 是否使用 shell 模式，默认 True
        timeout: 超时时间（秒），默认 60

    Returns:
        命令执行的输出（stdout + stderr）
    """
    try:
        result = subprocess.run(
            command,
            shell=shell,
            capture_output=True,
            text=True,
            timeout=timeout,
        )

        output = ""
        if result.stdout:
            output += f"[stdout]\n{result.stdout}"
        if result.stderr:
            output += f"\n[stderr]\n{result.stderr}"

        output += f"\n[退出码: {result.returncode}]"

        return output
    except subprocess.TimeoutExpired:
        return f"错误：命令超时（{timeout}秒）: {command}"
    except Exception as e:
        return f"错误：执行失败: {str(e)}"
