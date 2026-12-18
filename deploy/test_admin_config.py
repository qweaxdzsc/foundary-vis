from pathlib import Path
import sys
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))
from admin_config import Configuration, management


def settings(root, source="managed"):
    return Configuration(root, {"VIS_CONFIG_SOURCE":source, "AI4E_VIS_RUNS_ROOT":str(root),
                                "AI4E_VIS_LOCK_TTL_SECONDS":"30", "AI4E_VIS_AUTH_CACHE_SECONDS":"0"})


def test_authorized_changes_and_reset(tmp_path):
    config = settings(tmp_path)
    token = "T" * 40
    client = TestClient(management(config, token))
    path = "/api/admin/config"
    assert client.get(path).status_code == 401
    client.headers["Authorization"] = "Bearer " + token
    root = tmp_path / "runs"
    root.mkdir()
    change = {"AI4E_VIS_LOCK_TTL_SECONDS":"50","AI4E_VIS_RUNS_ROOT":str(root)}
    result = client.post(path + "/modify",json={"changes":change,"revision":0}).json()
    assert result["restart_required"] == ["AI4E_VIS_RUNS_ROOT"]
    assert config.env["AI4E_VIS_LOCK_TTL_SECONDS"] == "50"
    assert client.post(path + "/modify",json={"changes":change,"revision":0}).status_code == 409
    assert settings(tmp_path).active["AI4E_VIS_RUNS_ROOT"] == str(root)
    assert settings(tmp_path,"env").active["AI4E_VIS_LOCK_TTL_SECONDS"] == "30"
    (tmp_path/"settings.json").write_text('{"AI4E_VIS_LOCK_TTL_SECONDS":"71"}')
    assert settings(tmp_path,"file").active["AI4E_VIS_LOCK_TTL_SECONDS"] == "71"
    assert client.post(path + "/reset",json={"revision":1}).json()["revision"] == 2
    assert settings(tmp_path).active["AI4E_VIS_LOCK_TTL_SECONDS"] == "30"
    assert token not in (tmp_path/"managed.json").read_text()


@pytest.mark.parametrize("changes", [{"PATH":"x"}, {"AI4E_VIS_RUNS_ROOT":"/"},
    {"AI4E_VIS_CONTROL_URL":"http://example.invalid"}, {"AI4E_VIS_LOCK_TTL_SECONDS":"1"},
    {"AI4E_VIS_LOCK_TTL_SECONDS":"31","AI4E_VIS_AUTH_CACHE_SECONDS":"-1"}])
def test_invalid_changes_are_atomic(tmp_path, changes):
    config = settings(tmp_path)
    before = config.present()
    with pytest.raises(ValueError):
        config.modify(changes)
    assert config.present() == before
    assert not (tmp_path / "managed.json").exists()
