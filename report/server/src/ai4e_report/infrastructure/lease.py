"""POSIX进程租约，防止两个报告实例同时调度同一个运行根。"""
import fcntl
from .errors import ReportError


class RuntimeLease:
    """文件锁随进程退出释放，不依赖可能残留的PID文件。"""

    def __init__(self, root):
        """初始化任何业务状态前先取得唯一运行权。"""
        root.mkdir(parents=True, exist_ok=True)
        self.file = (root / 'report.lock').open('a+')
        try:
            fcntl.flock(self.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            self.file.close()
            raise ReportError('runtime_already_running', '此报告数据目录已有运行实例，拒绝启动第二个调度进程', 503) from error

    def close(self):
        """正常停止显式释放，异常退出由操作系统回收。"""
        if not self.file.closed:
            fcntl.flock(self.file, fcntl.LOCK_UN)
            self.file.close()
