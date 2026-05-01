"""网页工具"""
from langchain_core.tools import tool


@tool
def fetch_url(url: str, timeout: int = 15) -> str:
    """
    抓取网页内容。

    Args:
        url: 要抓取的网页 URL
        timeout: 超时时间（秒），默认 15

    Returns:
        网页文本内容（截取前 5000 字符）
    """
    try:
        import requests
    except ImportError:
        return "错误：需要安装 requests 库: pip install requests"

    try:
        response = requests.get(
            url,
            timeout=timeout,
            headers={
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "WorkflowAgent/0.1.0"
            },
        )
        response.raise_for_status()

        content_type = response.headers.get("Content-Type", "")

        if "text/html" in content_type:
            # 简单提取文本（不依赖 BeautifulSoup）
            html = response.text
            # 去掉 script/style 标签
            import re
            html = re.sub(r'<script[^>]*>.*?</script>', '', html, flags=re.DOTALL | re.IGNORECASE)
            html = re.sub(r'<style[^>]*>.*?</style>', '', html, flags=re.DOTALL | re.IGNORECASE)
            # 去掉 HTML 标签
            text = re.sub(r'<[^>]+>', ' ', html)
            # 压缩空白
            text = re.sub(r'\s+', ' ', text).strip()
        else:
            text = response.text

        # 截取前 5000 字符
        if len(text) > 5000:
            text = text[:5000] + f"\n\n... (内容已截断，完整内容共 {len(text)} 字符)"

        return f"URL: {url}\n状态码: {response.status_code}\n内容:\n{text}"
    except Exception as e:
        return f"错误：抓取失败: {str(e)}"
