"""统一工作台接口的唯一传输模型，旧原始命令显式保留兼容。"""

from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator

Point3 = Annotated[list[FiniteFloat], Field(min_length=3,max_length=3)]
PickRay = Annotated[list[Point3], Field(min_length=2,max_length=2)]


class StrictModel(BaseModel):
    """传输对象不默默接受拼错字段。"""
    model_config = ConfigDict(extra='forbid')


class SessionCommand(StrictModel):
    """兼容旧操作载荷，并为显式v2增加请求身份与预期修订。"""
    context_id: str = Field(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')
    command: dict = Field(description='业务命令。v2按operation选择对应结构；v1保留旧字典载荷。')
    protocol_version: Literal[1] = Field(default=1, description='协议版本。v2提供请求防重与可选修订检查；v1保留兼容。')
    request_id: str | None = Field(default=None, min_length=1, max_length=128, description='调用方生成的稳定请求标识；同一请求重试需保持一致，用于防重或查询执行结果。')
    expected_scene_revision: int | None = Field(default=None, ge=0, description='预期科学场景修订号；不匹配时返回冲突，不覆盖新状态。')
    fencing_token: int | None = Field(default=None, ge=0, description='当前编辑锁单调栅栏令牌（可选）；持锁写操作携带以拦截过期迟到写请求。')

    @model_validator(mode='after')
    def validate_version(self):
        """v2修改必须带稳定身份，v1不得伪装已有业务防重。"""
        if self.protocol_version == 2 and self.request_id is None:
            raise ValueError('v2_request_id_required')
        if self.protocol_version == 1 and (self.request_id is not None or self.expected_scene_revision is not None):
            raise ValueError('revision_requires_protocol_v2')
        if self.command.get('operation') in {
            'append_sources', 'session_command', 'render_connection',
            'session_batch', 'batch_preflight', 'render_image', 'workspace_ui_update',
            'restore_workspace_state',
        }:
            raise ValueError('trusted_internal_operation')
        return self


class Query(StrictModel):
    """查询只接受已公开能力，不能通过查询通道修改场景。"""
    operation: Literal['snapshot', 'object_defaults', 'field_info', 'scene_pick', 'chart_data', 'probe', 'temporal', 'entity', 'pick', 'delete_preview', 'request_status', 'plot_over_line'] = Field(description='操作名称，用于选择具体业务命令或只读查询。')
    input: str | None = Field(default=None, description='输入科学对象或来源的标识，不是文件路径。')
    type: str | None = Field(default=None, description='分析对象类型，例如slice切面、clip剖切、glyph矢量、streamline流线、isosurface等值面、contour等高线。')
    id: str | int | None = Field(default=None, description='目标对象或数据实体标识；具体含义按操作类型确定。')
    field: dict | None = Field(default=None, description='物理量引用，包含数组名、点/单元归属和分量。')
    source: str | None = Field(default=None, description='图表的数据源对象标识。')
    chart: dict | None = Field(default=None, description='折线图数据源及横纵轴列设置。')
    view: int | None = Field(default=None, description='业务视图编号；显隐及视图设置只作用于指定窗口。')
    x: float | None = Field(default=None, description='拾取横坐标；normalized=true时使用归一化坐标。')
    y: float | None = Field(default=None, description='拾取纵坐标；normalized=true时使用归一化坐标。')
    normalized: bool = Field(default=True, description='是否使用归一化屏幕坐标。')
    positions: list[list[float]] | None = Field(default=None, description='待采样的三维坐标列表，使用数据集世界坐标。')
    fields: list[str] | None = Field(default=None, description='选择的物理量数组名；具体查询中空列表与省略的语义按操作说明执行。')
    point1: list[float] | None = Field(default=None, description='线段起点的三维世界坐标。')
    point2: list[float] | None = Field(default=None, description='线段终点的三维世界坐标。')
    resolution: int | None = Field(default=None, ge=2, le=20000, description='线段采样分辨率；查询允许范围为2至20000。')
    width: int | None = Field(default=None, gt=0, description='渲染或拾取窗口的像素宽度。')
    height: int | None = Field(default=None, gt=0, description='渲染或拾取窗口的像素高度。')
    association: Literal['point', 'cell'] | None = Field(default=None, description='数组或实体归属：point表示网格点，cell表示网格单元。')
    ray: PickRay | None = Field(default=None, description='拾取射线的两个三维世界坐标点。')
    request_id: str | None = Field(default=None, description='调用方生成的稳定请求标识；同一请求重试需保持一致，用于防重或查询执行结果。')


class SessionQuery(StrictModel):
    """上下文绑定的只读业务查询。"""
    context_id: str = Field(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')
    query: Query = Field(description='只读查询结构；不允许通过此通道夹带场景写入。')


class RenderConnectionRequest(StrictModel):
    """一个业务视图的渲染连接申请。"""
    context_id: str = Field(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')
    view_id: int = Field(ge=0, strict=True, description='业务视图编号，必须属于当前会话。')
    mode: Literal['local', 'remote'] = Field(description='渲染模式：local由浏览器绘制几何，remote接收服务器渲染图像。')


class RenderConnection(StrictModel):
    """浏览器只得到当前会话的受控路径及渲染能力。"""
    view_id: int = Field(description='业务视图编号，必须属于当前会话。')
    mode: Literal['local', 'remote'] = Field(description='渲染模式：local由浏览器绘制几何，remote接收服务器渲染图像。')
    render_window_id: str = Field(description='本会话内部的渲染窗口标识，用于授权WSLink交互。')
    protocol_version: Literal['1'] = Field(description='协议版本。v2提供请求防重与可选修订检查；v1保留兼容。')
    ws_url: str = Field(description='当前会话的受控WebSocket地址；相对路径按服务入口解析。')
    secret: str = Field(description='短作用域渲染连接凭据；不要写入日志或分享链接。')
    revision: int = Field(description='固定配置修订号；读取时省略表示最新修订。')


class WorkspaceLockSnapshot(BaseModel):
    """任务级单人编辑租约锁实时状态快照。"""
    task_key: str = Field(description='任务锁唯一主键（project_id/task_id）。')
    project_id: str = Field(description='规范化项目标识。')
    task_id: str = Field(description='规范化任务标识。')
    locked: bool = Field(description='当前是否存在有效持锁编辑者。')
    is_owner: bool = Field(default=False, description='当前请求会话是否为持锁者。')
    holder_session_id: str | None = Field(default=None, description='当前持锁会话标识。')
    holder_user_id: str | None = Field(default=None, description='当前持锁用户标识。')
    holder_username: str | None = Field(default=None, description='当前持锁用户显示名称。')
    holder_source: str | None = Field(default=None, description='持锁来源端（studio 或 standalone）。')
    fencing_token: int = Field(default=0, description='单调递增栅栏令牌，每次授锁/释锁/接管均递增。')
    acquired_at: float | None = Field(default=None, description='首次获取锁的 Unix 时间戳。')
    expires_at: float | None = Field(default=None, description='当前租约到期的 Unix 时间戳。')
    last_edit_at: float | None = Field(default=None, description='最近一次资产修改的 Unix 时间戳。')
    dirty: bool = Field(default=False, description='持锁会话是否存在尚未落盘 OSS 的资产变动。')
    saved_revision: int = Field(default=0, description='该任务在 OSS 上已保存的最新工作区修订号。')
    expires_in_seconds: float = Field(default=0.0, description='距离租约到期剩余秒数。')
    idle_seconds: float = Field(default=0.0, description='距离上次资产变更已空闲秒数。')
    lease_ttl_seconds: float = Field(default=30.0, description='租约 TTL 配置秒数。')
    idle_release_seconds: float = Field(default=30.0, description='无变更空闲自动释放配置秒数。')


class SessionState(BaseModel):
    """后端事实和瞬态呈现分别修订，事件只作恢复提示。"""
    snapshot: dict = Field(description='权威科学场景快照，包含配置、数据画像和提取结果。')
    scene_revision: int = Field(description='科学场景修订号；相机实时帧和临时预览不逐帧增加此值。')
    presentation_revision: int = Field(description='瞬态呈现状态修订号，与科学场景独立。')
    ui_revision: int = Field(default=0, description='工作台界面状态（布局与非三维数据窗口）独立修订号，不触发三维渲染重绘。')
    event_seq: int = Field(description='事件序号；发现缺口后读取权威快照恢复。')
    status: Literal['ready'] = Field(description='当前状态，具体可选值见枚举。')
    presentation: dict = Field(description='临时呈现状态，不替代已保存的科学配置。')
    workspace_ui: dict = Field(default_factory=dict, description='工作台布局与非三维数据窗口同步状态，与科学场景独立。')
    workspace_revision: int = Field(default=0, description='当前会话对应 OSS 任务工作区修订号。')
    restore_warnings: list[str] = Field(default_factory=list, description='工作区恢复期间失效文件降级跳过告警列表。')
    lock: WorkspaceLockSnapshot | None = Field(default=None, description='所属任务当前的单人编辑锁实时状态快照。')

# 科学配置允许显式的扩展参数映射，核心结构只在后端定义并生成给前端。
from typing import Annotated, Union
from pydantic import JsonValue, create_model


class PublicModel(BaseModel):
    """已存在配置允许兼容扩展，但公开核心字段有稳定类型。"""
    model_config = ConfigDict(extra='allow')


class FieldReference(PublicModel):
    """标量/向量字段的归属和分量身份。"""
    name: str = Field(description='对象或文件的显示名称。')
    association: Literal['point', 'cell'] = Field(default='point', description='数组或实体归属：point表示网格点，cell表示网格单元。')
    component: int | Literal['magnitude'] = Field(default='magnitude', description='分量编号，或magnitude表示向量模。')


class SourceReference(PublicModel):
    """保存配置引用资源身份，不内置服务器绝对路径。"""
    asset_id: str = Field(description='资源的稳定资产标识。')
    revision: str = Field(description='来源资源的固定修订或内容身份，按来源登记结果保存，不随路径内容自动更新。')
    member: str | None = Field(default=None, description='资产中的相对成员名称，复合或多文件来源可使用。')


class SceneSource(PublicModel):
    """科学场景来源。"""
    id: str = Field(description='目标对象或数据实体标识；具体含义按操作类型确定。')
    ref: SourceReference = Field(description='固定的资源身份和修订引用，不内置文件副本。')
    name: str | None = Field(default=None, description='对象或文件的显示名称。')


class Camera(PublicModel):
    """两种渲染模式共用的规范化相机。"""
    position: list[float] | None = Field(default=None, description='三维世界坐标；用于相机时表示相机位置，用于Probe时表示采样点。')
    focal_point: list[float] | None = Field(default=None, description='相机观察焦点的三维世界坐标。')
    view_up: list[float] | None = Field(default=None, description='相机向上方向向量。')
    parallel_scale: float | None = Field(default=None, description='平行投影的半高度尺度。')
    parallel_projection: bool | None = Field(default=None, description='是否使用平行投影；false表示透视投影。')
    clipping_range: list[float] | None = Field(default=None, description='相机近、远裁剪距离。')
    view_angle: float | None = Field(default=None, description='透视相机视角，单位为度。')


class SceneProbe(PublicModel):
    """具有真实输入身份和逐视图可见性的采样点。"""
    id: str = Field(description='目标对象或数据实体标识；具体含义按操作类型确定。')
    input: str = Field(description='输入科学对象或来源的标识，不是文件路径。')
    name: str | None = Field(default=None, description='对象或文件的显示名称。')
    position: list[float] = Field(description='三维世界坐标；用于相机时表示相机位置，用于Probe时表示采样点。')
    fields: list[str] = Field(default_factory=list, description='选择的物理量数组名；具体查询中空列表与省略的语义按操作说明执行。')
    views: dict[str, JsonValue] = Field(default_factory=dict, description='相关视图编号列表或逐视图设置，具体结构由当前模型定义。')


class ChartSettings(StrictModel):
    """已验证数据列的图表映射。"""
    source: str | None = Field(default=None, description='图表的数据源对象标识。')
    x_array: str = Field(default='arc_length', description='横轴数据列名，默认arc_length弧长。')
    y_arrays: list[str] = Field(default_factory=list, description='纵轴数据列名列表。')


class PipelineNode(PublicModel):
    """科学计算对象与开放但JSON可描述的算法参数。"""
    id: str = Field(description='目标对象或数据实体标识；具体含义按操作类型确定。')
    input: str = Field(description='输入科学对象或来源的标识，不是文件路径。')
    type: Literal['surface', 'slice', 'clip', 'glyph', 'streamline', 'isosurface', 'contour', 'plot_over_line'] = Field(description='分析对象类型，例如slice切面、clip剖切、glyph矢量、streamline流线、isosurface等值面、contour等高线。')
    name: str | None = Field(default=None, description='对象或文件的显示名称。')
    parameters: dict[str, JsonValue] = Field(default_factory=dict, description='所属算法的参数映射，例如Slice的origin/normal、流线的种子与积分设置。')
    chart: ChartSettings | None = Field(default=None, description='折线图数据源及横纵轴列设置。')


class SceneLayer(PublicModel):
    """对象在一个视图中的显示实例。"""
    id: str = Field(description='目标对象或数据实体标识；具体含义按操作类型确定。')
    input: str = Field(description='输入科学对象或来源的标识，不是文件路径。')
    view: int = Field(description='业务视图编号；显隐及视图设置只作用于指定窗口。')
    visible: bool = Field(default=True, description='当前对象在目标视图中的可见状态，不向父子对象传播。')
    field: FieldReference | None = Field(default=None, description='物理量引用，包含数组名、点/单元归属和分量。')
    color: dict[str, JsonValue] = Field(default_factory=dict, description='颜色映射、范围、色标等显示设置。')
    style: dict[str, JsonValue] = Field(default_factory=dict, description='表面、线框、透明度、线宽等显示属性。')
    helpers: dict[str, JsonValue] = Field(default_factory=dict, description='当前对象的辅助平面、流线种子等附件显示设置。')


class SceneView(PublicModel):
    """窗口的规范化显示与图表设置。"""
    id: int = Field(description='目标对象或数据实体标识；具体含义按操作类型确定。')
    name: str | None = Field(default=None, description='对象或文件的显示名称。')
    type: Literal['render', 'line_chart'] = Field(default='render', description='分析对象类型，例如slice切面、clip剖切、glyph矢量、streamline流线、isosurface等值面、contour等高线。')
    camera: Camera | None = Field(default=None, description='完整相机姿态、投影、尺度和裁剪设置。')
    background: list[float] | None = Field(default=None, description='视图背景颜色分量。')
    axes: bool = Field(default=True, description='是否显示方向坐标轴。')
    shadows: bool = Field(default=False, description='是否启用阴影；仅在受支持的远程环境开放。')
    renderer: Literal['local', 'remote'] | None = Field(default=None, description='默认或当前渲染模式：local本地几何，remote远程图像。')
    lic_restore_renderer: Literal['local', 'remote'] | None = Field(default=None, description='退出Surface LIC时恢复的原渲染模式。')
    chart: ChartSettings | None = Field(default=None, description='折线图数据源及横纵轴列设置。')


class SceneSpec(PublicModel):
    """前端、保存、输出共用的场景配置。"""
    schema_version: Literal[1, 2] = Field(description='科学场景配置格式版本。')
    kind: Literal['phys_field'] = Field(description='配置类型，物理场工作台固定为phys_field。')
    sources: list[SceneSource] = Field(description='初始受控网格来源清单；空列表创建空工作区。')
    pipeline: list[PipelineNode] = Field(description='已声明的科学处理管线及其参数。')
    probes: list[SceneProbe] = Field(default_factory=list, description='采样点配置或结果映射，具体结构由模型定义。')
    layers: list[SceneLayer] = Field(description='对象在各视图中的显示实例列表。')
    views: list[SceneView] = Field(description='相关视图编号列表或逐视图设置，具体结构由当前模型定义。')
    layout: dict[str, JsonValue] | None = Field(default=None, description='窗口排列配置，不改变科学处理对象。')
    link_groups: list[dict[str, JsonValue]] = Field(default_factory=list, description='相机联动组，组内三维窗口共享完整相机。')
    time: dict[str, JsonValue] = Field(default_factory=dict, description='时间步和当前时间设置。')
    renderer: Literal['local', 'remote'] = Field(default='local', description='默认或当前渲染模式：local本地几何，remote远程图像。')


class DatasetFieldMetadata(PublicModel):
    """数据画像中的真实数组名、归属、分量数和数值范围。"""
    name: str = Field(description='对象或文件的显示名称。')
    association: Literal['point', 'cell'] = Field(description='数组或实体归属：point表示网格点，cell表示网格单元。')
    components: int = Field(description='数组分量数。')
    range: list[float] | None = Field(default=None, description='有效数据数值范围；没有有效范围时为null。')
    component: int | Literal['magnitude'] | None = Field(default=None, description='分量编号，或magnitude表示向量模。')


class SeedSurfaceItem(StrictModel):
    """流线种子选择器使用的受控来源身份。"""
    text: str = Field(description='向用户显示的选项文字。')
    value: str = Field(description='选项值或时间值，按操作定义解释。')


class DatasetProfile(PublicModel):
    """无完整数组的真实数据画像。"""
    points: int = Field(description='网格点总数。')
    cells: int = Field(description='网格单元总数。')
    bounds: list[float] = Field(description='轴对齐包围盒，顺序为xmin/xmax/ymin/ymax/zmin/zmax。')
    dimension: int = Field(description='网格的拓扑维度。')
    fields: list[DatasetFieldMetadata] = Field(description='可用物理量的元数据列表，含数组名、归属、分量数与范围，不包含完整数组。')


class SceneSnapshot(PublicModel):
    """会话查询返回的场景与数据事实。"""
    spec: SceneSpec = Field(description='完整科学场景配置。')
    datasets: dict[str, DatasetProfile] = Field(description='各来源或对象的数据画像，不包含完整数组字节。')
    times: list[float] = Field(description='当前激活时间轴的可用时间值列表。')
    source_times: dict[str, list[float]] = Field(default_factory=dict, description='各瞬态来源各自的时间值列表，按来源 ID 映射；静态来源不在此列。')
    missing: list[str] = Field(description='缺失来源或时间帧列表；缺失不填零。')
    extraction: JsonValue = Field(default=None, description='当前提取结果，例如Probe或线段采样表。')
    probes: dict[str, JsonValue] = Field(default_factory=dict, description='采样点配置或结果映射，具体结构由模型定义。')
    attachments: dict[str, JsonValue] = Field(default_factory=dict, description='临时辅助几何和标注信息。')
    seed_surfaces: list[SeedSurfaceItem] = Field(default_factory=list, description='可作为流线种子的受控命名面选项。')


# 每个操作的字段和必填项都定义在同一源端，OpenAPI生成判别联合。
_COMMON = {
    'id': (str, ...), 'input': (str, ...), 'source': (str, ...), 'view': (int, ...),
    'parameters': (dict[str, JsonValue], ...), 'position': (list[float], ...),
    'fields': (list[str], ...), 'views': (dict[str, JsonValue], ...),
    'name': (str, ...), 'chart': (ChartSettings, ...), 'camera': (Camera, ...),
    'field': (FieldReference, ...), 'color': (dict[str, JsonValue], ...),
    'style': (dict[str, JsonValue], ...), 'helpers': (dict[str, JsonValue], ...),
    'display': (dict[str, JsonValue], ...), 'visible': (bool, ...), 'label': (bool, ...), 'cascade': (bool, ...),
    'origin': (list[float], ...), 'normal': (list[float], ...), 'bounds': (list[float], ...),
    'start': (PickRay, ...), 'end': (PickRay, ...), 'handle': (str, ...),
    'use_defaults': (bool, ...),
}
_OPERATIONS = {
    'apply': ({'spec': (SceneSpec, ...)}, []),
    'snapshot': ({}, []),
    'object_create': ({'input': _COMMON['input'], 'type': (Literal['surface','slice','clip','glyph','streamline','isosurface','contour','plot_over_line'], ...)}, ['parameters','use_defaults','id','name','view','display','chart']),
    'object_update': ({'id': _COMMON['id'], 'parameters': _COMMON['parameters']}, ['view','display','chart']),
    'object_rename': ({'id': _COMMON['id'], 'name': _COMMON['name']}, []),
    'object_copy': ({'id': _COMMON['id']}, []),
    'delete_preview': ({'id': _COMMON['id']}, []),
    'object_delete': ({'id': _COMMON['id']}, ['cascade']),
    'source_remove': ({'id': _COMMON['id']}, ['cascade']),
    'probe_create': ({'input': _COMMON['input']}, ['position','use_defaults','id','name','fields','views','view']),
    'probe_update': ({'id': _COMMON['id']}, ['position','fields','views']),
    'probe_visibility': ({'id': _COMMON['id'], 'view': _COMMON['view']}, ['visible','label']),
    'display': ({'id': _COMMON['id'], 'view': _COMMON['view']}, ['field','color','style','helpers','visible']),
    'camera': ({'direction': (Literal['+x','-x','+y','-y','+z','-z','iso'] | None, None)}, ['view','camera']),
    'view_create': ({'view': (int | None, None), 'blank': (bool, False), 'direction': (Literal['horizontal','vertical'] | None, None), 'view_type': (Literal['render','line_chart'], 'render'), 'source': (str | None, None), 'x_array': (str | None, None), 'y_arrays': (list[str] | None, None)}, []),
    'view_close': ({'view': _COMMON['view']}, []),
    'view_layout': ({'layout': (dict[str, JsonValue], ...)}, []),
    'view_update': ({'view': _COMMON['view'], 'settings': (dict[str, JsonValue], ...)}, []),
    'link_views': ({'views': (list[int], ...)}, []),
    'time': ({'value': (float, ...)}, ['source']),
    'plane_drag': ({k: _COMMON[k] for k in ['origin','normal','handle','start','end']}, ['input','bounds','view']),
    'preview_update': ({'kind': (Literal['slice','clip','plane','streamline','probe','plot_over_line'], ...), 'input': _COMMON['input'], 'parameters': _COMMON['parameters']}, ['view','id']),
    'preview_clear': ({}, []),
    'presentation_update': ({'settings': (dict[str, JsonValue], ...)}, []),
    'visibility': ({'visible': (bool, ...)}, []),
    'playback': ({'action': (Literal['play','pause','stop','step'], ...), 'direction': (Literal[-1,1], 1)}, []),
    'chart_update': ({'id': _COMMON['id'], 'chart': _COMMON['chart']}, ['view']),
    'probe': ({'input': _COMMON['input'], 'positions': (list[list[float]], ...)}, []),
    'temporal': ({'input': _COMMON['input'], 'positions': (list[list[float]], ...)}, []),
    'entity': ({'input': _COMMON['input'], 'association': (Literal['point','cell'], ...), 'id': (int, ...)}, []),
    'pick': ({'input': _COMMON['input'], 'ray': (PickRay, ...), 'association': (Literal['point','cell'], 'cell')}, []),
    'plot_over_line': ({'input': _COMMON['input'], 'point1': (list[float], ...), 'point2': (list[float], ...), 'resolution': (int, 1000)}, ['fields']),
}
_FIELD_DESCRIPTIONS = {'name': '对象或文件的显示名称。',
 'operation': '操作名称，用于选择具体业务命令或只读查询。',
 'input': '输入科学对象或来源的标识，不是文件路径。',
 'type': '分析对象类型，例如slice切面、clip剖切、glyph矢量、streamline流线、isosurface等值面、contour等高线。',
 'id': '目标对象或数据实体标识；具体含义按操作类型确定。',
 'field': '物理量引用，包含数组名、点/单元归属和分量。',
 'source': '图表或时间轴的数据源对象标识。',
 'chart': '折线图数据源及横纵轴列设置。',
 'view': '业务视图编号；显隐及视图设置只作用于指定窗口。',
 'positions': '待采样的三维坐标列表，使用数据集世界坐标。',
 'fields': '选择的物理量数组名；具体查询中空列表与省略的语义按操作说明执行。',
 'point1': '线段起点的三维世界坐标。',
 'point2': '线段终点的三维世界坐标。',
 'resolution': '线段采样分辨率；查询允许范围为2至20000。',
 'association': '数组或实体归属：point表示网格点，cell表示网格单元。',
 'ray': '拾取射线的两个三维世界坐标点。',
 'camera': '完整相机姿态、投影、尺度和裁剪设置。',
 'position': '三维世界坐标；用于相机时表示相机位置，用于Probe时表示采样点。',
 'views': '相关视图编号列表或逐视图设置，具体结构由当前模型定义。',
 'x_array': '横轴数据列名，默认arc_length弧长。',
 'y_arrays': '纵轴数据列名列表。',
 'parameters': '所属算法的参数映射，例如Slice的origin/normal、流线的种子与积分设置。',
 'visible': '当前对象在目标视图中的可见状态，不向父子对象传播。',
 'color': '颜色映射、范围、色标等显示设置。',
 'style': '表面、线框、透明度、线宽等显示属性。',
 'helpers': '当前对象的辅助平面、流线种子等附件显示设置。',
 'kind': '临时预览类型：切面、剖切、辅助平面、流线、采样点或线段；具体取值见枚举。',
 'layout': '窗口排列配置，不改变科学处理对象。',
 'value': '选项值或时间值，按操作定义解释。',
 'bounds': '轴对齐包围盒，顺序为xmin/xmax/ymin/ymax/zmin/zmax。',
 'spec': '完整科学场景配置。',
 'display': '创建或更新对象时一并提交的显示草稿。',
 'label': '是否显示采样点标签。',
 'cascade': '是否同时删除依赖对象；删除不移除原始资源文件。',
 'origin': '辅助平面的三维原点。',
 'normal': '辅助平面的三维法向量。',
 'start': '拖动起始拾取射线，包含两个世界坐标点。',
 'end': '拖动当前拾取射线，包含两个世界坐标点。',
 'handle': '命中的辅助平面平移轴或旋转环标识。',
 'blank': '为真时新建空白视图，不复制已有显示；没有任何视图时总是空白。',
 'direction': '相机标准方向、窗口分割方向或播放方向，取值见当前操作枚举。',
 'view_type': '新窗口类型：render三维渲染，line_chart折线图。',
 'settings': '目标视图或瞬态呈现的设置映射。',
 'action': '播放动作：play播放、pause暂停、stop停止、step单步。',
 'use_defaults': '为真时先基于输入数据集包围盒与物理量生成后端科学默认值，再合并显式传入的局部参数。'}
_OPERATION_NAMES = {'apply': '应用完整科学场景配置',
 'snapshot': '读取场景快照',
 'object_create': '创建分析对象',
 'object_update': '更新分析对象参数',
 'object_rename': '重命名对象',
 'object_copy': '复制对象配置',
 'delete_preview': '查看删除影响范围',
 'object_delete': '删除对象及可选依赖',
 'source_remove': '移除场景来源引用',
 'probe_create': '创建采样点',
 'probe_update': '更新采样点',
 'probe_visibility': '设置采样点与标签显隐',
 'display': '设置当前对象当前视图的显示属性',
 'camera': '设置相机姿态或标准方向',
 'view_create': '创建或分割视图',
 'view_close': '关闭视图',
 'view_layout': '调整视图排列',
 'view_update': '更新当前视图设置',
 'link_views': '设置相机联动组',
 'time': '切换当前时间',
 'plane_drag': '预览辅助平面拖动',
 'preview_update': '更新临时分析预览',
 'preview_clear': '清除临时预览',
 'presentation_update': '更新瞬态呈现设置',
 'visibility': '设置场景可见性',
 'playback': '控制时间播放',
 'chart_update': '更新采样源及其图窗坐标轴',
 'probe': '查询空间点采样',
 'temporal': '查询时序采样',
 'entity': '读取点或单元数值',
 'pick': '沿射线拾取实体',
 'plot_over_line': '沿线段提取物理量'}
COMMAND_MODELS = []
for _operation, (_required, _optional) in _OPERATIONS.items():
    _fields = {'operation': (Literal[_operation], ...), **_required}
    for _key in _optional:
        _annotation = _COMMON[_key][0]
        _fields[_key] = (_annotation | None, None)
    for _key, (_annotation, _default) in list(_fields.items()):
        _fields[_key] = (Annotated[_annotation, Field(description=_FIELD_DESCRIPTIONS[_key])], _default)
    _name = ''.join(part.title() for part in _operation.split('_')) + 'Command'
    _model = create_model(_name, __base__=StrictModel, __doc__=_OPERATION_NAMES[_operation] + '（' + _operation + '）', **_fields)
    globals()[_name] = _model
    COMMAND_MODELS.append(_model)
COMMAND_MODEL_BY_OP = {
    op: globals()[''.join(part.title() for part in op.split('_')) + 'Command']
    for op in _OPERATIONS
}
Command = Annotated[Union[tuple(COMMAND_MODELS)], Field(discriminator='operation')]


class WorkspaceDataAsset(PublicModel):
    """工作台左侧登记的非三维数据资产条目，用于前后端界面同步。"""
    key: str = Field(min_length=1, description='数据资产唯一键，通常为 root_id:path 或 result:node_id。')
    name: str = Field(min_length=1, description='数据资产展示名称。')
    file_name: str | None = Field(default=None, description='原始文件名（用于类型推导与简短标题）。')
    display_path: str | None = Field(default=None, description='右侧属性展示的完整路径或 OSS 键。')
    version_id: str | None = Field(default=None, description='所属版本标识（作业产物可选）。')
    job_id: str | None = Field(default=None, description='所属作业标识（作业产物可选）。')
    root_id: str = Field(default='', description='授权目录根标识（如 _uploads、_examples 或作业根）。')
    path: str = Field(min_length=1, description='授权根内的相对路径或资产标识。')
    result: dict[str, JsonValue] | None = Field(default=None, description='分析结果表描述（探针或线段提取可选）。')


class WorkspaceDataWindow(PublicModel):
    """工作台舞台上打开的非三维数据窗口描述。"""
    key: str = Field(min_length=1, description='数据窗口唯一键。')
    mode: Literal['table', 'text', 'chart', 'tensor', 'image', 'video'] = Field(description='数据视图展示模式。')
    assets: list[str] = Field(default_factory=list, description='当前窗口展示的数据资产键列表。')
    view_state: dict[str, JsonValue] | None = Field(default=None, description='可选视图内部状态（如折线 X/Y 列、张量轴切片配置）。')


class WorkspaceUiState(PublicModel):
    """工作台布局与非三维数据窗口状态，与三维科学场景和渲染修订相互独立。"""
    layout: Literal['single', 'columns', 'rows', 'focus'] | None = Field(default=None, description='舞台排列模式。')
    active_target: str | None = Field(default=None, description='当前焦点窗口标识（如 view:0 或 data:data-1）。')
    data_assets: list[WorkspaceDataAsset] | None = Field(default=None, description='已登记的非三维数据资产列表。')
    data_windows: list[WorkspaceDataWindow] | None = Field(default=None, description='已打开的非三维数据窗口列表。')
    updated_by: str | None = Field(default=None, description='最近一次更新该状态的客户端标识，用于前端回音过滤。')


class WorkspaceUiUpdateRequest(StrictModel):
    """独立更新工作台布局与非三维数据窗口状态，不触发三维渲染重绘。"""
    context_id: str = Field(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')
    client_id: str | None = Field(default=None, max_length=128, description='发起方客户端标识；原样写入 updated_by 以便发起方过滤回音。')
    expected_ui_revision: int | None = Field(default=None, ge=0, description='可选预期界面修订号；不匹配时返回 409 冲突。')
    fencing_token: int | None = Field(default=None, ge=0, description='当前编辑锁单调栅栏令牌（可选）。')
    workspace_ui: WorkspaceUiState = Field(description='需要合并更新的工作台界面状态片段。')


class SessionRenderRequest(StrictModel):
    """会话级无头实时抓帧请求，直接复用内存 VTK 场景，不落库且不修改会话状态。"""
    context_id: str = Field(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')
    view_id: int | None = Field(default=None, ge=0, strict=True, description='目标三维视图编号；省略时渲染整个多视口画布。')
    width: int = Field(default=1280, ge=64, le=8192, description='输出 PNG 宽度（像素）。')
    height: int = Field(default=720, ge=64, le=8192, description='输出 PNG 高度（像素）。')
    transparent: bool = Field(default=False, description='是否导出透明背景（RGBA）。')
    camera: Camera | None = Field(default=None, description='可选临时相机姿态覆盖；抓帧结束后自动恢复原相机。')
    direction: Literal['+x', '-x', '+y', '-y', '+z', '-z', 'iso'] | None = Field(default=None, description='可选临时标准视角覆盖；抓帧结束后自动恢复原相机。')


class ActiveSessionItem(BaseModel):
    """当前授权上下文下的单个存活物理场会话摘要（不含渲染连接密钥）。"""
    session_id: str = Field(description='会话唯一标识。')
    status: Literal['ready'] = Field(description='会话存活状态。')
    scene_revision: int = Field(description='科学场景修订号。')
    presentation_revision: int = Field(description='瞬态呈现修订号。')
    ui_revision: int = Field(description='工作台界面状态修订号。')
    source_count: int = Field(description='当前场景已加载三维来源数量。')
    view_count: int = Field(description='当前场景已打开三维/折线视图数量。')
    last_active_seconds_ago: float = Field(description='距离最近一次心跳或操作经过的秒数。')


class ActiveSessionList(BaseModel):
    """当前授权上下文下的存活会话列表。"""
    items: list[ActiveSessionItem] = Field(default_factory=list, description='按最近活跃时间倒序排列的存活会话摘要。')


# 批处理扩展的声明式加载与界面命令（与既有强类型三维命令共享同一批处理入口）。
class BatchOpenFileCommand(StrictModel):
    """在批处理中按授权目录根与相对路径打开服务器文件（支持网格与数据文件）。"""
    operation: Literal['open_file']
    root_id: str = Field(description='授权目录根标识，留空取首个可用根。')
    path: str = Field(min_length=1, description='授权根内的相对路径。')
    block: int | None = Field(default=None, ge=0, strict=True, description='复合网格块号（可选）。')


class BatchOpenSourceCommand(StrictModel):
    """在批处理中加载当前用户已上传的资产（网格追加到三维场景，数据文件登记到工作台）。"""
    operation: Literal['open_source']
    asset_id: str = Field(min_length=1, description='已上传资产标识。')
    member: str = Field(default='', description='可选资产内成员路径。')


class BatchOpenExampleCommand(StrictModel):
    """在批处理中导入指定内置案例。"""
    operation: Literal['open_example']
    example_id: str = Field(min_length=1, description='内置案例标识。')


class BatchImportJobResultsCommand(StrictModel):
    """在批处理中按作业产物标识批量导入受控作业结果。"""
    operation: Literal['import_job_results']
    artifact_ids: list[str] = Field(min_length=1, description='从授权作业清单选择的产物标识列表。')


class BatchWorkspaceUiUpdateCommand(StrictModel):
    """在批处理中更新工作台布局与非三维数据窗口配置。"""
    operation: Literal['workspace_ui_update']
    client_id: str | None = Field(default=None, max_length=128, description='可选发起方标识，供前端回音过滤。')
    workspace_ui: WorkspaceUiState = Field(description='待合并更新的工作台界面状态。')


BATCH_EXTRA_MODELS = {
    'open_file': BatchOpenFileCommand,
    'open_source': BatchOpenSourceCommand,
    'open_example': BatchOpenExampleCommand,
    'import_job_results': BatchImportJobResultsCommand,
    'workspace_ui_update': BatchWorkspaceUiUpdateCommand,
}

# 批处理严格白名单：仅允许确定性、可重放的声明式命令，排除实时手势与交互预览命令。
BATCH_SCENE_OPERATIONS = frozenset({
    'apply', 'object_create', 'object_update', 'object_rename', 'object_copy',
    'object_delete', 'source_remove', 'probe_create', 'probe_update', 'probe_visibility',
    'display', 'camera', 'view_create', 'view_close', 'view_layout', 'view_update',
    'link_views', 'time', 'chart_update',
})
BATCH_ALLOWED_OPERATIONS = BATCH_SCENE_OPERATIONS | frozenset(BATCH_EXTRA_MODELS)
BATCH_LOAD_OPERATIONS = frozenset({'open_file', 'open_source', 'open_example', 'import_job_results'})


class BatchCommandRequest(StrictModel):
    """v2 强类型批处理事务请求：支持步骤别名引用、默认值合并、幂等重放与原子回滚。"""
    expected_workspace_revision: int | None = Field(default=None, ge=0)
    context_id: str = Field(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')
    protocol_version: Literal[2] = Field(default=2, description='批处理仅支持 v2 协议，强制具备请求防重与修订校验能力。')
    request_id: str = Field(min_length=1, max_length=128, description='调用方生成的稳定请求标识，重试时返回同一幂等结果。')
    expected_scene_revision: int | None = Field(default=None, ge=0, description='可选预期科学场景修订号；不匹配时返回 409 冲突。')
    fencing_token: int | None = Field(default=None, ge=0, description='当前编辑锁单调栅栏令牌（可选）。')
    atomicity: Literal['rollback', 'best_effort'] = Field(default='rollback', description='失败策略：rollback 任一步失败整批回滚且修订号不变；best_effort 保留已完成步骤。')
    commands: list[dict[str, JsonValue]] = Field(min_length=1, max_length=50, description='有序步骤列表（1~50 步）；每步含 operation、可选 as 别名及对应命令参数，支持 $alias.source_id/id/view_id/asset_key 引用。')

    @model_validator(mode='after')
    def validate_steps(self):
        """在入队前拦截非法操作名、禁止的交互命令与重复别名。"""
        import re
        seen_aliases: set[str] = set()
        for idx, step in enumerate(self.commands):
            if not isinstance(step, dict):
                raise ValueError(f'batch_step_invalid:{idx}')
            op = step.get('operation')
            if not isinstance(op, str) or op not in BATCH_ALLOWED_OPERATIONS:
                raise ValueError(f'batch_operation_not_allowed:{op}')
            alias = step.get('as')
            if alias is not None:
                if not isinstance(alias, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_-]{0,63}', alias):
                    raise ValueError(f'batch_invalid_alias:{alias}')
                if alias in seen_aliases:
                    raise ValueError(f'batch_duplicate_alias:{alias}')
                seen_aliases.add(alias)
        return self


class Version2SessionCommand(StrictModel):
    """v2业务操作具有源端生成的判别联合，不使用任意字典。"""
    context_id: str = Field(description='可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。')
    protocol_version: Literal[2] = Field(description='协议版本。v2提供请求防重与可选修订检查；v1保留兼容。')
    request_id: str = Field(min_length=1, max_length=128, description='调用方生成的稳定请求标识；同一请求重试需保持一致，用于防重或查询执行结果。')
    expected_scene_revision: int | None = Field(default=None, ge=0, description='预期科学场景修订号；不匹配时返回冲突，不覆盖新状态。')
    fencing_token: int | None = Field(default=None, ge=0, description='当前编辑锁单调栅栏令牌（可选）。')
    command: Command = Field(description='业务命令。v2按operation选择对应结构；v1保留旧字典载荷。')


class TypedSessionState(SessionState):
    """保留响应事实且给生成客户端提供完整核心场景结构。"""
    snapshot: SceneSnapshot = Field(description='权威科学场景快照，包含配置、数据画像和提取结果。')


class TaskWorkspaceRevisionItem(BaseModel):
    """OSS 任务工作区历史修订条目摘要。"""
    workspace_revision: int = Field(description='递增工作区修订号。')
    content_hash: str = Field(description='载荷内容 SHA256 摘要。')
    updated_at: str | None = Field(default=None, description='修订保存的 ISO8601 UTC 时间。')
    updated_by: str | None = Field(default=None, description='保存该修订的用户标识。')
    save_reason: str | None = Field(default=None, description='触发保存的原因（如 milestone/autosave/flush:takeover）。')


class TaskWorkspaceInfo(BaseModel):
    """任务级共享工作区摘要、历史修订与实时编辑锁状态。"""
    exists: bool = Field(description='OSS 上是否存在该任务已保存的工作区。')
    project_id: str = Field(description='规范化项目标识。')
    task_id: str = Field(description='规范化任务标识。')
    writable: bool = Field(description='当前登录用户对该任务是否具备写权限。')
    workspace_revision: int = Field(default=0, description='所选或最新工作区修订号。')
    latest_revision: int = Field(default=0, description='OSS 上最新工作区修订号。')
    content_hash: str | None = Field(default=None, description='当前修订内容摘要。')
    updated_at: str | None = Field(default=None, description='最近保存时间。')
    updated_by: str | None = Field(default=None, description='最近保存人。')
    save_reason: str | None = Field(default=None, description='最近保存原因。')
    source_count: int = Field(default=0, description='三维来源数量。')
    data_asset_count: int = Field(default=0, description='非三维数据/图片/视频资产数量。')
    lock: WorkspaceLockSnapshot = Field(description='该任务当前的单人编辑锁状态快照。')
    revisions: list[TaskWorkspaceRevisionItem] = Field(default_factory=list, description='按修订号倒序排列的历史修订列表。')


class WorkspaceLockRequest(StrictModel):
    """任务单人编辑锁申请、续约或接管请求。"""
    context_id: str = Field(description='可信上下文标识。')
    action: Literal['acquire', 'renew', 'takeover'] = Field(default='acquire', description='操作类型：acquire 申请锁、renew 续约锁、takeover 强刷原会话并接管编辑。')
    fencing_token: int | None = Field(default=None, ge=0, description='续约时可选携带的当前栅栏令牌。')


class WorkspaceLockResponse(BaseModel):
    """任务单人编辑锁操作响应。"""
    acquired: bool = Field(default=False, description='是否成功持有编辑锁。')
    renewed: bool = Field(default=False, description='续约操作时是否续约成功。')
    idle_released: bool = Field(default=False, description='续约期间是否因满 30 秒空闲自动刷盘并释放锁。')
    fencing_token: int = Field(default=0, description='最新栅栏令牌。')
    lock: WorkspaceLockSnapshot = Field(description='最新单人编辑锁快照。')
    synced_revision: int | None = Field(default=None, description='若接锁前自动对齐了 OSS 最新修订，返回同步后的修订号。')
    state: dict | None = Field(default=None, description='若接锁前自动对齐了最新修订，返回最新权威会话状态。')
    restore_warnings: list[str] = Field(default_factory=list, description='自动对齐期间的断链降级告警。')


class WorkspaceSaveRequest(StrictModel):
    """触发将当前会话快照落盘 OSS 的请求（自动保存、防抖保存或显式保存）。"""
    context_id: str = Field(description='可信上下文标识。')
    fencing_token: int | None = Field(default=None, ge=0, description='当前持锁栅栏令牌。')
    reason: str = Field(default='autosave', max_length=64, description='保存触发原因标签（如 debounce/max_wait/periodic/unload/manual）。')


class WorkspaceSaveResponse(BaseModel):
    """OSS 任务工作区落盘回执。"""
    workspace_revision: int = Field(description='最新落盘修订号（若内容未变化则返回原修订号）。')
    content_hash: str = Field(description='内容 SHA256 摘要。')
    deduplicated: bool = Field(description='本次落盘是否因内容与最新修订一致而跳过重复写入。')
    updated_at: str | None = Field(default=None, description='保存时间。')
    updated_by: str | None = Field(default=None, description='保存用户。')
    save_reason: str | None = Field(default=None, description='保存原因。')
    lock: WorkspaceLockSnapshot = Field(description='最新锁快照。')


class WorkspaceReleaseRequest(StrictModel):
    """主动完成编辑：先刷盘未落盘改动再释放任务编辑锁。"""
    context_id: str = Field(description='可信上下文标识。')
    fencing_token: int | None = Field(default=None, ge=0, description='当前持锁栅栏令牌。')


class WorkspaceReleaseResponse(BaseModel):
    """释放任务编辑锁回执。"""
    released: bool = Field(description='是否实际释放了本会话持有的锁。')
    workspace_revision: int = Field(description='释锁前最终已落盘修订号。')
    lock: WorkspaceLockSnapshot = Field(description='释锁后的最新锁快照。')


class WorkspaceRestoreRequest(StrictModel):
    """将当前会话恢复或同步至 OSS 最新修订或指定历史修订。"""
    context_id: str = Field(description='可信上下文标识。')
    revision: int | None = Field(default=None, ge=1, description='指定要恢复的修订号；省略表示恢复 OSS 最新修订。')


class WorkspaceRestoreResponse(BaseModel):
    """工作区恢复/同步回执。"""
    restored: bool = Field(description='是否找到并应用了已保存修订。')
    workspace_revision: int = Field(description='恢复后的修订号。')
    updated_at: str | None = Field(default=None, description='该修订的保存时间。')
    updated_by: str | None = Field(default=None, description='该修订的保存人。')
    restore_warnings: list[str] = Field(default_factory=list, description='失效文件降级跳过告警列表。')
    state: dict = Field(description='恢复后的完整权威会话状态。')
    lock: WorkspaceLockSnapshot = Field(description='当前任务锁快照。')
