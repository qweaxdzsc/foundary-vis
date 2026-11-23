"""三维工作台的配置修订、布局与声明式契约门面。"""
from .fileSpecRepository import read_revision as read_file_spec, validate_spec as validate_file_spec, write_revision as write_file_spec
from .physicalSpec import normalize_physical_spec, layout_rectangles, balanced_layout, view_overlay_frames, probe_pick_enabled
