"""服务器目录授权、无复制引用及案例隔离的业务测试。"""

from pathlib import Path

import pytest

from ai4e_viz.modules.dataAssets import list_server_files, server_file_binding, list_examples
from ai4e_viz.service.runtime import Runtime


@pytest.fixture
def roots(tmp_path):
    """创建受控目录及根外文件，不接触实际工作文件。"""
    folder=tmp_path/'jobs'
    folder.mkdir()
    (folder/'任务一').mkdir()
    (folder/'任务一'/'结果.vtk').write_text('mesh bytes')
    (folder/'hidden.bin').write_text('ignored')
    (folder/'.secret.vtk').write_text('hidden')
    (tmp_path/'outside.vtk').write_text('outside')
    (folder/'escape.vtk').symlink_to(tmp_path/'outside.vtk')
    (folder/'outside-dir').symlink_to(tmp_path,target_is_directory=True)
    return {'username':'zhangsan','file_roots':{'jobs':{'name':'作业结果','path':str(folder)}}}


def test_listing_reads_only_metadata_and_supports_navigation(roots,monkeypatch):
    """列表不能读取资源内容，子目录和文件名使用相对路径。"""
    def unexpected(*args,**kwargs):
        """目录浏览读取内容即视为失败。"""
        raise AssertionError('directory listing read file bytes')
    monkeypatch.setattr(Path,'open',unexpected)
    listing=list_server_files(roots)
    assert listing['items']==[{'name':'任务一','path':'任务一','directory':True},
                              {'name':'.secret.vtk','path':'.secret.vtk','directory':False}]
    nested=list_server_files(roots,'jobs','任务一')
    assert nested['directory']=='任务一'
    assert nested['items']==[{'name':'结果.vtk','path':'任务一/结果.vtk','directory':False}]
    assert list_server_files({})['roots']==[]


@pytest.mark.parametrize('relative',['../outside.vtk','/etc/passwd','escape.vtk','outside-dir/outside.vtk','hidden.bin',''])
def test_open_cannot_escape_root_or_use_unsupported_file(roots,relative):
    """拒绝父目录、绝对路径、软链接逃逸、非网格与目录本身。"""
    with pytest.raises(ValueError):
        server_file_binding(roots,'jobs',relative)


def test_original_file_is_referenced_without_copy_or_move(roots):
    """文件保持在原目录，固定内容身份只交接内部绑定。"""
    root=Path(roots['file_roots']['jobs']['path'])
    before=set(root.rglob('*'))
    binding=server_file_binding(roots,'jobs','任务一/结果.vtk')
    assert binding['bindings'][0]['path']==str(root/'任务一/结果.vtk')
    assert binding['sources'][0]['name']=='结果.vtk'
    assert set(root.rglob('*'))==before
    with pytest.raises(ValueError,match='未授权'):
        list_server_files(roots,'unknown')
    with pytest.raises(FileNotFoundError):
        server_file_binding(roots,'jobs','missing.vtk')


def test_directory_pages_and_root_validation(roots,tmp_path):
    """目录分页可连续读取，失效根和非法分页不会冒充空结果。"""
    root=Path(roots['file_roots']['jobs']['path'])
    for index in range(105):
        (root/f'{index:03}.vtk').touch()
    first=list_server_files(roots)
    second=list_server_files(roots,'jobs',offset=100)
    assert len(first['items'])==100 and first['more']
    assert len(second['items'])==7 and not second['more']
    assert not {v['path'] for v in first['items']} & {v['path'] for v in second['items']}
    with pytest.raises(ValueError):
        list_server_files(roots,offset=-1)
    with pytest.raises(ValueError):
        Runtime().register({'username':'zhangsan','file_roots':{'bad':{'name':'bad','path':str(tmp_path/'missing')}}})
    assert [example['id'] for example in list_examples()][:2] == ['blunt-fin-flow', 'turbine-blade']


