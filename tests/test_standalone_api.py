"""独立入口的真实网格导入、Trame会话、配置保存及裁剪范围验收。"""
import sys
from pathlib import Path
import pytest
import vtk
from fastapi.testclient import TestClient
from ai4e_viz.modules.dataAssets import source_fingerprint
from ai4e_viz.service.api import app
from ai4e_viz.service.runtime import Runtime
from ai4e_viz.modules.visPhysField import default_spec


@pytest.fixture
def workspace(tmp_path):
    """用临时真实网格及独立运行时隔离测试，避免写演示数据。"""
    path=tmp_path/'grid.vti'
    mesh=vtk.vtkImageData()
    mesh.SetDimensions(4,4,4)
    field=vtk.vtkDoubleArray()
    field.SetName('pressure')
    for i in range(64):
        field.InsertNextValue(i)
    mesh.GetPointData().AddArray(field)
    writer=vtk.vtkXMLImageDataWriter()
    writer.SetInputData(mesh)
    writer.SetFileName(str(path))
    writer.Write()
    app.state.runtime=Runtime()
    ref={'asset_id':'grid','revision':source_fingerprint(path)}
    context=app.state.runtime.register({'username':'zhangsan','scope':{'scope_id':'p:t','project_id':'p','task_id':'t','root':str(tmp_path/'visualizations'),'writable':True},'sources':[{'id':'grid','ref':ref}],'bindings':[{'ref':ref,'path':str(path)}],'file_roots':{'jobs':{'name':'作业结果','path':str(tmp_path)}}})
    app.state.default_context_id=context['context_id']
    with TestClient(app) as client:
        yield client,context['context_id'],path


def test_only_physical_entry_and_api_are_published(workspace):
    """独立装配不加载平台模块，根地址和前端构建产物均可访问。"""
    client,context,_=workspace
    assert client.get('/').status_code==200
    assert client.get('/api/bootstrap').json()=={'context_id':context}
    assert client.get('/api/health').json()['ok']
    for path in ['/api/reports','/api/recommendations','/api/catalog','/api/geometry']:
        assert client.get(path).status_code==404
    assert not any(name.startswith(('ai4e_viz.modules.report','ai4e_viz.modules.automation','ai4e_viz.modules.MCP')) for name in sys.modules)
    summary=client.get('/api/contexts/'+context).json()
    assert 'path' not in str(summary)


def test_upload_append_save_and_read_actual_session(workspace):
    """真实上传文件加入工作进程后，保存和读回必须保留两份来源与着色配置。"""
    client,context,path=workspace
    response=client.post('/api/phys/sessions',json={'context_id':context,'spec':default_spec(app.state.runtime.context(context)['sources'])})
    assert response.status_code==200,response.text
    session=response.json()['session_id']
    base='/api/phys/sessions/'+session
    upload=client.post('/api/artifacts',files={'files':('uploaded.vti',path.read_bytes(),'application/octet-stream')})
    assert upload.status_code==201,upload.text
    item=upload.json()['items'][0]['artifact']
    assert 'file_path' not in item
    assert client.post(base+'/sources',json={'context_id':context,'asset_id':item['artifact_id']}).status_code==200
    result=client.post(base+'/commands',json={'context_id':context,'command':{'operation':'snapshot'}})
    spec=result.json()['spec']
    assert len(spec['sources'])==2
    saved=client.post('/api/visualizations',json={'context_id':context,'name':'独立测试','spec':spec,'request_id':'standalone-test'})
    assert saved.status_code==201,saved.text
    identity=saved.json()['visualization_id']
    restored=client.get('/api/visualizations/'+identity,params={'context_id':context})
    assert restored.json()['spec']==spec
    assert client.delete(base,params={'context_id':context}).status_code==200
    rejected=client.post('/api/artifacts',files={'files':('bad.txt',b'not a mesh')})
    assert rejected.status_code==422


