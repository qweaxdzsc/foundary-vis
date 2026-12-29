/** 工作台显示投影类型；业务请求/响应模型从后端OpenAPI生成，不在此定义第二份校验规则。 */
import type {components} from './generated/openapi';
export type BackendSceneSpec=components['schemas']['SceneSpec'];
export type BackendSnapshot=components['schemas']['SceneSnapshot'];
export type BackendState=components['schemas']['TypedSessionState'];
export type Command=components['schemas']['Version2SessionCommand']['command'];
export type Query=Omit<components['schemas']['Query'],'normalized'> & {normalized?:boolean};
export type Json = null | boolean | number | string | Json[] | { [key:string]: Json };
export type Data = Record<string, any>;
export type ViewMode = 'local' | 'remote';
export type Camera=components['schemas']['Camera'];
export type Field=components['schemas']['DatasetFieldMetadata'];
export type View=components['schemas']['SceneView'];
export type Layer=components['schemas']['SceneLayer'];
export type Spec=BackendSceneSpec;
export type Snapshot=BackendSnapshot;
export type SessionState=BackendState;
/** 编辑器可同时选择来源、过滤器或Probe；可编辑键直接取自生成模型，不另定义科学契约。 */
export type Node=Partial<components['schemas']['PipelineNode'] & components['schemas']['SceneSource'] & components['schemas']['SceneProbe']> & {id:string};
export type RenderConnection=components['schemas']['RenderConnection'];
/** 媒体元信息：图片与视频分辨率、格式、页数、时长、帧率及是否需转码。 */
export interface MediaMeta {kind:'image'|'video';format:string;mime_type:string;size_bytes:number;width?:number|null;height?:number|null;color_mode?:string|null;frames?:number|null;animated?:boolean;duration?:number|null;fps?:number|null;codec?:string|null;needs_transcode?:boolean}
export interface DirectoryPage {username:string|null;roots:{text:string;value:string}[];root_id:string;directory:string;items:{name:string;path:string;directory:boolean;kind?:'data'}[];offset:number;more:boolean}
/** 数据文件一页：表格列与行、总行数、文本前段；NPZ/PT 带数组成员。 */
export interface DataPreview {name:string;format:string;kind:'table'|'text';columns:string[];rows:(number|string|null)[][];total_rows:number;offset:number;text:string;truncated?:boolean;members?:{name:string;shape:number[];dtype:string}[];member?:string;shape?:number[];dtype?:string;note?:string}
/** 张量切片：values 为 [Y 行][X 列] 降采样值（null 为缺测），stride 为 [X 步长, Y 步长]。 */
export interface TensorStats {min:number|null;max:number|null;mean:number|null;std:number|null;missing:number;count:number}
export interface TensorSlice {member:string;members:{name:string;shape:number[];dtype:string}[];shape:number[];dtype:string;x:number|null;y:number|null;facet:number|null;index:number[];values:(number|null)[][];stride:[number,number];slice_stats:TensorStats;global:TensorStats&{histogram:{edges:number[];counts:number[]};sampled:boolean};facets:{index:number;values:(number|null)[][];stride:[number,number];stats:TensorStats}[];note:string}
export interface Asset {visualization_id:string;name:string;revision:number;content_hash:string;kind:string;spec?:Spec}
export type ExportJob=components['schemas']['ExportJob'];
export type PublicAsset=components['schemas']['PublicAsset'];
export type PublicAssetList=components['schemas']['PublicAssetList'];
export type UploadedAsset=components['schemas']['UploadedAsset'];
export type UploadedAssetList=components['schemas']['UploadedAssetList'];
export type WorkspaceDataAsset=components['schemas']['WorkspaceDataAsset'];
export type WorkspaceDataWindow=components['schemas']['WorkspaceDataWindow'];
export type WorkspaceUiState=components['schemas']['WorkspaceUiState'];
export type WorkspaceUiUpdateRequest=components['schemas']['WorkspaceUiUpdateRequest'];
export type SessionRenderRequest=components['schemas']['SessionRenderRequest'];
export type ActiveSessionItem=components['schemas']['ActiveSessionItem'];
export type ActiveSessionList=components['schemas']['ActiveSessionList'];
export type BatchCommandRequest=components['schemas']['BatchCommandRequest'];
export type WorkspaceLockSnapshot=components['schemas']['WorkspaceLockSnapshot'];
export type TaskWorkspaceRevisionItem=components['schemas']['TaskWorkspaceRevisionItem'];
export type TaskWorkspaceInfo=components['schemas']['TaskWorkspaceInfo'];
export type WorkspaceLockResponse=components['schemas']['WorkspaceLockResponse'];
export type WorkspaceSaveResponse=components['schemas']['WorkspaceSaveResponse'];
export type WorkspaceReleaseResponse=components['schemas']['WorkspaceReleaseResponse'];
export type WorkspaceRestoreResponse=components['schemas']['WorkspaceRestoreResponse'];
export interface CreateSessionOptions {warmup?:boolean;restoreTaskWorkspace?:boolean;workspaceRevision?:number;clientSource?:'studio'|'standalone'}
