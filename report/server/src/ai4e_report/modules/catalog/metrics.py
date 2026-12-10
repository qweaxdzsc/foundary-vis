"""提取评估JSON中的显式有限数值，保留完整键路径与单位。"""
import math

from ...infrastructure.errors import ReportError


def evaluation_metrics(value, path='', depth=0):
    """不把字符串、布尔或缺值解释成数字；标量value/unit对象保持单位。"""
    if depth > 32:
        raise ReportError('metrics_nesting_limit', '评估指标结构层级过深，未保存部分数值', 413)
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            raise ReportError('nonfinite_evaluation_metric', '评估指标包含非有限数值，未生成错误摘要', 422)
        return [{'key': path or 'value', 'value': value, 'unit': None}]
    if isinstance(value, dict):
        if isinstance(value.get('value'), (int, float)) and not isinstance(value['value'], bool):
            rows = evaluation_metrics(value['value'], path, depth + 1)
            if isinstance(value.get('unit'), str):
                for row in rows:
                    row['unit'] = value['unit']
            return rows
        return [row for key, item in value.items() for row in evaluation_metrics(item, path + '/' + str(key) if path else str(key), depth + 1)]
    if isinstance(value, list):
        return [row for index, item in enumerate(value) for row in evaluation_metrics(item, f'{path}/{index}', depth + 1)]
    return []
