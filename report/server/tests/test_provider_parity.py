"""提供方对照使用正式ZIP格式，篡改字节或科学内容必须失败。"""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import zipfile

import pytest
from ai4e_report.modules.exports.freeze import zip_package

script = Path(__file__).resolve().parents[2] / 'scripts' / 'provider-parity.py'
spec = importlib.util.spec_from_file_location('report_provider_parity', script)
parity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parity)


def package(value=1):
    """来自正式数据包构造器的全点曲线与媒体，逻辑身份不依赖快照ID。"""
    return {'snapshots': {'s1': {'id': 's1', 'provenance': {'version_id': 'v', 'run_id': 'r', 'sources': [{'kind': 'metric', 'key': 'loss'}]}, 'data': {'kind': 'metric-curve', 'series': [{'key': 'loss', 'points': [{'step': 0, 'value': value}, {'step': 0, 'value': 2}]}], 'files': [{'name': 'image.png', 'media_type': 'image/png', 'sha256': hashlib.sha256(b'pixel-sample').hexdigest()}]}}}}


def test_same_export_and_scientific_difference(tmp_path):
    """相同ZIP成功；重复step中的一个值改变也必须报告差异。"""
    left, right = tmp_path / 'left.zip', tmp_path / 'right.zip'
    left.write_bytes(zip_package(package(), b'<html>sample</html>', {'s1/image.png': b'pixel-sample'}))
    assert parity.compare(parity.read_package(left), parity.read_package(left))['selected_content_equal']
    right.write_bytes(zip_package(package(1.001), b'<html>sample</html>', {'s1/image.png': b'pixel-sample'}))
    result = parity.compare(parity.read_package(left), parity.read_package(right))
    assert not result['selected_content_equal'] and len(result['changed']) == 1 and not result['switch_authorized']


@pytest.mark.parametrize('failure', ['tamper', 'missing'])
def test_incomplete_or_tampered_export_rejected(tmp_path, failure):
    """即便元数据仍声明原摘要，缺文件和修改字节均不能当作内容相等。"""
    content = zip_package(package(), b'<html>sample</html>', {'s1/image.png': b'pixel-sample'})
    target = tmp_path / 'bad.zip'
    with zipfile.ZipFile(io.BytesIO(content)) as source, zipfile.ZipFile(target, 'w') as output:
        for name in source.namelist():
            if failure == 'missing' and name == 'media/s1/image.png':
                continue
            output.writestr(name, b'tampered' if failure == 'tamper' and name == 'media/s1/image.png' else source.read(name))
    with pytest.raises(ValueError):
        parity.read_package(target)
