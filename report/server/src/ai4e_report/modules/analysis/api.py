"""无状态 MCP Streamable HTTP 的 JSON 响应模式，网页会话或受限委托均须核验任务权限。"""

import json

from fastapi import APIRouter, Request, Response
from pydantic import ValidationError

from ...infrastructure.errors import ReportError
from ...service.access import Permission
from .contracts import Apply, Discover, Export, Inspect, Query

router = APIRouter(prefix="/report/api/projects/{project}/tasks/{task}/reports/{report_id}", tags=["报告工具"])
TOOLS = {
    "report.discover": Discover,
    "report.query": Query,
    "report.apply": Apply,
    "report.inspect": Inspect,
    "report.export": Export,
}
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")


@router.post("/mcp")
async def mcp(request: Request, access: Permission, report_id: str, body: dict):
    """单请求 JSON-RPC；不接受客户端传入的任务身份、权限或任意工具名。"""
    ident = body.get("id")
    method = body.get("method")
    params = body.get("params", {})
    base = {"jsonrpc": "2.0", "id": ident}
    if (
        body.get("jsonrpc") != "2.0"
        or not isinstance(method, str)
        or not isinstance(params, dict)
        or ("id" in body and type(ident) not in (str, int))
    ):
        return {**base, "error": {"code": -32600, "message": "Invalid Request"}}
    if "id" not in body:
        return Response(status_code=202)
    if method == "initialize":
        version = params.get("protocolVersion")
        result = {
            "protocolVersion": version if version in VERSIONS else VERSIONS[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "foundry-report", "version": "1.0"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {
            "tools": [
                {"name": k, "description": model.__doc__, "inputSchema": model.model_json_schema()}
                for k, model in TOOLS.items()
            ]
        }
    elif method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or name not in TOOLS:
            return {**base, "error": {"code": -32602, "message": "Unknown tool"}}
        try:
            args = TOOLS[name].model_validate(params.get("arguments", {}))
            if name == "report.query" and args.refresh:
                answer = await request.app.state.analysis.execute(
                    name, access, report_id, args, disconnected=request.is_disconnected)
            else:
                answer = await request.app.state.analysis.execute(name, access, report_id, args)
        except ValidationError as error:
            return {
                **base,
                "error": {
                    "code": -32602,
                    "message": "参数不符合工具契约",
                    "data": [{"path": e["loc"], "reason": e["msg"]} for e in error.errors()[:5]],
                },
            }
        except ReportError as error:
            public = {"code": error.code, "message": error.message, "details": error.details}
            return {
                **base,
                "result": {
                    "isError": True,
                    "content": [{"type": "text", "text": json.dumps(public, ensure_ascii=False)}],
                },
            }
        # 兼容 Control 工具解析器，同时保留 REST 和网页原有返回结构。
        answer = dict(answer)
        if name == "report.query":
            if args.refresh:
                answer["status"] = "succeeded"
            elif "id" in answer:
                answer["operation_id"] = answer["id"]
        if name == "report.export":
            answer["export_id"] = answer["id"]
        if name == "report.inspect" and "capture" in answer:
            answer["segments"] = answer["capture"]["segments"]
        image = answer.pop("preview", None)
        if name == "report.export" and answer.get("status") == "succeeded":
            answer["download"] = request.url.path.removesuffix("/mcp") + "/exports/" + answer["id"] + "/file"
        content = [{"type": "text", "text": json.dumps(answer, ensure_ascii=False, separators=(",", ":"))}]
        if image:
            content.append({"type": "image", "mimeType": "image/jpeg", "data": image})
        result = {"content": content, "isError": False}
    else:
        return {**base, "error": {"code": -32601, "message": "Method not found"}}
    return {**base, "result": result}