def test_empty_workspace_server_file_and_saved_revision(workspace):
    """空启动、原路径打开、失败保留与保存重开在真实工作进程中串联验收。"""
    client,context,path=workspace
    before=path.read_bytes()
    uploaded_before=client.get('/api/artifacts').json()
    session=client.post('/api/phys/sessions',json={'context_id':context}).json()
    assert session['snapshot']['spec']['sources']==[]
    assert session['snapshot']['spec']['pipeline']==[]
    base='/api/phys/sessions/'+session['session_id']
    listing=client.get('/api/server-files',params={'context_id':context}).json()
    assert listing['roots']==[{'text':'作业结果','value':'jobs'}]
    assert {'name':'grid.vti','path':'grid.vti','directory':False} in listing['items']
    assert str(path.parent) not in str(listing)
    opened=client.post(base+'/files',json={'context_id':context,'root_id':'jobs','path':'grid.vti'})
    assert opened.status_code==200,opened.text
    spec=opened.json()['spec']
    assert len(spec['sources'])==1 and spec['sources'][0]['name']=='grid.vti'
    binding=app.state.runtime.context(context)['bindings'][-1]
    assert binding['path']==str(path)
    assert path.read_bytes()==before
    assert client.get('/api/artifacts').json()==uploaded_before
    # 损坏或越界文件不能替换已有场景和已发布绑定。
    bad=path.with_name('broken.vti');bad.write_text('broken mesh')
    path.with_name('broken.vtm').write_text('<broken')
    for name in ['broken.vti','broken.vtm','../grid.vti',str(path),'gone.vti']:
        result=client.post(base+'/files',json={'context_id':context,'root_id':'jobs','path':name})
        assert result.status_code in (404,422),result.text
        actual=client.post(base+'/commands',json={'context_id':context,'command':{'operation':'snapshot'}}).json()['spec']
        assert actual==spec
        assert app.state.runtime.context(context)['bindings'][-1]==binding
    assert client.post(base+'/files',json={'context_id':'wrong','root_id':'jobs','path':'grid.vti'}).status_code==422
    assert client.post(base+'/files',json={'context_id':context,'root_id':'jobs','path':'grid.vti','block':True}).status_code==422
    saved=client.post('/api/visualizations',json={'context_id':context,'name':'服务器结果','spec':spec,'request_id':'server-result'})
    assert saved.status_code==201,saved.text
    identity=saved.json()['visualization_id']
    restored=client.get('/api/visualizations/'+identity,params={'context_id':context}).json()['spec']
    assert restored==spec
    other=client.post('/api/phys/sessions',json={'context_id':context}).json()
    assert other['snapshot']['spec']['sources']==[]
    other_base='/api/phys/sessions/'+other['session_id']
    reopened=client.post(other_base+'/commands',json={'context_id':context,'command':{'operation':'apply','spec':restored}})
    assert reopened.status_code==200,reopened.text
    assert reopened.json()['spec']==spec
    for url in [base,other_base]:
        assert client.delete(url,params={'context_id':context}).status_code==200


def test_examples_are_explicit_and_unknown_context_is_rejected(workspace):
    """案例必须手动选择；新工作区不加载案例，错误身份不能打开数据。"""
    client,context,_=workspace
    assert client.get('/api/examples',params={'context_id':'wrong'}).status_code==422
    assert client.get('/api/server-files',params={'context_id':'wrong'}).status_code==422
    examples=client.get('/api/examples',params={'context_id':context}).json()['items']
    assert examples==[{'id':'turbine-blade','name':'涡轮叶片'}]
    session=client.post('/api/phys/sessions',json={'context_id':context}).json()
    assert session['snapshot']['spec']['sources']==[]
    base='/api/phys/sessions/'+session['session_id']
    assert client.post(base+'/examples',json={'context_id':context,'example_id':'../outside'}).status_code==422
    result=client.post(base+'/examples',json={'context_id':context,'example_id':'turbine-blade'})
    assert result.status_code==200,result.text
    assert len(result.json()['spec']['sources'])==1
    assert result.json()['spec']['sources'][0]['name']=='涡轮叶片'
    assert result.json()['datasets'][result.json()['spec']['sources'][0]['id']]['points']==30720
    client.delete(base,params={'context_id':context})
