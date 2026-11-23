"""文件表单事件适配；业务写入复用唯一服务 API，不在会话进程等待自身 IPC。"""

import json
from uuid import uuid4


class FileActions:
    """持有表单和请求身份；场景、版本和导出事实仍属于业务模块。"""

    def __init__(self, ui):
        """初始化文件表单的显示状态与异步请求代次。"""
        self.ui = ui
        self.server = ui.server
        self.request_id = ""
        self.bridge = None
        self.server.state.update({
            "file_dialog": False, "file_action": "", "file_error": "",
            "file_busy": False, "file_status_hidden": False, "file_items": [], "file_selected": "",
            "file_member": "", "file_name": "可视化配置", "file_json": "",
            "file_root": "", "file_block": "",
            "file_notice": "", "output_status": "", "output_files": [],
            "output_progress": "", "recording_active": False,
            "export_format": "png", "export_width": 1280, "export_height": 720,
            "export_fps": 24, "export_start": 0, "export_end": 0,
            "export_stride": 1, "export_reverse": False,
            "export_transparent": False, "export_view": "all", "export_views": [],
            "export_times": [],
        })

    def send(self, action, payload=None):
        """异步发给同源浏览器适配器，固定请求身份用于丢弃迟到响应。"""
        self.request_id = uuid4().hex
        state = self.server.state
        state.file_busy = True
        state.file_error = ""
        state.file_status_hidden = False
        self.bridge.call("dispatch", {"action": action, "payload": payload or {},
                                      "request_id": self.request_id})

    def open(self, action):
        """草稿处理结束后打开本包界面，不再发送 React 表单消息。"""
        state = self.server.state
        self.request_id = uuid4().hex
        state.file_action = action
        state.file_error = ""
        state.file_selected = ""
        state.file_items = []
        state.file_block = ""
        if action == "record":
            self.send("record")
            return
        state.file_dialog = True
        if action == 'server':
            state.file_root = ''
            state.file_busy = False
        elif action == 'example':
            self.send('list_examples')
        elif action == 'upload':
            self.send('list_sources')
        elif action in {"open", "import"}:
            self.send("list_assets" if action == "open" else "list_sources")
        elif action == "save":
            self.send("prepare_save")
        elif action == "configuration":
            state.file_json = json.dumps(self.ui.scene.snapshot()["spec"], ensure_ascii=False, indent=2)
        elif action in {"export", "export_csv", "animation"}:
            snapshot = self.ui.scene.snapshot()
            state.export_format = "mp4" if action == "animation" else "csv" if action == "export_csv" else "png"
            state.export_times = snapshot.get("times", [])
            state.export_end = max(0, len(state.export_times) - 1)
            state.export_start = 0
            state.export_view = state.active_view
            state.export_views = [{"text": "整个布局", "value": "all"}] + [
                {"text": str(v.get("name", v["id"])), "value": v["id"]}
                for v in snapshot["spec"]["views"]
            ]

    def receive(self, result):
        """只接受当前操作结果，过期请求不覆盖新表单或新导出。"""
        if result.get("request_id") != self.request_id:
            return
        state = self.server.state
        state.file_busy = False
        if result.get("error"):
            state.file_error = str(result["error"])
        else:
            for key in ("file_items", "file_notice", "file_name", "recording_active",
                        "output_status", "output_progress", "output_files"):
                if key in result:
                    state[key] = result[key]
            if result.get("close"):
                state.file_dialog = False
        state.flush()

    def select_server(self, item):
        """接收成熟文件选择器的根身份及相对路径，实际权限仍由打开接口复核。"""
        state = self.server.state
        if state.file_dialog and state.file_action == 'server' and not state.file_busy:
            state.file_root = item.get('root_id', '')
            state.file_selected = item.get('path', '')

    def submit(self):
        """读取表单参数，将业务校验交给现有 API 和场景命令。"""
        state = self.server.state
        action = state.file_action
        try:
            if action == "configuration":
                spec = json.loads(state.file_json)
                self.ui.command({"operation": "apply", "spec": spec})
                # command 的界面错误不能被当作应用成功。
                if state.error:
                    raise ValueError(state.error)
                state.selected = ""
                state.active_view = self.ui.scene.spec["views"][0]["id"]
                self.ui.hydrate()
                self.ui.refresh()
                state.file_dialog = False
            elif action == "save":
                self.send("save", {"name": state.file_name})
            elif action == "open":
                if not state.file_selected:
                    raise ValueError("请选择配置")
                self.send("open", {"id": state.file_selected})
            elif action == 'server':
                if not state.file_selected:
                    raise ValueError('请选择服务器文件')
                payload = {'root_id': state.file_root, 'path': state.file_selected}
                if str(state.file_block).strip():
                    payload['block'] = int(state.file_block)
                self.send('open_server', payload)
            elif action == 'example':
                if not state.file_selected:
                    raise ValueError('请选择案例')
                self.send('open_example', {'example_id': state.file_selected})
            elif action in {"import", "upload"}:
                if not state.file_selected:
                    raise ValueError("请选择或上传资源")
                self.send("append", {"id": state.file_selected, "member": state.file_member})
            else:
                start, end, stride = int(state.export_start), int(state.export_end), int(state.export_stride)
                if stride < 1 or start < 0 or end < start:
                    raise ValueError("时间步范围或间隔无效")
                options = {"format": state.export_format, "width": int(state.export_width),
                           "height": int(state.export_height), "fps": int(state.export_fps),
                           "transparent_background": bool(state.export_transparent) and state.export_format in {"png", "png_sequence"}}
                if state.export_view != "all":
                    options["view"] = state.export_view
                if state.export_format in {"mp4", "png_sequence"}:
                    times = list(state.export_times)[start:end + 1:stride]
                    if not times:
                        raise ValueError("没有可导出的时间步")
                    options["times"] = list(reversed(times)) if state.export_reverse else times
                self.send("export", options)
        except (ValueError, TypeError) as exc:
            state.file_error = str(exc)
