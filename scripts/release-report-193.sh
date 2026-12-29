#!/bin/sh
# 只生成本地审阅包，不连接193、不发布、不重启任何服务。
set -eu
[ "$#" -eq 2 ] || [ "$#" -eq 3 ] || { echo '用法: release-report-193.sh <新输出目录> <不可变报告镜像摘要> [隔离安装的viewer目录]' >&2; exit 2; }
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
python3 - "$root" "$1" "$2" "${3:-}" <<'PY'
"""将候选、配置和显式执行脚本复制为可审阅发布包。"""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

root, target, image, viewer = Path(sys.argv[1]), Path(sys.argv[2]).resolve(), sys.argv[3], Path(sys.argv[4]).resolve() if sys.argv[4] else None
if '@sha256:' not in image and not image.startswith('sha256:'):
    raise SystemExit('必须提供不可变镜像摘要')
if target.exists():
    raise SystemExit('输出目录已存在，拒绝覆盖')
metadata = None
sources = [root / 'deploy/compose.report.yaml', root / 'deploy/report.env.example', root / 'deploy/nginx.react.conf', *sorted((root / 'report/release').glob('*.sh'))]
if viewer:
    # 直接将校验过的内容原子安装到审阅目录，不再从可能已变化的来源复制。
    import runpy
    install = runpy.run_path(str(root / 'report/scripts/install-studio-viewer.py'))['install']
    metadata = install(viewer / 'studio-viewer.html', viewer / 'studio-viewer.json', target)
else:
    target.mkdir(parents=True)
for source in sources:
    shutil.copy2(source, target / source.name)
if viewer:
    with (target / 'report.env.example').open('a') as output:
        output.write('\nREPORT_STUDIO_VIEWER_ORIGIN=installed\n')
revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
dirty = bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=root, text=True).strip())
manifest = {'report_revision': revision, 'report_dirty': dirty, 'image': image, 'studio_viewer': metadata, 'studio_viewer_mode': 'installed' if viewer else 'sync', 'deployed': False, 'boundary': '仅本地准备；发布范围、网关和Studio变更另行确认', 'files': {}}
for path in sorted(target.iterdir()):
    manifest['files'][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
(target / 'release.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
print(json.dumps({'prepared': str(target), 'deployed': False, 'report_dirty': dirty}, ensure_ascii=False))
PY
