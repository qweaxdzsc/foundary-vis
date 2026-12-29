"""现有artifacts响应生成类型；不改存储、权限或上传结果结构。"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai4e_viz.modules.dataAssets import api


def test_artifact_response_models_preserve_nulls_extensions_and_upload_wrapper(monkeypatch):
    """GET资产与POST wrapper明确区分，历史null/extra字段原样读回。"""
    asset = {'artifact_id': 'mesh-one', 'id': 'mesh-one', 'name': None, 'format': None,
             'size_bytes': None, 'updated_at': None, 'leaf': True, 'legacy_note': '保留'}
    uploaded = {'artifact': asset, 'artifact_id': 'mesh-one', 'legacy_upload_note': '保留'}
    monkeypatch.setattr(api, 'list_data_assets', lambda: [asset])
    sent = []

    def register(filename, content):
        sent.append((filename, content))
        return uploaded

    monkeypatch.setattr(api, 'register_uploaded_asset', register)
    app = FastAPI(); app.include_router(api.router)
    with TestClient(app) as client:
        assert client.get('/api/artifacts').json() == {'items': [asset]}
        response = client.post('/api/artifacts', files=[('files', ('shape.vti', b'fixture'))])
        assert response.status_code == 201 and response.json() == {'items': [uploaded]}
    assert sent == [('shape.vti', b'fixture')]
    schema = app.openapi(); components = schema['components']['schemas']
    get_response = schema['paths']['/api/artifacts']['get']['responses']['200']['content']['application/json']['schema']
    post_response = schema['paths']['/api/artifacts']['post']['responses']['201']['content']['application/json']['schema']
    assert get_response['$ref'].endswith('/PublicAssetList')
    assert post_response['$ref'].endswith('/UploadedAssetList')
    assert components['PublicAssetList']['properties']['items']['items']['$ref'].endswith('/PublicAsset')
    assert components['UploadedAssetList']['properties']['items']['items']['$ref'].endswith('/UploadedAsset')
    assert components['UploadedAsset']['properties']['artifact']['$ref'].endswith('/PublicAsset')