def test_unreadable_directory_returns_visible_permission_error(roots,monkeypatch):
    """权限不足返回明确403且不泄露机器路径，不能冒充空目录。"""
    from fastapi.testclient import TestClient
    from ai4e_viz.service.api import app

    runtime=Runtime()
    monkeypatch.setattr(app.state,'runtime',runtime)
    context=runtime.register(roots)['context_id']
    def denied(path):
        """模拟部署目录没有读取权限的文件系统行为。"""
        raise PermissionError('private-host-path')
    monkeypatch.setattr(Path,'iterdir',denied)
    with TestClient(app) as client:
        result=client.get('/api/server-files',params={'context_id':context})
        assert result.status_code==403
        assert result.json()=={'detail':'服务没有读取该文件或目录的权限'}


def test_trusted_registration_user_isolation_and_no_browser_escalation(tmp_path,monkeypatch):
    """可信宿主分发每次能力，姓名和同名根不能跨上下文提权。"""
    from fastapi.testclient import TestClient
    from ai4e_viz.service.api import app

    runtime=Runtime()
    monkeypatch.setattr(app.state,'runtime',runtime)
    monkeypatch.delattr(app.state,'default_context_id',raising=False)
    token={'Authorization':'Bearer '+runtime.control_token}
    alice=tmp_path/'alice';bob=tmp_path/'bob'
    alice.mkdir();bob.mkdir()
    (alice/'甲.vtk').write_text('alice');(bob/'乙.vtk').write_text('bob')
    def grant(username,path):
        """模拟已认证宿主提供目录，不把控制凭据交给浏览器。"""
        return {'username':username,'file_roots':{'jobs':{'name':'我的作业','path':str(path)}}}
    with TestClient(app) as client:
        for headers in ({},{'Authorization':'Bearer wrong'}):
            assert client.post('/api/contexts',headers=headers,json=grant('alice',alice)).status_code==403
        for value in ({'file_roots':{}},grant('  ',alice),grant('alice',tmp_path/'missing'),grant('alice',Path('relative'))):
            assert client.post('/api/contexts',headers=token,json=value).status_code==422
        a=client.post('/api/contexts',headers=token,json=grant('alice',alice))
        b=client.post('/api/contexts',headers=token,json=grant('bob',bob))
        assert a.status_code==b.status_code==201
        aid,bid=a.json()['context_id'],b.json()['context_id']
        assert aid!=bid
        assert str(tmp_path) not in a.text and runtime.control_token not in a.text
        assert a.json()['workspace_url']=='/workspace/?context='+aid
        # 注册不会公开为默认bootstrap，知道另一个人的姓名也不能拿到其能力。
        assert client.get('/api/bootstrap').status_code==503
        for identity,name in ((aid,'甲.vtk'),(bid,'乙.vtk')):
            listing=client.get('/api/server-files',params={'context_id':identity,'username':'bob','path':str(bob)})
            assert listing.status_code==200
            assert [item['name'] for item in listing.json()['items']]==[name]
        assert client.get('/api/server-files',params={'context_id':aid,'root_id':'bob'}).status_code==422
        assert client.get('/api/server-files',params={'context_id':aid,'directory':'../bob'}).status_code==422
        with pytest.raises(ValueError):
            server_file_binding(runtime.context(aid),'jobs','../bob/乙.vtk')
        assert client.get('/api/contexts/'+aid).json()['username']=='alice'
        # 装配复制授权清单，调用方后续修改对象不能扩大已发出的权限。
        original=grant('alice',alice);registered=runtime.register(original)['context_id']
        original['file_roots']['jobs']['path']=str(bob)
        assert runtime.context(registered)['file_roots']['jobs']['path']==str(alice)


@pytest.mark.parametrize('username',[None,'', '  ', 'a\nb', 'x'*129])
def test_file_grants_require_explicit_username(roots,username):
    """不得由浏览器或空用户继承其他人的目录。"""
    with pytest.raises(ValueError,match='用户名'):
        Runtime().register({**roots,'username':username})


