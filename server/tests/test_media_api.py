"""图片与视频受控媒体接口测试：元信息、TIFF 多页转码、传统视频转码缓存、HTTP 206 Range、上传与鉴权。"""

from __future__ import annotations

import io
import json
from pathlib import Path

from PIL import Image
import pytest
from fastapi.testclient import TestClient

from ai4e_viz.modules.dataAssets.serverFiles import CASE_DIR, EXAMPLE_ROOT_ID
from ai4e_viz.service.api import app
from ai4e_viz.service.runtime import Runtime


@pytest.fixture()
def media_client(tmp_path, monkeypatch):
    """隔离运行根与转码缓存目录的媒体测试客户端。"""
    monkeypatch.setenv("AI4E_VIS_MEDIA_CACHE_DIR", str(tmp_path / "media_cache"))
    monkeypatch.setenv("AI4E_VIS_UPLOAD_ROOT", str(tmp_path / "uploads"))
    monkeypatch.setenv("DOJO_VIS_DATA", str(tmp_path / "runtime"))
    app.state.runtime = Runtime()
    cid = app.state.runtime.register(
        {
            "username": "media-tester",
            "scope": {
                "scope_id": "p:media",
                "project_id": "p",
                "task_id": "media",
                "root": str(tmp_path / "saved"),
                "writable": True,
            },
            "sources": [],
            "bindings": [],
            "file_roots": {"work": {"name": "工作目录", "path": str(tmp_path)}},
        }
    )["context_id"]
    with TestClient(app) as client:
        yield client, cid, tmp_path


def test_tiff_multipage_transcode_and_original_download(media_client):
    """2 页 16-bit 科研 TIFF 可按页转 8-bit PNG 预览，越界页报错，download=true 返回原始 TIFF。"""
    client, cid, _ = media_client
    params = {"context_id": cid, "root_id": EXAMPLE_ROOT_ID, "path": "image/microscopy_slices.tif"}

    meta = client.get("/api/server-files/media-meta", params=params)
    assert meta.status_code == 200, meta.text
    info = meta.json()
    assert info["kind"] == "image" and info["frames"] == 2 and info["needs_transcode"] is True

    p0 = client.get("/api/server-files/media", params={**params, "page": 0})
    p1 = client.get("/api/server-files/media", params={**params, "page": 1})
    assert p0.status_code == 200 and p1.status_code == 200
    assert p0.headers["content-type"].startswith("image/png")
    assert p0.headers.get("x-content-type-options") == "nosniff"
    assert p0.content != p1.content
    with Image.open(io.BytesIO(p0.content)) as im:
        assert im.size == (48, 48) and im.mode == "L"

    oob = client.get("/api/server-files/media", params={**params, "page": 9})
    assert oob.status_code == 422

    raw = client.get("/api/server-files/media", params={**params, "download": "true"})
    assert raw.status_code == 200
    assert raw.headers["content-type"].startswith("image/tiff")
    assert "attachment" in raw.headers.get("content-disposition", "")
    assert raw.content == (CASE_DIR / "image/microscopy_slices.tif").read_bytes()


