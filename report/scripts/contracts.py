"""从后端真实模型和装配生成契约，不请求上游服务。"""
import argparse
import asyncio
import json
from pathlib import Path
import sys
import tempfile


def main():
    """写入或比较可重建契约，检查模式不改文件。"""
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / 'server/src'))
    from ai4e_report.contracts import Document
    from ai4e_report.infrastructure.config import Settings
    from ai4e_report.service.app import create_app

    with tempfile.TemporaryDirectory(prefix='report-contract-') as directory:
        app = create_app(Settings(data_root=Path(directory), control_url='https://control.invalid/api/v1', public_origin='https://studio.invalid'))
        outputs = {'openapi.json': app.openapi(), 'report-document.schema.json': Document.model_json_schema(by_alias=True)}
        asyncio.run(app.state.control.close())
    changed = []
    for name, value in outputs.items():
        path = root / 'contracts' / name
        content = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n'
        if args.check:
            if not path.exists() or path.read_text() != content:
                changed.append(name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
    if changed:
        raise SystemExit('契约需更新：' + '、'.join(changed))


if __name__ == '__main__':
    main()
