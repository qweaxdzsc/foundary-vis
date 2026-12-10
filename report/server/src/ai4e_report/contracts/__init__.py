"""共享纯数据模型，作为报告文档契约的唯一源。"""
from .document import Document, Element, Job, Layout, SourceRef, Tile
from .geometry import GeometryScene

__all__ = ['Document', 'Element', 'Job', 'Layout', 'SourceRef', 'Tile', 'GeometryScene']
