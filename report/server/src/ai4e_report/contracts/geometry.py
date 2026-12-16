"""固定修订表面几何的消费契约；不是对尚未交付上游接口的可用声明。"""
from typing import Literal
from pydantic import Field, FiniteFloat, model_validator
from .document import Contract, Identifier

Vector = tuple[FiniteFloat, FiniteFloat, FiniteFloat]


class GeometryObject(Contract):
    """一个可显示表面的文件、字段与显示属性。"""
    id: Identifier
    name: str = Field(max_length=200)
    file: str = Field(pattern=r'^[A-Za-z0-9_.-]+\.vtp$')
    visible: bool = True
    opacity: FiniteFloat = Field(default=1, ge=0, le=1)
    color: Vector | None = None
    array: str | None = Field(default=None, max_length=512)
    field_label: str | None = Field(default=None, max_length=600)
    palette: list[Vector] | None = Field(default=None, min_length=2, max_length=256)
    association: Literal['points', 'cells'] = 'points'
    range: tuple[FiniteFloat, FiniteFloat] | None = None


class GeometryCamera(Contract):
    """相机保持几何坐标系，不把屏幕像素当科学坐标。"""
    position: Vector
    focal_point: Vector
    view_up: Vector
    parallel_projection: bool = False
    parallel_scale: FiniteFloat | None = Field(default=None, gt=0)


class GeometryScene(Contract):
    """固定表面清单；文件字节和摘要由成功快照统一管理。"""
    schema_version: Literal[1] = Field(default=1, alias='schema')
    objects: list[GeometryObject] = Field(min_length=1, max_length=200)
    background: Vector = (1, 1, 1)
    camera: GeometryCamera | None = None

    @model_validator(mode='after')
    def unique_objects(self):
        """同一清单内对象身份不可重复。"""
        if len({item.id for item in self.objects}) != len(self.objects):
            raise ValueError('三维对象身份重复')
        return self
