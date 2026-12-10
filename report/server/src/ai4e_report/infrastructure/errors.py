"""用稳定错误码在业务和HTTP之间交接失败，不传递内部凭据。"""


class ReportError(Exception):
    """携带可公开的失败码及有限结构化信息。"""

    def __init__(self, code: str, message: str, status: int = 400, **details):
        """保存显式安全信息，异常底层文本不自动进入响应。"""
        super().__init__(code)
        self.code = code
        self.message = message
        self.status = status
        self.details = details
