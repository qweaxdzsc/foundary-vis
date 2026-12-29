"""对两提供方实际导出的数据包逐项核对；不替代真实任务目录覆盖验收。"""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile


def read_package(path):
    """先核验ZIP清单与字节，再读取已固定科学内容，不相信摘要声明本身。"""
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(set(names)) != len(names):
            raise ValueError('数据包包含重复文件')
        manifest = json.loads(archive.read('manifest.json'))
        if set(names) != {*manifest, 'manifest.json'}:
            raise ValueError('数据包文件与清单不一致')
        for name, metadata in manifest.items():
            content = archive.read(name)
            if len(content) != metadata['size'] or hashlib.sha256(content).hexdigest() != metadata['sha256']:
                raise ValueError('数据包文件摘要不匹配：' + name)
        package = json.loads(archive.read('report.json'))
        result = {}
        for snapshot in package['snapshots'].values():
            provenance, data = snapshot['provenance'], dict(snapshot['data'])
            sources = provenance.get('sources', [])
            normalized = [{key: source.get(key) for key in ['kind', 'step_id', 'call_path', 'case', 'key', 'path', 'visualization_id', 'revision', 'step']} for source in sources]
            identity = json.dumps([provenance.get('version_id'), provenance.get('run_id'), data['kind'], normalized], sort_keys=True, ensure_ascii=False)
            files = []
            for item in data.pop('files', []):
                content = archive.read('media/' + snapshot['id'] + '/' + item['name'])
                if hashlib.sha256(content).hexdigest() != item['sha256']:
                    raise ValueError('快照媒体摘要不匹配')
                files.append({'media_type': item['media_type'], 'sha256': hashlib.sha256(content).hexdigest(), 'size': len(content)})
            # 提供方的文件名、解析提示和追踪编号不是科学值；完整点、表格和几何配置仍逐项比较。
            for key in ['note', 'parsed', 'poster']:
                data.pop(key, None)
            if 'series' in data:
                data['series'] = [{key: value for key, value in line.items() if key not in {'tracking_run_id', 'attempt'}} for line in data['series']]
            value = {'data': data, 'files': sorted(files, key=lambda item: (item['media_type'], item['sha256']))}
            if identity in result and result[identity] != value:
                raise ValueError('同一逻辑素材包含多个不一致快照，请分别导出固定比较样本')
            result[identity] = value
        return result


def compare(left, right):
    """目录身份之外逐值核对完整科学内容，浮点不设置掩盖差异的容差。"""
    missing = sorted(set(left) - set(right))
    extra = sorted(set(right) - set(left))
    changed = []
    for key in sorted(set(left) & set(right)):
        if json.dumps(left[key], sort_keys=True, allow_nan=False) != json.dumps(right[key], sort_keys=True, allow_nan=False):
            changed.append(key)
    return {'selected_content_equal': not (missing or extra or changed), 'left_count': len(left), 'right_count': len(right), 'missing': missing, 'extra': extra, 'changed': changed, 'switch_authorized': False, 'limits': '只核对两份实际导出包的已选素材；Control全任务/多成员/运行中范围、固定可视化修订、相对路径和内容可读仍须逐项真实验收。本工具不切换配置或删除bridge。'}


def main():
    """接收明确的本地数据包，不读取凭据、不访问尚未交付的Control接口。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bridge_zip', type=Path)
    parser.add_argument('control_zip', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = compare(read_package(args.bridge_zip), read_package(args.control_zip))
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit(0 if result['selected_content_equal'] else 1)


if __name__ == '__main__':
    main()
