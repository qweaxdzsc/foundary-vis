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
export interface DirectoryPage {username:string|null;roots:{text:string;value:string}[];root_id:string;directory:string;items:{name:string;path:string;directory:boolean}[];offset:number;more:boolean}
export interface Asset {visualization_id:string;name:string;revision:number;content_hash:string;kind:string;spec?:Spec}
export type ExportJob=components['schemas']['ExportJob'];
export type PublicAsset=components['schemas']['PublicAsset'];
export type PublicAssetList=components['schemas']['PublicAssetList'];
export type UploadedAsset=components['schemas']['UploadedAsset'];
export type UploadedAssetList=components['schemas']['UploadedAssetList'];