def test_replaced_authorized_root_symlink_is_rejected(tmp_path):
    """授权根被替换为外部软链接后不能扩大已发出的目录权限。"""
    root=tmp_path/'original';root.mkdir()
    outside=tmp_path/'outside';outside.mkdir();(outside/'private.vtk').touch()
    runtime=Runtime()
    registered=runtime.register({'username':'alice','file_roots':{'jobs':{'name':'作业','path':str(root)}}})
    root.rmdir();root.symlink_to(outside,target_is_directory=True)
    with pytest.raises(ValueError,match='目录已变更'):
        list_server_files(runtime.context(registered['context_id']))
    runtime.shutdown()


def test_cli_accepts_username_and_explicit_directory(tmp_path,monkeypatch):
    """实际CLI解析用户名与目录，在启动服务器前完成可信授权装配。"""
    import json
    import sys
    import uvicorn
    from ai4e_viz import cli
    from ai4e_viz.service.api import app

    runtime=Runtime()
    monkeypatch.setattr(app.state,'runtime',runtime)
    context=tmp_path/'context.json';context.write_text(json.dumps({'username':'previous','file_roots':{}}))
    calls=[]
    monkeypatch.setattr(uvicorn,'run',lambda *args,**kwargs:calls.append(kwargs))
    monkeypatch.setattr(sys,'argv',['ai4e-vis','--context',str(context),'--username','zhangsan','--file-root','结果='+str(tmp_path)])
    cli.main()
    actual=runtime.context(app.state.default_context_id)
    assert actual['username']=='zhangsan'
    assert actual['file_roots']=={'cli-0':{'name':'结果','path':str(tmp_path.resolve())}}
    assert calls[0]['host']=='127.0.0.1'
    monkeypatch.setattr(sys,'argv',['ai4e-vis','--username','zhangsan'])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code==2
    runtime.shutdown()


def test_absolute_location_uses_existing_grants_and_metadata_only(roots, monkeypatch):
    """完整文件/目录路径定位复用授权，浏览不读取资源字节、不绕过软链接边界。"""
    from ai4e_viz.modules.dataAssets import locate_server_file
    base = Path(roots['file_roots']['jobs']['path'])
    def unexpected(*args, **kwargs):
        """路径定位不能读整个大资源。"""
        raise AssertionError('locate read file bytes')
    monkeypatch.setattr(Path, 'open', unexpected)
    assert locate_server_file(roots, str(base)) == {'root_id':'jobs','directory':'','selection':None}
    assert locate_server_file(roots, str(base/'任务一')) == {'root_id':'jobs','directory':'任务一','selection':None}
    assert locate_server_file(roots, '"'+str(base/'任务一/结果.vtk')+'"') == {
        'root_id':'jobs','directory':'任务一','selection':{'root_id':'jobs','path':'任务一/结果.vtk'}}
    for location in (str(base.parent/'outside.vtk'), str(base/'escape.vtk'), str(base/'outside-dir'),
                     str(base/'hidden.bin'), str(base/'../outside.vtk'), 'relative.vtk'):
        with pytest.raises(ValueError):
            locate_server_file(roots, location)
    with pytest.raises(FileNotFoundError):
        locate_server_file(roots, str(base/'missing.vtk'))


def test_location_http_keeps_context_boundary(roots, monkeypatch):
    """地址只是一种定位输入；上下文能力和现有文件打开权限不变。"""
    from fastapi.testclient import TestClient
    from ai4e_viz.service.api import app
    runtime=Runtime();monkeypatch.setattr(app.state,'runtime',runtime)
    context=runtime.register(roots)['context_id']
    base=Path(roots['file_roots']['jobs']['path'])
    with TestClient(app) as client:
        assert client.get('/api/server-files/locate',params={'context_id':context,'location':str(base/'任务一/结果.vtk')}).json()['selection']['path']=='任务一/结果.vtk'
        assert client.get('/api/server-files/locate',params={'context_id':context,'location':str(base.parent/'outside.vtk')}).status_code==422
        assert client.get('/api/server-files/locate',params={'context_id':'unknown','location':str(base)}).status_code!=200
