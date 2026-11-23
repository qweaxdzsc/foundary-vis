"""独立三维工作台的网格上传、登记和文件定位，不提供推荐或平台资产页面。"""
import hashlib
from pathlib import Path
from ai4e_viz.infrastructure.config import runtime_paths
from .repository import get_artifact, list_artifacts, store_uploaded_bytes, upsert_artifact


def public_asset(item):
    """只向浏览器提供网格身份和名称，不暴露实际机器路径。"""
    return {key: item.get(key) for key in ('artifact_id', 'name', 'format', 'size_bytes', 'updated_at')} | {'id':item['artifact_id'], 'leaf':True}


def list_data_assets():
    """列出独立工作台已上传的网格。"""
    return [public_asset(item) for item in list_artifacts()]


def register_uploaded_asset(filename, content):
    """先验证网格可读再登记，失败文件不进入可选来源。"""
    from ai4e_viz.readers.mesh import read_mesh
    suffix=Path(filename).suffix.lower()
    if suffix not in {'.vtk','.vtu','.vtp','.vti','.vts','.vtr','.vtkhdf','.vtkh5','.stl','.ply','.obj'}:
        raise ValueError('请上传独立的 VTK 网格或几何文件；复合网格须通过启动 context 绑定。')
    digest=hashlib.sha256(content).hexdigest()
    path=store_uploaded_bytes(content,filename,digest,runtime_paths().objects/'datasets')
    mesh=read_mesh(path)
    if not mesh.GetNumberOfPoints():
        raise ValueError('网格没有可显示的点')
    saved=upsert_artifact({'artifact_id':'mesh-'+digest[:24], 'name':Path(filename).name, 'file_name':path.name, 'file_path':str(path), 'format':suffix[1:].upper(), 'sha256':digest, 'size_bytes':len(content), 'declared_kind':'field', 'source':'uploaded'})
    return {'artifact':public_asset(saved), 'artifact_id':saved['artifact_id']}


def resolve_data_asset_file(asset_id):
    """将已登记身份解析为工作台内部路径。"""
    item=get_artifact(asset_id)
    return public_asset(item), item['file_path']
