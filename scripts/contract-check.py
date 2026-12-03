"""从后端唯一模型生成HTTP与渲染快照，或只读检查契约漂移。"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {'openapi': ROOT / 'contracts/openapi.json', 'rendering': ROOT / 'contracts/rendering.json'}


def backend_contracts() -> dict:
    """在临时运行根导入后端，防止契约生成初始化真实数据库。"""
    with tempfile.TemporaryDirectory(prefix='vis-contract-') as temporary:
        environment = {**os.environ, 'PYTHONPATH': str(ROOT / 'server/src'),
                       'AI4E_VIS_RUNTIME_DIR': temporary, 'AI4E_VIS_DB_PATH': temporary + '/db.sqlite3',
                       'QODER_ASSET_DB': temporary + '/db.sqlite3',
                       'QODER_SPEC_DB': temporary + '/db.sqlite3',
                       'QODER_REPORT_DB': temporary + '/db.sqlite3',
                       'QODER_UPLOAD_DIR': temporary + '/uploads'}
        code = ('import json; from ai4e_viz.service.api import app; '
                'from ai4e_viz.service.rendering import protocol_capabilities; '
                'print(json.dumps({"openapi":app.openapi(),"rendering":protocol_capabilities()},ensure_ascii=False))')
        return json.loads(subprocess.check_output([sys.executable, '-P', '-c', code], env=environment, text=True))


def main() -> None:
    """仅显式write更新契约；check检测差异且不覆盖快照。"""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--write', action='store_true')
    mode.add_argument('--check', action='store_true')
    args = parser.parse_args()
    contracts = backend_contracts()
    different = []
    for name, target in TARGETS.items():
        rendered = json.dumps(contracts[name], ensure_ascii=False, sort_keys=True, indent=2) + '\n'
        if args.write:
            target.parent.mkdir(exist_ok=True)
            target.write_text(rendered)
            print(f'已生成 {target.relative_to(ROOT)}')
        elif not target.is_file() or target.read_text() != rendered:
            different.append(name)
    if different:
        raise SystemExit('契约漂移：' + ','.join(different) + '；先评审模型差异，再显式生成快照与前端客户端。')
    if args.check:
        print('HTTP与渲染契约均与后端唯一模型一致')


if __name__ == '__main__':
    main()
