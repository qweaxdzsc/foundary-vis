"""校验同提交Studio展示包后原子安装到独立Report构建目录。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile


def install(source, metadata, web_root, allow_dirty=False):
    """只接受完整HTML和清单，生产准备拒绝来源不明或未提交的构建。"""
    content = source.read_bytes()
    manifest = json.loads(metadata.read_text())
    if type(manifest.get('protocol')) is not int or manifest['protocol'] != 1 or not re.fullmatch('[a-f0-9]{40}', manifest.get('revision', '')) or manifest.get('sha256') != hashlib.sha256(content).hexdigest():
        raise ValueError('Studio展示包协议、提交或实际摘要不匹配')
    if f'<meta name="studio-revision" content="{manifest["revision"]}">'.encode() not in content[:1024]:
        raise ValueError('Studio展示包页头与清单提交不一致')
    if manifest.get('dirty') is not False and not allow_dirty:
        raise ValueError('展示包包含未提交代码，只能用--allow-dirty做明确隔离验证')
    web_root.mkdir(parents=True, exist_ok=True)
    for name, data in [('studio-viewer.html', content), ('studio-viewer.json', json.dumps(manifest, ensure_ascii=False, indent=2).encode())]:
        descriptor, temporary = tempfile.mkstemp(prefix='.studio-viewer-', dir=web_root)
        try:
            with os.fdopen(descriptor, 'wb') as output:
                output.write(data); output.flush(); os.fsync(output.fileno())
            os.replace(temporary, web_root / name)
        finally:
            Path(temporary).unlink(missing_ok=True)
    return manifest


def main():
    """显式指定构建产物，不从兄弟仓库或网络隐式复制源码。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--html', type=Path, required=True)
    parser.add_argument('--metadata', type=Path, required=True)
    parser.add_argument('--web-root', type=Path, required=True)
    parser.add_argument('--allow-dirty', action='store_true')
    args = parser.parse_args()
    print(json.dumps(install(args.html, args.metadata, args.web_root, args.allow_dirty), ensure_ascii=False))


if __name__ == '__main__':
    main()
