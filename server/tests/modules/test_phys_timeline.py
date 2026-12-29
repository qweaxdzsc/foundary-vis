"""真实时间缺帧、拓扑变化和时序提取验收。"""

from pathlib import Path
import vtk
import pytest
from ai4e_viz.modules.dataAssets import source_fingerprint
from ai4e_viz.modules.visPhysField import default_spec
from ai4e_viz.modules.visPhysField.scene import Scene


def test_exact_time_and_changed_topology(tmp_path):
    frames = []
    for index, size in enumerate((3, 5)):
        path = tmp_path / f"{index}.vti"
        grid = vtk.vtkImageData()
        grid.SetDimensions(size, size, size)
        array = vtk.vtkDoubleArray()
        array.SetName("temperature")
        for _ in range(size**3):
            array.InsertNextValue(index + 10)
        grid.GetPointData().AddArray(array)
        writer = vtk.vtkXMLImageDataWriter()
        writer.SetInputData(grid)
        writer.SetFileName(str(path))
        writer.Write()
        frames.append(
            {"time": float(index), "path": str(path), "revision": source_fingerprint(path)}
        )
    ref = {"asset_id": "series", "revision": frames[0]["revision"]}
    bindings = [{"ref": ref, "path": frames[0]["path"], "frames": frames}]
    scene = Scene(bindings, default_spec([{"id": "s", "ref": ref}]))
    try:
        assert scene.datasets["s"].GetNumberOfPoints() == 27
        first = scene.datasets["s"]
        scene.command({"operation": "apply", "spec": scene.snapshot()["spec"]})
        assert scene.datasets["s"] is first
        scene.command({"operation": "time", "value": 1})
        assert scene.datasets["s"].GetNumberOfPoints() == 125
        result = scene.command(
            {"operation": "temporal", "input": "s", "positions": [[0.5, 0.5, 0.5]]}
        )
        assert [r["values"]["temperature"][0] for r in result["rows"]] == [10.0, 11.0]
        derived = scene.command(
            {"operation": "temporal", "input": "base-s", "positions": [[0.5, 0.5, 0.5]]}
        )
        assert [r["values"]["temperature"][0] for r in derived["rows"]] == [10.0, 11.0]
        assert scene.snapshot()["extraction"]["operation"] == "temporal"
        assert scene.snapshot()["spec"]["time"]["value"] == 1
        missing = scene.command({"operation": "time", "value": 0.5})
        assert missing["missing"] == ["s", "base-s"]
        assert missing["times"] == [0.0, 1.0]
    finally:
        scene.close()


@pytest.mark.parametrize('consumer',['display','isosurface'])
def test_cross_frame_missing_active_field_is_atomic(tmp_path,consumer):
    """新帧缺活动着色或过滤字段时明确失败，保留原时间、真实网格、相机及可见显示。"""
    from ai4e_viz.modules.visPhysField.workbench import WorkbenchSession
    frames = []
    for index in range(2):
        grid = vtk.vtkImageData(); grid.SetDimensions(3,3,3)
        field = vtk.vtkDoubleArray(); field.SetName('temperature' if index == 0 else 'other')
        for point in range(grid.GetNumberOfPoints()):
            field.InsertNextValue(sum(grid.GetPoint(point)))
        grid.GetPointData().AddArray(field)
        path = tmp_path/f'field-{index}.vti'
        writer = vtk.vtkXMLImageDataWriter(); writer.SetInputData(grid); writer.SetFileName(str(path)); writer.Write()
        frames.append({'time':index,'path':str(path),'revision':source_fingerprint(path)})
    ref = {'asset_id':'changing-field','revision':frames[0]['revision']}
    scene = Scene([{'ref':ref,'path':frames[0]['path'],'frames':frames}],default_spec([{'id':'s','ref':ref}]))
    session = WorkbenchSession(scene)
    try:
        if consumer == 'display':
            session.execute({'operation':'display','id':'base-s','view':0,'field':{'name':'temperature'}})
        else:
            session.execute({'operation':'object_create','id':'iso','input':'base-s','type':'isosurface',
                             'parameters':{'field':{'name':'temperature'},'values':[3]}})
        before = session.state(); meshes = dict(scene.datasets); actors = dict(scene.actors)
        renderers = list(scene.renderers); camera = scene.renderers[0].GetActiveCamera()
        with pytest.raises(ValueError,match='field|array'):
            session.execute({'operation':'time','value':1})
        assert session.state() == before
        assert scene.spec['time']['value'] == 0
        assert scene.datasets == meshes and scene.actors == actors and scene.renderers == renderers
        assert scene.renderers[0].GetActiveCamera() is camera
        assert scene.datasets['s'].GetPointData().GetArray('temperature') is not None
        assert scene.datasets['s'].GetPointData().GetArray('other') is None
    finally:
        scene.close()
