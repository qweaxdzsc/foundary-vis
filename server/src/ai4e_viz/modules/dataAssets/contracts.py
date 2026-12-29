"""现有网格导入响应的唯一公开类型，保持字段、空值与扩展字段。"""

from pydantic import BaseModel, ConfigDict, Field


class PublicAsset(BaseModel):
    """public_asset现有投影，不包含内部存储路径或摘要。"""
    model_config = ConfigDict(extra='allow')
    artifact_id: str | None = Field(description='上传网格的稳定资产标识。')
    name: str | None = Field(description='对象或文件的显示名称。')
    format: str | None = Field(description='文件或输出格式。')
    size_bytes: int | None = Field(description='原始文件的字节数。')
    updated_at: str | None = Field(description='资产更新时间。')
    id: str = Field(description='目标对象或数据实体标识；具体含义按操作类型确定。')
    leaf: bool = Field(description='是否为可选择的叶子资产。')
    time_steps: int | None = Field(default=None, description='瞬态多时间步总数（仅多时间步资产返回）。')
    companion_count: int | None = Field(default=None, description='复合索引折叠的附属文件数量。')


class UploadedAsset(BaseModel):
    """一次上传的现有结果：公开资产投影及其稳定身份。"""
    model_config = ConfigDict(extra='allow')
    artifact: PublicAsset = Field(description='公开资产信息，不包含服务器私有存储路径。')
    artifact_id: str = Field(description='上传网格的稳定资产标识。')
    time_steps: int | None = Field(default=None, description='瞬态多时间步总数（仅多时间步资产返回）。')
    companion_count: int | None = Field(default=None, description='复合索引折叠的附属文件数量。')


class PublicAssetList(BaseModel):
    """GET artifacts列出现有公开资产。"""
    model_config = ConfigDict(extra='allow')
    items: list[PublicAsset] = Field(description='本次查询或上传返回的条目列表。')


class UploadedAssetList(BaseModel):
    """POST artifacts返回上传结果，不能将wrapper当作资产本身。"""
    model_config = ConfigDict(extra='allow')
    items: list[UploadedAsset] = Field(description='本次查询或上传返回的条目列表。')
