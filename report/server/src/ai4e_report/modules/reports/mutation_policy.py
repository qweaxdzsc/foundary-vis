"""委托编辑的风险判定，覆盖整稿保存和增量编辑，拒绝清空已有内容。"""

from ...infrastructure.errors import ReportError


def check_replacement(current, updated):
    """允许局部可回溯修改。移除全部原元素须先由可信用户确认。"""
    before = {item["id"] for item in current["document"]["elements"]}
    after = {item.id for item in updated.elements}
    if before and not before.intersection(after):
        raise ReportError("confirmation_required", "清空或整体替换报告内容需要人工确认", 403)
