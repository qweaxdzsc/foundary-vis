"""完整 Trame 文件表单；宿主无需另写可视化业务界面。"""

from trame.widgets import html
from trame.widgets import vuetify as v
from trame_client.widgets.core import AbstractElement


def file_dialogs(actions):
    """构建导入、编辑、保存、重开及固定修订输出表单。"""
    with v.VDialog(v_model=("file_dialog",), max_width=760, persistent=True):
        with v.VCard():
            v.VCardTitle("{{ ({server:'打开服务器文件',upload:'上传文件并打开',example:'导入案例',import:'导入资源',save:'保存配置',open:'打开配置',configuration:'编辑配置',export:'导出图片 / 数据',export_csv:'导出数据',animation:'生成时序动画'})[file_action] }}")
            with v.VCardText():
                v.VAlert("{{ file_error }}", type="error", v_if="file_error", dense=True)
                v.VProgressLinear(indeterminate=True, v_if="file_busy")
                with html.Div(v_if="file_action === 'upload'"):
                    v.VBtn("选择电脑文件并打开", click=lambda: actions.send("upload_open"), disabled=("file_busy",))
                with html.Div(v_if="file_action === 'import'"):
                    v.VTextField(v_model=("file_member",), label="集合成员（可选）")
                v.VSelect(menu_props=("{ contentClass: 'phys-file-menu' }",), v_model=("file_selected",), items=("file_items",), label="选择资源或配置",
                          v_if="['import','open','upload','example'].includes(file_action)")
                with html.Div(v_if="file_action === 'server'"):
                    v.VAlert('仅浏览已配置的服务器目录；打开时直接读取原文件。', type='info', dense=True)
                    AbstractElement(
                        'phys-server-files', v_if='file_dialog', busy=('file_busy',),
                        selection=(actions.select_server, '[$event]'),
                        __properties=['busy'], __events=['selection'],
                    )
                    v.VTextField(v_model=('file_selected',), label='已选文件', readonly=True)
                    v.VTextField(v_model=('file_block',), label='网格块编号（仅复合网格需要）', type='number', min=0)
                v.VTextField(v_model=("file_name",), label="配置名称", v_if="file_action === 'save'")
                v.VTextarea(v_model=("file_json",), label="场景配置 JSON", rows=18,
                            v_if="file_action === 'configuration'", spellcheck="false")
                with html.Div(v_if="['export','export_csv','animation'].includes(file_action)"):
                    v.VAlert("输出绑定已保存配置修订；修改后请先保存。", type="info", dense=True)
                    v.VSelect(menu_props=("{ contentClass: 'phys-file-menu' }",), v_model=("export_format",), label="格式",
                              items=("file_action === 'animation' ? ['mp4','png_sequence'] : ['png','csv']",))
                    v.VSelect(menu_props=("{ contentClass: 'phys-file-menu' }",), v_model=("export_view",), label="输出视图", items=("export_views",))
                    with html.Div(v_if="['mp4','png_sequence'].includes(export_format)"):
                        for key, label in [("start", "开始时间步"), ("end", "结束时间步"), ("stride", "时间步间隔")]:
                            v.VTextField(v_model=(f"export_{key}",), label=label, type="number", min=1 if key == "stride" else 0)
                        v.VCheckbox(v_model=("export_reverse",), label="反向")
                        v.VTextField(v_model=("export_fps",), label="帧率 fps", type="number", min=1, max=60)
                    with html.Div(v_if="export_format !== 'csv'"):
                        v.VTextField(v_model=("export_width",), label="输出宽度", type="number", min=64, max=4096)
                        v.VTextField(v_model=("export_height",), label="输出高度", type="number", min=64, max=4096)
                    v.VCheckbox(v_model=("export_transparent",), label="透明背景",
                                v_if="['png','png_sequence'].includes(export_format)")
            with v.VCardActions():
                v.VBtn("确认", color="primary", click=actions.submit, disabled=("file_busy",))
                v.VBtn("取消", click="file_dialog=false", disabled=("file_busy",))
    with html.Div(classes="phys-file-status", v_if="!file_status_hidden && (file_notice || output_status || recording_active)"):
        v.VBtn("×", small=True, text=True, aria_label="关闭结果提示",
               __properties=[("aria_label", "aria-label")], click="file_status_hidden=true", v_if="!recording_active")
        html.Span("{{ file_notice }}")
        html.Span(" {{ output_status }} {{ output_progress }}")
        v.VBtn("停止录制", v_if="recording_active", small=True, click=lambda: actions.send("record"))
        v.VBtn("取消导出", v_if="['running','queued'].includes(output_status)", small=True,
               click=lambda: actions.send("cancel"))
        with html.A(v_for="item in output_files", href=("item.url",), download=("item.name",), target="_blank"):
            html.Span("{{ item.name }}")
