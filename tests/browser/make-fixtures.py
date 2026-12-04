"""生成可解析参考值的真实VTK样本，只写调用方明确指定的隔离目录。"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import vtk


def grid(time: float = 0.0) -> vtk.vtkImageData:
    """生成线性温度、旋转速度和单元压力，支持精确采样及非空流线。"""
    data = vtk.vtkImageData()
    data.SetDimensions(13, 13, 13)
    data.SetOrigin(-1.5, -1.5, -1.5)
    data.SetSpacing(0.25, 0.25, 0.25)
    temperature = vtk.vtkDoubleArray()
    temperature.SetName('Temperature')
    velocity = vtk.vtkDoubleArray()
    velocity.SetName('Velocity')
    velocity.SetNumberOfComponents(3)
    for index in range(data.GetNumberOfPoints()):
        x, y, z = data.GetPoint(index)
        temperature.InsertNextValue(x + 2 * y + 3 * z + time)
        velocity.InsertNextTuple3(-y, x, 0.25)
    data.GetPointData().SetScalars(temperature)
    data.GetPointData().SetVectors(velocity)
    pressure = vtk.vtkDoubleArray()
    pressure.SetName('Pressure')
    for index in range(data.GetNumberOfCells()):
        bounds = data.GetCell(index).GetBounds()
        pressure.InsertNextValue(sum(bounds) / 2 + time)
    data.GetCellData().SetScalars(pressure)
    return data


def write(writer, path: Path, data) -> None:
    """写入受控VTK数据并拒绝写失败，避免空夹具伪成功。"""
    writer.SetFileName(str(path))
    writer.SetInputData(data)
    if writer.Write() != 1:
        raise RuntimeError(f'fixture_write_failed: {path.name}')


def main() -> None:
    """在显式输出根创建静态、时序、复合样本和带参考值的清单。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    root = parser.parse_args().output.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    data = grid()
    write(vtk.vtkXMLImageDataWriter(), root / '解析标量向量.vti', data)
    write(vtk.vtkDataSetWriter(), root / '解析标量向量.vtk', data)
    times = [0.0, 0.5, 1.0]
    for index, time in enumerate(times):
        write(vtk.vtkXMLImageDataWriter(), root / f'frame-{index}.vti', grid(time))
    root.joinpath('时序.pvd').write_text(
        '<?xml version="1.0"?><VTKFile type="Collection" version="0.1" byte_order="LittleEndian"><Collection>'
        + ''.join(f'<DataSet timestep="{t}" group="" part="0" file="frame-{i}.vti"/>' for i, t in enumerate(times))
        + '</Collection></VTKFile>', encoding='utf-8')
    blocks = vtk.vtkMultiBlockDataSet()
    blocks.SetNumberOfBlocks(2)
    for index, time in enumerate([0.0, 1.0]):
        blocks.SetBlock(index, grid(time))
        blocks.GetMetaData(index).Set(vtk.vtkCompositeDataSet.NAME(), f'block-{index}')
    write(vtk.vtkXMLMultiBlockDataWriter(), root / '复合块.vtm', blocks)
    # 不具备OS读取权的样本由专门权限测试临时创建，不改这些夹具的属主/权限。
    manifest = {'points': data.GetNumberOfPoints(), 'cells': data.GetNumberOfCells(),
                'temperature': 'x + 2*y + 3*z + time', 'velocity': ['-y', 'x', '0.25'],
                'probe': {'position': [0.5, 0.25, 0.0], 'temperature': 1.0},
                'line': {'point1': [-1, 0, 0], 'point2': [1, 0, 0], 'resolution': 9,
                         'temperature': [-1 + i * .25 for i in range(9)]},
                'times': times, 'source_kind': 'local_fixture_not_NAS_or_OSSFS2',
                'files': {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in root.rglob('*') if p.is_file() and p.name != 'manifest.json'}}
    root.joinpath('manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'root': str(root), 'points': manifest['points'], 'cells': manifest['cells']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
