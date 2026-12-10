"""透明度、面/网格模式、对象光照开关；场景默认灯由 visEngine Light Kit 提供。"""

from dataclasses import dataclass


@dataclass(frozen=True)
class DisplayStyle:
    """不依赖VTK对象的物理场显示样式。"""

    representation: str = "surface"
    opacity: float = 1.0
    lighting: bool = True
    shadow: bool = False
    point_size: float | None = None


def validate_display_style(style: DisplayStyle) -> DisplayStyle:
    """校验显示模式、透明度与点云点大小范围。"""

    if style.representation not in {"surface", "wireframe", "surface_with_edges", "points"}:
        raise ValueError("未知显示模式")
    if not 0 <= style.opacity <= 1:
        raise ValueError("透明度必须位于0到1")
    if style.point_size is not None and not 1 <= style.point_size <= 30:
        raise ValueError("点大小必须位于1到30")
    return style
