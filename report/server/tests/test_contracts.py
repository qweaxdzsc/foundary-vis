"""验证文档身份、相对路径和前向兼容的核心约束。"""
import pytest
from pydantic import ValidationError

from ai4e_report.contracts.document import Document, SourceRef


def test_unknown_element_is_preserved():
    """未知元素可带自己的设置往返，不能保存时静默删除。"""
    raw = {'schema': 1, 'elements': [{'id': 'e1', 'type': 'future-element', 'version': 99, 'settings': {'future': [1, 2]}}]}
    document = Document.model_validate(raw)
    restored = Document.model_validate(document.model_dump(by_alias=True))
    assert restored.elements[0].settings == {'future': [1, 2]}
    assert restored.elements[0].version == 99


@pytest.mark.parametrize('path', ['/etc/passwd', '../case.csv', 'a/../b', 'a//b', 'a\\b', 'a/./b'])
def test_artifact_path_is_relative(path):
    """恶意路径在读取上游前就被拒绝。"""
    with pytest.raises(ValidationError):
        SourceRef(kind='artifact', path=path)


def test_duplicate_and_invalid_layout_rejected():
    """重复身份或越过画布的布局不能成为有效草稿。"""
    with pytest.raises(ValidationError):
        Document.model_validate({'elements': [{'id': 'x', 'type': 'text'}, {'id': 'x', 'type': 'text'}]})
    with pytest.raises(ValidationError):
        Document.model_validate({'elements': [{'id': 'x', 'type': 'text', 'layout': {'x': 10, 'w': 4}}]})


def test_removed_job_does_not_destroy_snapshot_element():
    """已固化元素独立保留，不因左侧移除作业而校验失败。"""
    document = Document.model_validate({'elements': [{'id': 'e1', 'type': 'image', 'jobs': ['removed'], 'snapshots': {'removed': 'snp_1'}}]})
    assert document.snapshot_ids() == {'snp_1'}
