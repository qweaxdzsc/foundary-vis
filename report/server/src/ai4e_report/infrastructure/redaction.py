"""在持久化前屏蔽凭据和内部地址，不记录被屏蔽的原始值。"""
import ipaddress
import re
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

import yaml

MASK = '[已屏蔽]'
RULE_VERSION = 1
_SENSITIVE = re.compile(r'(^|[_\-.])(password|passwd|secret|token|credential|authorization|cookie|csrf|api[_-]?key|access[_-]?key|private[_-]?key)($|[_\-.])', re.I)
_URL = re.compile(r'https?://[^\s<>"\']+')
_IP = re.compile(r'(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?(?![\w.])')


def sensitive_name(name: str) -> bool:
    """匹配凭据字段，普通指标key和科学参数不应被整项误删。"""
    normalized = re.sub(r'([a-z])([A-Z])', r'\1_\2', name)
    return bool(_SENSITIVE.search(normalized))


def public_text(value: str) -> str:
    """清除URL凭据、私网主机和签名查询，保留普通公开链接。"""
    def replace_url(match):
        """只根据地址本身处理，不请求DNS或网络。"""
        text = match.group()
        try:
            parts = urlsplit(text)
            host = parts.hostname or ''
            try:
                private = not ipaddress.ip_address(host).is_global
            except ValueError:
                private = host == 'localhost' or '.' not in host or host.endswith(('.local', '.internal'))
            if private:
                return MASK
            netloc = host + (':' + str(parts.port) if parts.port else '')
            query = [(key, MASK if sensitive_name(key) or key.lower() in {'signature', 'sig', 'x-amz-signature', 'x-oss-signature'} else item) for key, item in parse_qsl(parts.query, keep_blank_values=True)]
            return urlunsplit((parts.scheme, netloc, parts.path, urlencode(query), parts.fragment))
        except (ValueError, UnicodeError):
            return MASK

    def replace_ip(match):
        """独立私网IP也屏蔽，合法公开IP保持可读。"""
        text = match.group()
        try:
            return MASK if not ipaddress.ip_address(text.split(':')[0]).is_global else text
        except ValueError:
            return text

    return _IP.sub(replace_ip, _URL.sub(replace_url, value))


def redact(value):
    """递归屏蔽结构化字段及环境变量的name/value配对。"""
    if isinstance(value, dict):
        field_name = value.get('name', value.get('key', ''))
        paired_secret = isinstance(field_name, str) and sensitive_name(field_name)
        return {key: MASK if sensitive_name(str(key)) or paired_secret and key == 'value' else redact(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, str):
        return public_text(value)
    return value


def redact_yaml(value: str) -> str:
    """先按YAML结构脱敏；解析失败不把可能含凭据的原文写入快照。"""
    try:
        parsed = yaml.safe_load(value)
    except yaml.YAMLError:
        return '[原文无法安全解析，未保存]'
    return yaml.safe_dump(redact(parsed), allow_unicode=True, sort_keys=False)
