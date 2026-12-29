"""验证所有固化来源统一屏蔽敏感配置。"""
import yaml

from ai4e_report.infrastructure.redaction import MASK, redact, redact_yaml


def test_nested_credentials_environment_and_addresses():
    """环境键值对、嵌套设置、内部URI都在落盘前清理。"""
    raw = {'learning_rate': 0.001, 'train/loss': 0.5, 'apiKey': 'private', 'environment': [{'name': 'AWS_SECRET_ACCESS_KEY', 'value': 'not-public'}, {'name': 'CUDA_VERSION', 'value': '12.4'}], 'endpoint': 'http://10.0.1.193:8091/internal', 'public': 'https://user:pass@example.com/asset?token=private', 'host': '192.168.1.3'}
    value = redact(raw)
    assert value['apiKey'] == MASK
    assert value['environment'][0]['value'] == MASK
    assert value['environment'][1]['value'] == '12.4'
    assert value['learning_rate'] == 0.001 and value['train/loss'] == 0.5
    assert value['endpoint'] == MASK and value['host'] == MASK
    assert 'private' not in value['public'] and 'user:pass' not in value['public']


def test_yaml_uses_identical_rules_and_invalid_yaml_is_not_stored():
    """工作流文本不因使用另一种格式逃过敏感字段屏蔽。"""
    result = redact_yaml('parameters:\n  learning_rate: 0.001\n  password: private\n')
    assert yaml.safe_load(result)['parameters'] == {'learning_rate': 0.001, 'password': MASK}
    assert 'private' not in redact_yaml('broken: [ private')
