"""三维物理场可视化一级模块公开门面。"""

from .application import append_sources, build_field_command
from .domain import FieldCommand
from .producer import produce as produce_output
from .scene import default_spec
from .session import Sessions

__all__ = [
    "FieldCommand",
    "Sessions",
    "append_sources",
    "build_field_command",
    "default_spec",
    "produce_output",
]

# 同进程界面装配使用的公开场景与渲染能力；不公开持久化实现。
from .scene import Scene
from .commands import descendants
from .rendering import (install_local_serializers, resolve_lic_vectors, pixel_scale, camera_pose_push)
from .modules.fieldVisualization.view import camera_spec, set_camera
from .modules.fieldVisualization.scalarCloud import prepare_scalar
from .modules.dataOverview.basicCharts import history_curve, profile_curve
from .modules.dataOverview.lineChart import (axis_choices, default_y_arrays, line_chart_markup,
                                           line_chart_table, line_chart_csv_text, write_line_chart_csv)

__all__ += ["Scene", "descendants", "install_local_serializers", "resolve_lic_vectors", "pixel_scale", "camera_pose_push", "camera_spec", "set_camera", "prepare_scalar", "history_curve", "profile_curve", "axis_choices", "default_y_arrays", "line_chart_markup", "line_chart_table", "line_chart_csv_text", "write_line_chart_csv"]
