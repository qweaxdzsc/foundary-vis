"""旧工作台退役后保留原glyph实际方向、长度和零向量断言。"""

import pytest
import vtk
from ai4e_viz.modules.visEngine import apply_filter


@pytest.mark.parametrize("mode,expected", [("constant", 0.5), ("vector", 1.0), ("scalar", 1.5)])
def test_glyph_length_and_direction(mode, expected):
    mesh = vtk.vtkPolyData()
    points = vtk.vtkPoints()
    points.InsertNextPoint(0, 0, 0)
    mesh.SetPoints(points)
    vector = vtk.vtkDoubleArray()
    vector.SetName("v")
    vector.SetNumberOfComponents(3)
    vector.InsertNextTuple3(0, 2, 0)
    scalar = vtk.vtkDoubleArray()
    scalar.SetName("s")
    scalar.InsertNextValue(-3)
    mesh.GetPointData().AddArray(vector)
    mesh.GetPointData().AddArray(scalar)
    result = apply_filter(
        mesh,
        {
            "type": "glyph",
            "parameters": {
                "field": {"name": "v"},
                "shape": {"type": "line"},
                "scale_mode": mode,
                "scale": 0.5,
                "scale_field": {"name": "s"},
            },
        },
    )
    assert result.GetBounds() == pytest.approx((0, 0, 0, expected, 0, 0), abs=1e-7)
    vector.SetTuple3(0, 0, 0, 0)
    zero = apply_filter(
        mesh,
        {
            "type": "glyph",
            "parameters": {"field": {"name": "v"}, "shape": {"type": "line"}, "scale": 0.5},
        },
    )
    assert max(abs(v) for v in zero.GetBounds()) < 1e-8