@pytest.mark.parametrize(
    "rel_path,expect_transcode",
    [
        ("video/wave_field.mp4", False),
        ("video/vortex_shedding.webm", False),
        ("video/particle_orbit.mov", True),
        ("video/heat_diffusion.avi", True),
        ("video/channel_flow.mkv", True),
        ("video/thermal_pulse.wmv", True),
    ],
)
def test_all_six_videos_meta_transcode_and_range(media_client, rel_path, expect_transcode):
    """6 种视频均返回有效元信息，传统封装按需转 H.264 MP4 并支持 HTTP 206 Range 与原文件下载。"""
    client, cid, tmp_path = media_client
    params = {"context_id": cid, "root_id": EXAMPLE_ROOT_ID, "path": rel_path}

    meta = client.get("/api/server-files/media-meta", params=params)
    assert meta.status_code == 200, meta.text
    info = meta.json()
    assert info["kind"] == "video"
    assert info["width"] == 128 and info["height"] == 96
    assert info["duration"] is not None and info["duration"] > 0
    assert info["needs_transcode"] is expect_transcode

    # 首次拉取字节片段 0-255
    r1 = client.get("/api/server-files/media", params=params, headers={"Range": "bytes=0-255"})
    assert r1.status_code == 206, r1.text
    assert r1.headers.get("accept-ranges") == "bytes"
    assert r1.headers.get("content-range", "").startswith("bytes 0-255/")
    assert len(r1.content) == 256
    if expect_transcode:
        assert r1.headers["content-type"].startswith("video/mp4")
        assert r1.headers.get("x-vis-transcoded") == "1"
        assert b"ftyp" in r1.content[:32]
        cached_files = list((tmp_path / "media_cache").glob("*.mp4"))
        assert len(cached_files) >= 1

    # 尾部 Range 与非法 Range 416
    r_tail = client.get("/api/server-files/media", params=params, headers={"Range": "bytes=-128"})
    assert r_tail.status_code == 206 and len(r_tail.content) == 128
    r_bad = client.get("/api/server-files/media", params=params, headers={"Range": "bytes=99999999-999999999"})
    assert r_bad.status_code == 416

    # 原文件下载保持未转码原字节
    dl = client.get("/api/server-files/media", params={**params, "download": "true"})
    assert dl.status_code == 200
    assert dl.content == (CASE_DIR / rel_path).read_bytes()


def test_upload_media_and_gltf_external_dependency_and_security(media_client):
    """验证图片/视频上传校验、伪造文件拒绝、glTF 缺外部 .bin 提示与越权路径拦截。"""
    client, cid, _ = media_client
    headers = {"X-VIS-Context": cid}

    # 1. 合法 PNG 与 AVI 上传登记为 _uploads 资产并可经媒体接口读取
    png_bytes = (CASE_DIR / "image/thermal_contour.png").read_bytes()
    up_png = client.post("/api/artifacts", headers=headers, files=[("files", ("shot.png", png_bytes, "image/png"))])
    assert up_png.status_code == 201, up_png.text
    item_png = up_png.json()["items"][0]
    assert item_png["view"] == "image" and item_png["root_id"] == "_uploads"
    meta = client.get("/api/server-files/media-meta", params={"context_id": cid, "root_id": "_uploads", "path": item_png["path"]})
    assert meta.status_code == 200 and meta.json()["width"] == 128

    avi_bytes = (CASE_DIR / "video/heat_diffusion.avi").read_bytes()
    up_avi = client.post("/api/artifacts", headers=headers, files=[("files", ("clip.avi", avi_bytes, "video/x-msvideo"))])
    assert up_avi.status_code == 201, up_avi.text
    assert up_avi.json()["items"][0]["view"] == "video"

    # 2. 伪造损坏图片与伪装 SVG 被拒绝
    bad_png = client.post("/api/artifacts", headers=headers, files=[("files", ("fake.png", b"not-a-png", "image/png"))])
    assert bad_png.status_code == 422
    bad_svg = client.post("/api/artifacts", headers=headers, files=[("files", ("fake.svg", b"<html><script>alert(1)</script></html>", "image/svg+xml"))])
    assert bad_svg.status_code == 422

    # 3. 孤立 .gltf 缺外部 .bin 时提示上传文件夹
    orphan_gltf = json.dumps({"asset": {"version": "2.0"}, "buffers": [{"uri": "model.bin", "byteLength": 12}]}).encode("utf-8")
    up_orphan = client.post("/api/artifacts", headers=headers, files=[("files", ("scene.gltf", orphan_gltf, "model/gltf+json"))])
    assert up_orphan.status_code == 422 and "model.bin" in up_orphan.text

    # 4. 越权路径穿越被拒绝
    bad_path = client.get("/api/server-files/media", params={"context_id": cid, "root_id": EXAMPLE_ROOT_ID, "path": "../turbine_blade_mesh.vtu"})
    assert bad_path.status_code in (404, 422)
    # 图片文件走文本 preview 拒绝（避免二进制乱码）
    wrong_ep = client.get("/api/server-files/preview", params={"context_id": cid, "root_id": EXAMPLE_ROOT_ID, "path": "image/thermal_contour.png"})
    assert wrong_ep.status_code == 422
