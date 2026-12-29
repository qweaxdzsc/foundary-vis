"""独立可视化应用入口，标准包入口。"""

from __future__ import annotations

import argparse
import os
import ssl
from importlib.util import find_spec
from pathlib import Path


def check_workbench_dependencies() -> None:
    """启动前核对工作台依赖，避免只返回缺模块堆栈或空白 iframe。"""
    required = (
        "trame",
        "trame_vtk",
        "vtk",
        "fastapi",
        "uvicorn",
        "multipart",
        "PIL",
        "imageio",
        "imageio_ffmpeg",
        "httpx",
        "aiohttp",
    )
    missing = [name for name in required if find_spec(name) is None]
    if missing:
        raise RuntimeError(
            "可视化后端缺少依赖："
            + ", ".join(missing)
            + "。请在当前运行环境安装 ai4e-viz；"
            "安装步骤见本包 STANDALONE.md。"
        )


def main() -> None:
    """启动独立API与Trame渲染适配；React工作台由单独前端入口交付。"""
    parser = argparse.ArgumentParser(description="AI4E 可视化工作台")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8091)
    parser.add_argument("--runtime-root", type=Path)
    parser.add_argument("--ssl-certfile", type=Path,
                        default=os.environ.get("AI4E_VIS_SSL_CERTFILE"), help="HTTPS证书链PEM文件")
    parser.add_argument("--ssl-keyfile", type=Path,
                        default=os.environ.get("AI4E_VIS_SSL_KEYFILE"), help="HTTPS私钥PEM文件，仅服务端读取")
    parser.add_argument("--context", type=Path, help="可信来源绑定与任务输出位置 JSON")
    parser.add_argument("--username", help="本次工作台用户，目录授权时必填，也可写入context")
    parser.add_argument("--file-root", action="append", default=[], metavar="名称=绝对目录", help="允许浏览的服务器目录，可重复指定")
    args = parser.parse_args()
    # TLS直接由现有Uvicorn入口终止；不为证书缺失或不匹配静默降级HTTP。
    if bool(args.ssl_certfile) != bool(args.ssl_keyfile):
        parser.error('--ssl-certfile 与 --ssl-keyfile 必须同时提供')
    tls = {}
    if args.ssl_certfile:
        try:
            ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(args.ssl_certfile, args.ssl_keyfile)
        except (OSError, ssl.SSLError):
            parser.error('HTTPS证书链或私钥不可读、格式错误或不匹配')
        tls = {'ssl_certfile': str(args.ssl_certfile), 'ssl_keyfile': str(args.ssl_keyfile)}
    if (args.file_root or args.username) and not args.context:
        parser.error('--username/--file-root 需与 --context 一同指定保存作用域')
    try:
        check_workbench_dependencies()
    except RuntimeError as exc:
        parser.exit(2, str(exc) + "\n")
    if args.runtime_root:
        os.environ["AI4E_VIS_RUNTIME_DIR"] = str(args.runtime_root.resolve())
    import uvicorn
    from ai4e_viz.service.api import app

    if args.context:
        import json

        body = json.loads(args.context.read_text())
        if args.username is not None:
            body['username'] = args.username
        roots = {} if args.file_root else body.get('file_roots')
        for index, entry in enumerate(args.file_root):
            name, separator, path = entry.partition('=')
            if not separator or not name or not path:
                parser.error('--file-root 必须为 名称=绝对目录')
            roots['cli-' + str(index)] = {'name': name, 'path': path}
        if roots is not None:
            body['file_roots'] = roots
        context = app.state.runtime.register(body)
        app.state.default_context_id = context["context_id"]
        print(
            f"API入口：{'https' if tls else 'http'}://{args.host}:{args.port}/",
            flush=True,
        )
    uvicorn.run(app, host=args.host, port=args.port, **tls)


if __name__ == "__main__":
    main()
