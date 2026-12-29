"""下游 HTTP 客户端的请求身份隔离。"""


async def isolate_bearer(request):
    """httpx 合并客户端 Cookie 后，委托请求仍不得附带存量网页凭据。"""
    if 'authorization' in request.headers:
        for name in ('cookie', 'x-csrf-token', 'x-control-token', 'x-delegation-service'):
            request.headers.pop(name, None)
