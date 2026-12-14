"""向已配置的联网搜索服务发起公开关键词查询。"""

import httpx

from .models import GatewaySearchRequest


async def request_web_search(
    client: httpx.AsyncClient, base_url: str, api_key: str, request: GatewaySearchRequest, *, need_content: bool,
) -> httpx.Response:
    root = base_url.rstrip("/")
    url = root + ("/tools/search" if root.endswith("/v1") else "/v1/tools/search")
    return await client.post(url, headers={"Authorization": f"Bearer {api_key}"}, json={
        "query": request.query.strip(), "count": request.count, "need_content": need_content,
    })


async def request_web_page(client: httpx.AsyncClient, base_url: str, api_key: str, page_url: str) -> httpx.Response:
    root = base_url.rstrip("/")
    url = root + ("/tools/fetch" if root.endswith("/v1") else "/v1/tools/fetch")
    return await client.post(url, headers={"Authorization": f"Bearer {api_key}"}, json={"url": page_url})
