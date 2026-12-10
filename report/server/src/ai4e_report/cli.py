"""报告启动、备份、恢复与停机清理入口；不执行任何VIS服务操作。"""
import argparse
import json
import os
from pathlib import Path


def main():
    """启动兼容原参数；维护命令不读取其他服务凭据或作业目录。"""
    from .infrastructure.config import Settings
    parser = argparse.ArgumentParser(description='Foundry独立科学报告')
    parser.add_argument('--data-root', default=os.getenv('REPORT_DATA'))
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8092)
    commands = parser.add_subparsers(dest='command')
    backup_command = commands.add_parser('backup', help='在线一致备份到新文件')
    backup_command.add_argument('--output', required=True)
    restore_command = commands.add_parser('restore', help='校验恢复到新目录')
    restore_command.add_argument('--archive', required=True)
    restore_command.add_argument('--target', required=True)
    commands.add_parser('gc', help='停机后清理超期软删除和无引用文件')
    args = parser.parse_args()
    if args.command == 'restore':
        from .infrastructure.backup import restore
        print(json.dumps(restore(Path(args.archive), Path(args.target)), ensure_ascii=False))
        return
    if not args.data_root:
        parser.error('必须通过 --data-root 或 REPORT_DATA 指定源码外的数据目录')
    if args.command == 'backup':
        from .infrastructure.backup import backup
        print(json.dumps(backup(Path(args.data_root), Path(args.output)), ensure_ascii=False))
        return
    settings = Settings.from_environment(args.data_root)
    if args.command == 'gc':
        from .service.maintenance import collect
        print(json.dumps(collect(settings), ensure_ascii=False))
        return
    from .service.app import create_app
    import uvicorn
    uvicorn.run(create_app(settings), host=args.host, port=args.port, access_log=False)
