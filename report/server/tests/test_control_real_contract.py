"""按本地与 staging 最新 Control OpenAPI 真实响应结构验证 Report 适配层，不依赖或修改 Control。"""
import asyncio
import io
import httpx
from PIL import Image

from ai4e_report.adapters.control import Actor, ControlArtifacts, ControlClient, ControlMonitoring, ControlResources, Credentials
from ai4e_report.contracts import Job, SourceRef
from ai4e_report.infrastructure.blobs import BlobStore


def test_real_control_jobs_steps_and_environment_with_details_and_fallback(settings):
    """覆盖真实无 name 版本描述、步骤节点名补全、最新 /details 环境及 404 降级。"""
    async def scenario():
        """按最新 Control OpenAPI 响应结构构造无外壳 JSON，验证双模式环境适配。"""
        details_mode = {'enabled': True}
        monitoring_mode = {'state': 'ready'}

        def respond(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith('/versions'):
                return httpx.Response(200, json={
                    'capabilities': {'view': {'allowed': True}},
                    'data': [{
                        'version_id': 'v1',
                        'project_id': 'p1',
                        'task_id': 't1',
                        'description': '稳态基准版本',
                        'revision': 3,
                        'state': 'active',
                        'run_count': 1,
                    }],
                })
            if path.endswith('/versions/v1/runs'):
                return httpx.Response(200, json={
                    'capabilities': {'view': {'allowed': True}},
                    'data': [{
                        'id': 'run_001',
                        'status': 'succeeded',
                        'phase': 'completed',
                        'revision': 3,
                        'created_at': '2026-12-10T08:00:00Z',
                        'submitted_at': '2026-12-10T08:00:02Z',
                        'started_at': '2026-12-10T08:00:05Z',
                        'finished_at': '2026-12-10T08:10:05Z',
                        'duration_seconds': 600.0,
                    }],
                })
            if path.endswith('/runs/run_001'):
                return httpx.Response(200, json={
                    'id': 'run_001',
                    'project_id': 'p1',
                    'task_id': 't1',
                    'version_id': 'v1',
                    'compilation_id': 'cmp_001',
                    'revision': 3,
                    'status': 'succeeded',
                    'compute_origin': 'staging-compute',
                    'execution': {'profile': 'gpu-a100', 'allocation': {'cpu_cores': 8, 'gpu_count': 1, 'memory_gib': 32, 'walltime_seconds': 3600}},
                    'resolved_execution': {'profile': 'gpu-a100', 'allocation': {'cpu_cores': 8, 'gpu_count': 1, 'memory_gib': 32, 'walltime_seconds': 3600}},
                    'steps': [
                        {'step_id': 'step_prep', 'node_id': 'n_prep', 'status': 'succeeded', 'started_at': '2026-12-10T08:00:05Z', 'finished_at': '2026-12-10T08:02:05Z'},
                        {'step_id': 'step_train', 'node_id': 'n_train', 'status': 'succeeded', 'started_at': '2026-12-10T08:02:05Z', 'finished_at': '2026-12-10T08:10:05Z'},
                    ],
                })
            if path.endswith('/compilations/cmp_001'):
                return httpx.Response(200, json={
                    'id': 'cmp_001',
                    'project_id': 'p1',
                    'task_id': 't1',
                    'version_id': 'v1',
                    'revision': 3,
                    'awf_yaml': 'nodes: []\n',
                    'document': {
                        'nodes': [
                            {'id': 'n_prep', 'name': '训练数据准备'},
                            {'id': 'n_train', 'name': '模型训练'},
                        ],
                        'edges': [],
                    },
                })
            if path.endswith('/runs/run_001/details'):
                assert request.url.params.get('section') == 'environment'
                if not details_mode['enabled']:
                    return httpx.Response(404, json={'error': {'code': 'not_found'}})
                return httpx.Response(200, json={
                    'schema_version': 'job-query/1',
                    'section': 'environment',
                    'view': 'summary',
                    'meta': {'schema_version': 'job-query/1', 'revision': 3, 'read_state': 'ready'},
                    'payload': {'python': '3.12.7', 'cuda': '12.4'},
                })
            if path.endswith('/tasks/t1/monitoring'):
                if monitoring_mode['state'] == 'disabled':
                    return httpx.Response(200, json={'status': 'disabled', 'jobs': [], 'truncated': False})
                return httpx.Response(200, json={
                    'status': 'ready',
                    'truncated': False,
                    'jobs': [{
                        'id': 'run_001',
                        'version_id': 'v1',
                        'tracking_runs': [{
                            'id': 'a' * 32,
                            'name': 'Train',
                            'call_path': 'Train',
                            'attempt': 1,
                            'metrics': [{'key': 'train/loss', 'value': 0.001, 'step': 10, 'timestamp': 1000}],
                            'tags': [
                                {'key': 'awf.runtime.python', 'value': '3.12.7'},
                                {'key': 'awf.resource.gpu', 'value': 'NVIDIA A100 80GB'},
                                {'key': 'unit.train/loss', 'value': 'L2'},
                            ],
                        }],
                    }],
                })
            return httpx.Response(404)

        client = ControlClient(settings, httpx.MockTransport(respond))
        resources = ControlResources(client)
        monitoring = ControlMonitoring(client)
        actor = Actor('u1', 'p1', 't1', True, False)
        creds = Credentials('cookie', 'csrf')
        job = Job(key='j1', version_id='v1', revision=3, run_id='run_001')

        # A1: 版本列表透传真实 description
        directory = await resources.jobs(actor, creds)
        assert directory['versions'][0]['description'] == '稳态基准版本'

        # A2: 步骤用固定编译画布补齐中文节点名
        step_run = await resources.steps(actor, job, creds)
        assert [s['name'] for s in step_run['steps']] == ['训练数据准备', '模型训练']

        # A3a: 最新 Control 具备 /details?section=environment 且 MLflow 就绪
        env_full = await resources.environment(actor, job, creds, monitoring=monitoring)
        assert env_full['execution']['profile'] == 'gpu-a100'
        assert env_full['details'] == {'python': '3.12.7', 'cuda': '12.4'}
        assert env_full['runtime_tags']['awf.resource.gpu'] == 'NVIDIA A100 80GB'
        assert env_full['source_states']['details']['state'] == 'ready'
        assert env_full['source_states']['monitoring']['state'] == 'ready'

        # A3b: 无 /details (404) 且 MLflow disabled 时平滑降级，不报错不填造
        details_mode['enabled'] = False
        monitoring_mode['state'] = 'disabled'
        env_fallback = await resources.environment(actor, job, creds, monitoring=monitoring)
        assert env_fallback['execution']['allocation']['cpu_cores'] == 8
        assert env_fallback['details'] is None
        assert env_fallback['source_states']['details']['state'] == 'unavailable'
        assert env_fallback['source_states']['monitoring']['state'] == 'disabled'

        # B3 后端态：监控未启用时目录返回清晰中文原因
        mon_cat = await monitoring.catalog(actor, job, creds)
        assert mon_cat['state'] == 'disabled' and '未启用' in mon_cat['reason']
        await client.close()

    asyncio.run(scenario())


def test_control_native_artifacts_adapter_catalog_preview_and_collect(settings):
    """验证最新 Control job-query/1 /artifacts 与 /artifacts/content 独立适配器。"""
    async def scenario():
        """提供一张 PNG 与一份 CSV 产物，校验分页目录、缩略图预览和完整固化。"""
        buf = io.BytesIO()
        Image.new('RGB', (16, 12), '#146b8c').save(buf, format='PNG')
        png_bytes = buf.getvalue()
        csv_bytes = b'case,rel_l2\ncase-001,0.0012\ncase-002,0.0018\n'

        def respond(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path.endswith('/artifacts'):
                return httpx.Response(200, json={
                    'section': 'artifacts',
                    'view': 'summary',
                    'meta': {'schema_version': 'job-query/1', 'revision': 1, 'read_state': 'ready'},
                    'payload': {
                        'items': [
                            {'id': 'art_png', 'step_id': 'Visualize', 'path': 'fields/speed.png', 'name': 'speed.png', 'media_type': 'image/png'},
                            {'id': 'art_csv', 'step_id': 'Evaluate', 'path': 'summary.csv', 'name': 'summary.csv', 'media_type': 'text/csv'},
                        ],
                        'next_cursor': None,
                    },
                })
            if path.endswith('/artifacts/content'):
                art_id = request.url.params.get('id')
                if art_id == 'art_png':
                    return httpx.Response(200, content=png_bytes, headers={'content-type': 'image/png'})
                if art_id == 'art_csv':
                    return httpx.Response(200, content=csv_bytes, headers={'content-type': 'text/csv'})
            return httpx.Response(404)

        client = ControlClient(settings, httpx.MockTransport(respond))
        blobs = BlobStore(settings.data_root, settings.max_snapshot_bytes)
        adapter = ControlArtifacts(client, blobs)
        actor = Actor('u1', 'p1', 't1', True, False)
        creds = Credentials('cookie', 'csrf')
        job = Job(key='j1', version_id='v1', revision=1, run_id='run_001')

        cat = await adapter.catalog(actor, creds, job, 'artifacts')
        assert cat['state'] == 'ready' and len(cat['items']) == 2
        png_src = SourceRef.model_validate(cat['items'][0]['source'])
        csv_src = SourceRef.model_validate(cat['items'][1]['source'])

        preview_img = await adapter.preview(actor, creds, job, png_src)
        assert preview_img['thumbnail'].startswith('data:image/png;base64,')
        preview_tbl = await adapter.preview(actor, creds, job, csv_src)
        assert preview_tbl['columns'] == ['case', 'rel_l2'] and preview_tbl['total_rows'] == 2

        img_data, img_prov = await adapter.collect(actor, creds, job, 'image', [png_src], None, {})
        assert img_data['kind'] == 'image' and img_prov['provider'] == 'control_artifacts'
        tbl_data, _ = await adapter.collect(actor, creds, job, 'table', [csv_src], None, {})
        assert tbl_data['kind'] == 'table' and len(tbl_data['rows']) == 2
        await client.close()

    asyncio.run(scenario())


def test_fixed_revision_and_absent_run_inputs(settings):
    """空编译只从运行绑定修订补画布，不用当前版或监控轨迹冒充运行输入。"""
    from ai4e_report.modules.catalog.application import CatalogService
    from ai4e_report.infrastructure.errors import ReportError
    import pytest

    async def scenario():
        """模拟历史作业缺失环境、步骤以及空白 YAML。"""
        scope = dict(project_id='p1', task_id='t1', version_id='v1', revision=3)
        revision = {**scope, 'document': {'nodes': [{'name': '训练'}]}}
        calls = []

        def respond(request):
            """限制访问路径，只接受作业固定历史与按作业过滤的监控。"""
            path = request.url.path
            calls.append(path)
            if path.endswith('/runs/run1'):
                return httpx.Response(200, json={**scope, 'id': 'run1', 'compilation_id': 'cmp1', 'steps': []})
            if path.endswith('/compilations/cmp1'):
                return httpx.Response(200, json={**scope, 'id': 'cmp1', 'awf_yaml': ' ', 'document': {'nodes': []}})
            if path.endswith('/revisions/3'):
                assert request.url.params['document_schema'] == 'foundry.workflow/v2'
                return httpx.Response(200, json=revision)
            if path.endswith('/details'):
                return httpx.Response(409, json={'code': 'foundry_compute_target_mismatch'})
            if path.endswith('/monitoring'):
                return httpx.Response(200, json={'status': 'ready', 'jobs': [{
                    'id': 'run1', 'version_id': 'v1', 'tracking_runs': [{'name': '工况一', 'tags': [], 'metrics': []}],
                }]})
            raise AssertionError(path)

        client = ControlClient(settings, httpx.MockTransport(respond))
        service = CatalogService(client, None)
        actor = Actor('u1', 'p1', 't1', True, False)
        creds = Credentials('cookie', 'csrf')
        job = Job(key='j1', version_id='v1', revision=999, run_id='run1')

        async def collect(kind):
            """复用同一份运行身份，忽略客户端传入的伪修订。"""
            return await service.collect(actor, creds, {'job': job.model_dump(), 'kind': kind, 'sources': []}, None)

        for kind in ('parameters', 'workflow-canvas'):
            data, provenance = await collect(kind)
            assert data['compilation']['document'] == revision['document']
            assert provenance['document_source'] == 'revision' and provenance['revision'] == 3
        calls.clear()
        data, provenance = await collect('yaml')
        assert not any('/revisions/' in path for path in calls)
        assert data['compilation']['awf_yaml'] == '' and provenance['missing_input'] == 'yaml'
        data, _ = await collect('steps')
        assert data['run']['steps'] == [] and data['tracking_runs'][0]['name'] == '工况一'
        assert 'tags' not in data['tracking_runs'][0]
        env, _ = await collect('environment')
        assert env['environment']['source_states']['details']['reason_code'] == 'foundry_compute_target_mismatch'
        revision['revision'] = 4
        with pytest.raises(ReportError, match='control_scope_mismatch'):
            await collect('parameters')
        await client.close()

    asyncio.run(scenario())


def test_environment_paging_and_saved_read(settings):
    """执行索引固定在 12，工作流修订 3 不参与查询，两条实测记录分别保留。"""
    async def scenario():
        run = dict(id='run1', project_id='p1', task_id='t1', version_id='v1', revision=3, compute_access='active')
        calls = []

        def respond(request):
            """模拟同一步骤两次执行的列表和按需版本查询。"""
            if request.url.path.endswith('/runs/run1'):
                return httpx.Response(200, json=run)
            q = request.url.params
            calls.append(dict(q))
            assert q['section'] == 'environment'
            if len(calls)>1:
                assert q['at_revision'] == '12'
            if q['view'] == 'list':
                if not q.get('cursor'):
                    payload = {'items':[{'step_id':'solve','attempt_id':'cpu-1','python_version':'3.12.1','device':'cpu','packages':{'numpy':'2.0.0'}}], 'has_more':True,'next_cursor':'page2'}
                else:
                    assert q['cursor'] == 'page2'
                    payload = {'items':[{'step_id':'solve','attempt_id':'gpu-2'}], 'has_more':False}
            else:
                assert q['attempt_id']=='gpu-2'
                if q['view']=='summary':
                    payload={'python_version':'3.12.2'}
                elif q['view']=='device':
                    payload={'device':'cuda:0','cuda':'12.4'}
                else:
                    assert q['q']=='torch'
                    payload={'items':[{'name':'torch','version':'2.4.0'},{'name':'torchvision','version':'0.19'}],'has_more':False}
            return httpx.Response(200,json={'section':'environment','view':q['view'],'meta':{'revision':12,'read_state':'ready'},'payload':payload})

        client = ControlClient(settings, httpx.MockTransport(respond))
        resources=ControlResources(client)
        args=Actor('u1','p1','t1',True,False), Job(key='j',version_id='v1',revision=3,run_id='run1'), Credentials('','')
        data=await resources.environment(*args)
        rows=data['details']['attempts']
        assert [r['device'] for r in rows]==['cpu','cuda:0']
        assert rows[1]['torch']=='2.4.0' and 'torch' not in rows[0] and 'torchvision' not in rows[1]
        run.update(compute_access='different_environment',environment_snapshot={'schema':1,'source':'compute','state':'complete','attempts':rows,'query_revision':12})
        saved=await resources.environment(*args)
        assert saved['source_states']['details']['source']=='snapshot'
        assert saved['details']==data['details'] and len(calls)==5
        await client.close()
    asyncio.run(scenario())


def test_environment_refuses_mixed_and_forbidden(settings):
    """修订冲突和循环游标保留旧值，权限拒绝立即停止。"""
    import pytest
    from ai4e_report.infrastructure.errors import ReportError

    async def scenario():
        saved = {'schema':1,'source':'compute','state':'partial','query_revision':12,'attempts':[{'step_id':'solve','attempt_id':'a','device':'cpu','variables':{'key':'private'}}]}
        run = dict(id='run1',project_id='p1',task_id='t1',version_id='v1',revision=3,compute_access='active',environment_snapshot=saved)
        mode='mixed'
        def respond(request):
            if request.url.path.endswith('/run1'):
                return httpx.Response(200,json=run)
            assert request.url.params['at_revision']=='12'
            if mode=='forbidden':
                return httpx.Response(403)
            return httpx.Response(200,json={'meta':{'revision':13 if mode=='mixed' else 12},'payload':{'items':[],'has_more':True,'next_cursor':'repeated'}})
        client=ControlClient(settings,httpx.MockTransport(respond))
        resources=ControlResources(client)
        args=Actor('u1','p1','t1',True,False),Job(key='j',version_id='v1',revision=3,run_id='run1'),Credentials('','')
        for mode in ['mixed','cycle']:
            result=await resources.environment(*args)
            assert result['source_states']['details']['state']=='partial'
            assert result['details']=={'attempts':[{'step_id':'solve','attempt_id':'a','device':'cpu'}]}
        mode='forbidden'
        with pytest.raises(ReportError) as exc:
            await resources.environment(*args)
        assert exc.value.status==403
        await client.close()
    asyncio.run(scenario())


def test_compiled_yaml_evidence_and_retry_names(settings):
    """摘要按原字节核验，步骤重试按尝试分离，固定参数保留零值和空值。"""
    import hashlib
    from ai4e_report.modules.catalog.application import CatalogService

    async def scenario():
        scope=dict(project_id='p1',task_id='t1',version_id='v1',revision=3)
        node={'id':'n','name':'求解','parameters':{'a':0,'b':False,'c':None,'unit':'Pa'}}
        compilation=dict(**scope,id='cmp',steps=[{'step_id':'solve','node_id':'n'}],document={'nodes':[node],'edges':[]})
        def respond(request):
            if '/compilations/' in request.url.path:
                return httpx.Response(200,json=compilation)
            if request.url.path.endswith('/details'):
                items=[{'id':'a2','step_id':'solve','scheduler_try_number':2},{'id':'a1','step_id':'solve','scheduler_try_number':1}]
                return httpx.Response(200,json={'meta':{'revision':9},'payload':{'items':items+items,'has_more':False}})
            return httpx.Response(200,json=dict(**scope,id='run1',compilation_id='cmp',compute_access='active',steps=[{'step_id':'solve','started_at':'2026-01-01T00:00:00Z','finished_at':'2026-01-01T00:00:10Z'}]))
        client=ControlClient(settings,httpx.MockTransport(respond))
        service=CatalogService(client,None)
        async def collect(kind):
            return await service.collect(Actor('u1','p1','t1',True,False), Credentials('',''),dict(kind=kind,sources=[],job=dict(key='j',version_id='v1',run_id='run1',revision=3)),None)
        for text,state in [('token: private-value\r\n','verified'),('bad: [','invalid'),('a: 0','mismatch')]:
            compilation.update(awf_yaml=text,yaml_sha256=hashlib.sha256(text.encode()).hexdigest() if state!='mismatch' else '0'*64)
            for kind in ('yaml', 'workflow-canvas'):
                data,info=await collect(kind)
                assert info['yaml_state']==state and 'private-value' not in str(data)
                assert bool(data['compilation']['awf_yaml'])==(state=='verified')
                assert ('document' in data['compilation']) == (kind == 'workflow-canvas')
                assert not info.get('missing_input') or kind == 'yaml'
            assert 'awf_yaml' not in (await collect('parameters'))[0]['compilation']
        assert (await collect('parameters'))[0]['compilation']['document']['nodes']==[node]
        steps=(await collect('steps'))[0]['run']['steps']
        assert [(s['attempt_number'],s['name']) for s in steps]==[(1,'求解'),(2,'求解')]
        assert all('started_at' not in step for step in steps)
        await client.close()
    asyncio.run(scenario())
