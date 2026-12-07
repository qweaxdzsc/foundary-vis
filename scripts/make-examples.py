"""生成「选择案例导入」里的内置小案例：六大类（含三维瞬态）、覆盖每种支持的后缀，每个案例（含附属文件）不超过 10KB。

输出到 server/src/ai4e_viz/resources/examples/cases/<类别>/，并写 cases/index.json 作为案例清单。
    uv run --no-project --with vtk==9.7.0 --with h5py --with torch --with numpy python scripts/make-examples.py
（vtk 写网格，h5py 写 VTKHDF，torch 写真实的 PT/PTH；服务端运行时不需要 h5py 和 torch。）
固定随机种子；除 ZIP 内时间戳外，重复生成内容一致。
"""
import json
import math
import zipfile
from collections import OrderedDict
from pathlib import Path

import numpy as np

CASES = Path(__file__).resolve().parents[1] / 'server/src/ai4e_viz/resources/examples/cases'
LIMIT = 10 * 1024
rng = np.random.default_rng(20261205)

# 案例清单：(标识, 名称, 类别, 打开方式, 主文件相对路径, 附属文件或目录[, 额外字段])
# 多块 VTM 必须逐块导入（读取器不默认合并不同物理域），blocks 列出要导入的块。
INDEX = [
    ('mesh-vtk-beam', '悬臂梁位移与应力（VTK 旧格式 · 六面体）', 'mesh', 'mesh', 'mesh/cantilever_beam.vtk', []),
    ('mesh-vtu-block', '侧边受热方块四面体网格（VTU）', 'mesh', 'mesh', 'mesh/heated_block_tets.vtu', []),
    ('mesh-vtp-sphere', '圆球表面压力系数（VTP）', 'mesh', 'mesh', 'mesh/sphere_pressure.vtp', []),
    ('mesh-vti-plume', '三维热羽流体数据（VTI）', 'mesh', 'mesh', 'mesh/thermal_plume.vti', []),
    ('mesh-vts-annulus', '环形通道曲线网格速度场（VTS）', 'mesh', 'mesh', 'mesh/annulus_channel.vts', []),
    ('mesh-vtr-boundary', '边界层加密直线网格温度（VTR）', 'mesh', 'mesh', 'mesh/boundary_layer.vtr', []),
    ('mesh-vtkhdf-plate', '带孔平板应力（VTKHDF）', 'mesh', 'mesh', 'mesh/plate_with_hole.vtkhdf', []),
    ('mesh-vtkh5-fin', '翅片表面换热系数（VTKH5）', 'mesh', 'mesh', 'mesh/cooling_fin.vtkh5', []),
    ('mesh-vtm-assembly', '多块装配：外壳与内芯（VTM）', 'mesh', 'mesh', 'mesh/assembly.vtm', ['mesh/assembly'],
     {'blocks': [{'block': 0, 'name': '外壳'}, {'block': 1, 'name': '内芯'}]}),
    ('mesh-pvd-wave', '平板表面波高 5 个时间步（PVD）', 'mesh', 'mesh', 'mesh/surface_wave.pvd', ['mesh/surface_wave'], {'time_steps': 5}),
    ('transient-pvd-wake', '圆柱绕流卡门涡街 · 8 帧（PVD + VTI）', 'transient', 'mesh', 'transient/cylinder_wake.pvd', ['transient/cylinder_wake'], {'time_steps': 8}),
    ('transient-pvd-heat', '三维热传导瞬态扩散 · 6 帧（PVD + VTU）', 'transient', 'mesh', 'transient/thermal_diffusion.pvd', ['transient/thermal_diffusion'], {'time_steps': 6}),
    ('transient-pvd-vtm', '多块流固耦合瞬态 · 5 帧（PVD + 多块 VTM）', 'transient', 'mesh', 'transient/coupled_blocks.pvd', ['transient/coupled_blocks'], {'time_steps': 5}),
    ('transient-vtkhdf-wave', '单文件瞬态行波场 · 8 帧（VTKHDF）', 'transient', 'mesh', 'transient/traveling_wave.vtkhdf', [], {'time_steps': 8}),
    ('transient-vtkh5-pulse', '单文件三维脉动温度 · 6 帧（VTKH5）', 'transient', 'mesh', 'transient/thermal_pulse.vtkh5', [], {'time_steps': 6}),
    ('tensor-npy-temperature', '板面温度场 [36,64]（NPY · 2 维）', 'tensor', 'tensor', 'tensor/plate_temperature_2d.npy', []),
    ('tensor-npy-wake', '圆柱绕流 [时间,通道,Y,X] 含缺测（NPY · 4 维）', 'tensor', 'tensor', 'tensor/cylinder_wake_4d.npy', []),
    ('tensor-npy-ensemble', '集合预报 [成员,时间,层,Y,X]（NPY · 5 维）', 'tensor', 'tensor', 'tensor/ensemble_forecast_5d.npy', []),
    ('tensor-npz-flow', '流场多成员 u/v/p/坐标/残差（NPZ）', 'tensor', 'tensor', 'tensor/flow_fields.npz', []),
    ('tensor-pt-features', '卷积特征图 [4,16,24]（PT · 单张量）', 'tensor', 'tensor', 'tensor/feature_maps.pt', []),
    ('tensor-pth-weights', '模型权重字典 7 个张量（PTH）', 'tensor', 'tensor', 'tensor/model_state_dict.pth', []),
    ('table-csv-cases', '翼型工况与气动系数（CSV）', 'table', 'table', 'table/airfoil_cases.csv', []),
    ('table-tsv-materials', '材料属性表（TSV）', 'table', 'table', 'table/materials.tsv', []),
    ('table-txt-mesh', '网格无关性验证（TXT · 数字列）', 'table', 'table', 'table/mesh_independence.txt', []),
    ('table-dat-probes', '测点坐标与时均值（DAT）', 'table', 'table', 'table/probe_points.dat', []),
    ('chart-csv-training', '训练日志：损失与学习率（CSV）', 'chart', 'chart', 'chart/training_log.csv', []),
    ('chart-tsv-lift', '升力系数随攻角变化（TSV）', 'chart', 'chart', 'chart/lift_polar.tsv', []),
    ('chart-txt-probe', '测点压力时间历程（TXT）', 'chart', 'chart', 'chart/probe_pressure.txt', []),
    ('chart-dat-residual', '求解器残差收敛（DAT）', 'chart', 'chart', 'chart/residual_history.dat', []),
    ('text-txt-log', '求解器运行日志（TXT）', 'text', 'text', 'text/solver_run.log.txt', []),
    ('text-json-config', '作业配置（JSON）', 'text', 'text', 'text/job_config.json', []),
]


def grid(ny, nx):
    """[-1,1] 区间的网格坐标。"""
    return np.meshgrid(np.linspace(-1, 1, nx), np.linspace(-1, 1, ny))


def out(relative):
    """案例输出路径，自动建目录。"""
    path = CASES / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


# ---------- 三维网格 ----------

def _array(name, values, components=1):
    """numpy 数组转 VTK 数组。"""
    from vtk.util.numpy_support import numpy_to_vtk

    array = numpy_to_vtk(np.ascontiguousarray(values), deep=True)
    array.SetName(name)
    array.SetNumberOfComponents(components)
    return array


def _xml(writer, data, path):
    """XML 写出：二进制追加、zlib 压缩、32 位头和编号，尽量小。"""
    writer.SetFileName(str(path))
    writer.SetInputData(data)
    writer.SetDataModeToAppended()
    writer.EncodeAppendedDataOff()
    writer.SetCompressorTypeToZLib()
    writer.SetHeaderTypeToUInt32()
    if hasattr(writer, 'SetIdTypeToInt32'):
        writer.SetIdTypeToInt32()
    writer.Write()


def _bare(data):
    """去掉几何源自带的法向和纹理坐标，只保留案例要展示的物理量。"""
    for name in ('Normals', 'TextureCoordinates', 'TCoords'):
        data.GetPointData().RemoveArray(name)
    return data


def _hex_beam():
    """悬臂梁 10×2×2 个六面体，末端受载的位移与 von Mises 应力。"""
    import vtk

    image = vtk.vtkImageData()
    image.SetDimensions(11, 3, 3)
    image.SetSpacing(.6, .45, .45)
    grid_ = vtk.vtkAppendFilter()
    grid_.AddInputData(image)
    grid_.Update()
    ugrid = grid_.GetOutput()
    points = np.array([ugrid.GetPoint(i) for i in range(ugrid.GetNumberOfPoints())])
    x, z = points[:, 0] / 6, points[:, 2] - .45
    disp = np.zeros_like(points)
    disp[:, 2] = -.3 * x ** 2 * (3 - x)
    disp[:, 0] = .3 * z * x * (2 - x)
    ugrid.GetPointData().AddArray(_array('displacement', disp.astype('float32'), 3))
    ugrid.GetPointData().AddArray(_array('von_mises', (abs(z) * (1 - x) * 220 + 5).astype('float32')))
    return ugrid


def mesh_cases():
    """十种网格后缀各一个案例。"""
    import vtk

    beam = _hex_beam()
    legacy = vtk.vtkUnstructuredGridWriter()
    legacy.SetFileName(str(out('mesh/cantilever_beam.vtk')))
    legacy.SetInputData(beam)
    legacy.SetFileTypeToBinary()
    legacy.Write()

    # VTU：5×5×5 体素切成四面体，中心受热的温度场。
    image = vtk.vtkImageData()
    image.SetDimensions(5, 5, 5)
    image.SetSpacing(.25, .25, .25)
    tets = vtk.vtkDataSetTriangleFilter()
    tets.SetInputData(image)
    tets.Update()
    block = tets.GetOutput()
    pts = np.array([block.GetPoint(i) for i in range(block.GetNumberOfPoints())])
    block.GetPointData().AddArray(_array('temperature', (300 + 80 * np.exp(-((pts - np.array([1, 1, .5])) ** 2).sum(1) / .25)).astype('float32')))
    _xml(vtk.vtkXMLUnstructuredGridWriter(), block, out('mesh/heated_block_tets.vtu'))

    # VTP：圆球表面势流压力系数 Cp = 1 - 9/4 sin²θ。
    sphere = vtk.vtkSphereSource()
    sphere.SetThetaResolution(20)
    sphere.SetPhiResolution(14)
    sphere.Update()
    surface = _bare(sphere.GetOutput())
    pts = np.array([surface.GetPoint(i) for i in range(surface.GetNumberOfPoints())]) * 2
    surface.GetPointData().AddArray(_array('Cp', (1 - 2.25 * (1 - pts[:, 0] ** 2)).astype('float32')))
    _xml(vtk.vtkXMLPolyDataWriter(), surface, out('mesh/sphere_pressure.vtp'))

    # VTI：12³ 热羽流温度。
    plume = vtk.vtkImageData()
    plume.SetDimensions(12, 12, 12)
    plume.SetSpacing(.1, .1, .1)
    k, j, i = np.meshgrid(*(np.linspace(0, 1, 12),) * 3, indexing='ij')
    temp = 290 + 60 * np.exp(-((i - .5) ** 2 + (j - .5) ** 2) / (.02 + .06 * k)) * (1 - .4 * k)
    plume.GetPointData().AddArray(_array('temperature', temp.astype('float32').ravel()))
    _xml(vtk.vtkXMLImageDataWriter(), plume, out('mesh/thermal_plume.vti'))

    # VTS：90° 环形通道曲线网格，切向速度。
    sgrid = vtk.vtkStructuredGrid()
    nr, nt, nz = 6, 16, 3
    sgrid.SetDimensions(nr, nt, nz)
    r, t, z = np.meshgrid(np.linspace(1, 1.6, nr), np.linspace(0, math.pi / 2, nt), np.linspace(0, .4, nz), indexing='ij')
    coords = np.stack([r * np.cos(t), r * np.sin(t), z], -1).transpose(2, 1, 0, 3).reshape(-1, 3)
    points = vtk.vtkPoints()
    points.SetData(_array('p', coords.astype('float32'), 3))
    sgrid.SetPoints(points)
    speed = (1.6 - r) * (r - 1) * 10
    vel = np.stack([-speed * np.sin(t), speed * np.cos(t), 0 * z], -1).transpose(2, 1, 0, 3).reshape(-1, 3)
    sgrid.GetPointData().AddArray(_array('velocity', vel.astype('float32'), 3))
    _xml(vtk.vtkXMLStructuredGridWriter(), sgrid, out('mesh/annulus_channel.vts'))

    # VTR：壁面法向加密的直线网格，边界层温度。
    rgrid = vtk.vtkRectilinearGrid()
    xs, ys, zs = np.linspace(0, 2, 16), (np.linspace(0, 1, 12) ** 2) * .5, np.linspace(0, .6, 5)
    rgrid.SetDimensions(len(xs), len(ys), len(zs))
    rgrid.SetXCoordinates(_array('x', xs.astype('float32')))
    rgrid.SetYCoordinates(_array('y', ys.astype('float32')))
    rgrid.SetZCoordinates(_array('z', zs.astype('float32')))
    Z, Y, X = np.meshgrid(zs, ys, xs, indexing='ij')
    rgrid.GetPointData().AddArray(_array('temperature', (300 + 50 * np.exp(-Y / (.05 + .1 * X))).astype('float32').ravel()))
    _xml(vtk.vtkXMLRectilinearGridWriter(), rgrid, out('mesh/boundary_layer.vtr'))

    # VTKHDF / VTKH5：同一 HDF 格式的两种后缀。
    plate = vtk.vtkPlaneSource()
    plate.SetResolution(14, 8)
    plate.SetOrigin(-1, -.6, 0)
    plate.SetPoint1(1, -.6, 0)
    plate.SetPoint2(-1, .6, 0)
    plate.Update()
    surface = _bare(plate.GetOutput())
    pts = np.array([surface.GetPoint(i) for i in range(surface.GetNumberOfPoints())])
    rr = np.maximum(np.hypot(pts[:, 0], pts[:, 1]), .25)
    surface.GetPointData().AddArray(_array('sigma_xx', (100 * (1 + .5 * (.25 / rr) ** 2 + 1.5 * (.25 / rr) ** 4 * np.cos(4 * np.arctan2(pts[:, 1], pts[:, 0])))).astype('float32')))
    _hdf(surface, out('mesh/plate_with_hole.vtkhdf'))
    fin = vtk.vtkCylinderSource()
    fin.SetResolution(18)
    fin.SetHeight(1.5)
    fin.SetRadius(.3)
    fin.Update()
    tri = vtk.vtkTriangleFilter()
    tri.SetInputData(fin.GetOutput())
    tri.Update()
    surface = _bare(tri.GetOutput())
    pts = np.array([surface.GetPoint(i) for i in range(surface.GetNumberOfPoints())])
    surface.GetPointData().AddArray(_array('h_W_m2K', (40 + 30 * (pts[:, 1] + .75) + 10 * pts[:, 0]).astype('float32')))
    _hdf(surface, out('mesh/cooling_fin.vtkh5'))

    # VTM：外壳（多边形面）+ 内芯（四面体），写出 assembly.vtm 与 assembly/ 子目录。
    shell = vtk.vtkCubeSource()
    shell.SetXLength(1.4)
    shell.SetYLength(1.4)
    shell.SetZLength(1.4)
    shell.Update()
    shell_mesh = vtk.vtkTriangleFilter()
    shell_mesh.SetInputData(shell.GetOutput())
    shell_mesh.Update()
    shell_data = _bare(shell_mesh.GetOutput())
    shell_data.GetPointData().AddArray(_array('thickness_mm', np.linspace(2, 4, shell_data.GetNumberOfPoints()).astype('float32')))
    core = vtk.vtkImageData()
    core.SetDimensions(3, 3, 3)
    core.SetOrigin(-.3, -.3, -.3)
    core.SetSpacing(.3, .3, .3)
    core_tets = vtk.vtkDataSetTriangleFilter()
    core_tets.SetInputData(core)
    core_tets.Update()
    core_data = core_tets.GetOutput()
    cp = np.array([core_data.GetPoint(i) for i in range(core_data.GetNumberOfPoints())])
    core_data.GetPointData().AddArray(_array('temperature', (350 - 40 * (cp ** 2).sum(1)).astype('float32')))
    multi = vtk.vtkMultiBlockDataSet()
    multi.SetNumberOfBlocks(2)
    multi.SetBlock(0, shell_data)
    multi.GetMetaData(0).Set(vtk.vtkCompositeDataSet.NAME(), 'shell')
    multi.SetBlock(1, core_data)
    multi.GetMetaData(1).Set(vtk.vtkCompositeDataSet.NAME(), 'core')
    _xml(vtk.vtkXMLMultiBlockDataWriter(), multi, out('mesh/assembly.vtm'))

    # PVD：5 个时间步的平板表面波高，每步一个 VTI（规则网格没有坐标数组，单步约 1KB）。
    (CASES / 'mesh/surface_wave').mkdir(parents=True, exist_ok=True)
    entries = []
    for step in range(5):
        frame = vtk.vtkImageData()
        frame.SetDimensions(17, 9, 1)
        frame.SetSpacing(.125, .125, 1)
        yy, xx = np.meshgrid(np.linspace(0, 1, 9), np.linspace(0, 2, 17), indexing='ij')
        height = .15 * np.sin(3 * xx - step * .9) * (1 - .3 * yy)
        frame.GetPointData().AddArray(_array('height', height.astype('float32').ravel()))
        name = f'surface_wave/wave_{step}.vti'
        _xml(vtk.vtkXMLImageDataWriter(), frame, CASES / 'mesh' / name)
        entries.append(f'    <DataSet timestep="{step * .1:.1f}" part="0" file="{name}"/>')
    out('mesh/surface_wave.pvd').write_text('<?xml version="1.0"?>\n<VTKFile type="Collection" version="0.1">\n  <Collection>\n' + '\n'.join(entries) + '\n  </Collection>\n</VTKFile>\n')


def _hdf(data, path):
    """按 VTKHDF 1.0 规范写非结构网格。VTK 自带写出器给小网格也预留几十 KB，这里用紧凑布局直接写 HDF5。"""
    import h5py
    import vtk
    from vtk.util.numpy_support import vtk_to_numpy

    merged = vtk.vtkAppendFilter()
    merged.AddInputData(data)
    merged.Update()
    grid_ = merged.GetOutput()

    def put(group, name, array):
        """小数组用 COMPACT 布局存进对象头，省掉独立数据块。"""
        array = np.ascontiguousarray(array)
        plist = h5py.h5p.create(h5py.h5p.DATASET_CREATE)
        plist.set_layout(h5py.h5d.COMPACT)
        h5py.h5d.create(group.id, name.encode(), h5py.h5t.py_create(array.dtype), h5py.h5s.create_simple(array.shape), dcpl=plist).write(h5py.h5s.ALL, h5py.h5s.ALL, array)

    cells = grid_.GetCells()
    points = vtk_to_numpy(grid_.GetPoints().GetData()).astype('float32')
    connectivity = vtk_to_numpy(cells.GetConnectivityArray()).astype('int32')
    offsets = vtk_to_numpy(cells.GetOffsetsArray()).astype('int32')
    with h5py.File(path, 'w', libver='latest') as handle:
        root = handle.create_group('VTKHDF')
        root.attrs['Version'] = np.array([1, 0], 'int64')
        root.attrs.create('Type', b'UnstructuredGrid', dtype=h5py.string_dtype('ascii', 16))
        for name, array in (('NumberOfPoints', [len(points)]), ('NumberOfCells', [len(offsets) - 1]), ('NumberOfConnectivityIds', [len(connectivity)])):
            put(root, name, np.array(array, 'int64'))
        put(root, 'Points', points)
        put(root, 'Connectivity', connectivity)
        put(root, 'Offsets', offsets)
        put(root, 'Types', vtk_to_numpy(grid_.GetCellTypesArray()).astype('uint8'))
        point_data = root.create_group('PointData')
        for i in range(grid_.GetPointData().GetNumberOfArrays()):
            array = grid_.GetPointData().GetArray(i)
            put(point_data, array.GetName(), vtk_to_numpy(array).astype('float32'))


def _temporal_hdf(data, times, fields_by_step, path):
    """按 VTKHDF 2.1 规范写时序非结构网格：静态几何只存一份，PointData 按时间步拼接，紧凑且兼容 VTK 9.7。"""
    import h5py
    import vtk
    from vtk.util.numpy_support import vtk_to_numpy

    merged = vtk.vtkAppendFilter()
    merged.AddInputData(data)
    merged.Update()
    grid_ = merged.GetOutput()

    def put(group, name, array):
        array = np.ascontiguousarray(array)
        plist = h5py.h5p.create(h5py.h5p.DATASET_CREATE)
        plist.set_layout(h5py.h5d.COMPACT)
        h5py.h5d.create(group.id, name.encode(), h5py.h5t.py_create(array.dtype), h5py.h5s.create_simple(array.shape), dcpl=plist).write(h5py.h5s.ALL, h5py.h5s.ALL, array)

    cells = grid_.GetCells()
    points = vtk_to_numpy(grid_.GetPoints().GetData()).astype('float32')
    connectivity = vtk_to_numpy(cells.GetConnectivityArray()).astype('int32')
    offsets = vtk_to_numpy(cells.GetOffsetsArray()).astype('int32')
    n_pts = len(points)
    n_steps = len(times)
    with h5py.File(path, 'w', libver='latest') as handle:
        root = handle.create_group('VTKHDF')
        root.attrs['Version'] = np.array([2, 1], 'int64')
        root.attrs.create('Type', b'UnstructuredGrid', dtype=h5py.string_dtype('ascii', 16))
        for name, array in (('NumberOfPoints', [n_pts]), ('NumberOfCells', [len(offsets) - 1]), ('NumberOfConnectivityIds', [len(connectivity)])):
            put(root, name, np.array(array, 'int64'))
        put(root, 'Points', points)
        put(root, 'Connectivity', connectivity)
        put(root, 'Offsets', offsets)
        put(root, 'Types', vtk_to_numpy(grid_.GetCellTypesArray()).astype('uint8'))
        point_data = root.create_group('PointData')
        steps = root.create_group('Steps')
        steps.attrs['NSteps'] = np.int64(n_steps)
        put(steps, 'Values', np.array(times, 'float64'))
        put(steps, 'NumberOfParts', np.ones(n_steps, 'int64'))
        zeros = np.zeros(n_steps, 'int64')
        for key in ('PartOffsets', 'PointOffsets', 'CellOffsets', 'ConnectivityIdOffsets'):
            put(steps, key, zeros)
        pdo = steps.create_group('PointDataOffsets')
        for field_name, series in fields_by_step.items():
            stacked = np.concatenate([np.asarray(values, 'float32') for values in series], axis=0)
            put(point_data, field_name, stacked)
            put(pdo, field_name, np.arange(n_steps, dtype='int64') * n_pts)


def transient_cases():
    """五种三维瞬态案例：PVD+VTI、PVD+VTU、PVD+多块VTM、单文件 VTKHDF、单文件 VTKH5。"""
    import vtk

    # 1. PVD + VTI：8 帧圆柱绕流卡门涡街（t = 0.0 ~ 0.7，与 traveling_wave.vtkhdf 时间网格对齐，支持双窗联动对比）。
    (CASES / 'transient/cylinder_wake').mkdir(parents=True, exist_ok=True)
    wake_times = [round(step * .1, 2) for step in range(8)]
    wake_entries = []
    yy, xx = np.meshgrid(np.linspace(-.6, .6, 5), np.linspace(0, 2.4, 11), indexing='ij')
    for step, t in enumerate(wake_times):
        frame = vtk.vtkImageData()
        frame.SetDimensions(11, 5, 1)
        frame.SetSpacing(2.4 / 10, 1.2 / 4, 1)
        frame.SetOrigin(0, -.6, 0)
        phase = 3.6 * xx - 7.0 * t
        vort = np.sin(phase) * np.exp(-yy ** 2 / .18) * np.clip((xx - .25) / .6, 0, 1)
        u_mag = 1.0 - .45 * np.exp(-((xx - .45) ** 2 + yy ** 2) / .12) + .22 * vort
        frame.GetPointData().AddArray(_array('u_mag', u_mag.astype('float32').ravel()))
        frame.GetPointData().AddArray(_array('vorticity', vort.astype('float32').ravel()))
        rel = f'cylinder_wake/step_{step:02d}.vti'
        _xml(vtk.vtkXMLImageDataWriter(), frame, CASES / 'transient' / rel)
        wake_entries.append(f'    <DataSet timestep="{t:.1f}" part="0" file="{rel}"/>')
    out('transient/cylinder_wake.pvd').write_text(
        '<?xml version="1.0"?>\n<VTKFile type="Collection" version="0.1">\n  <Collection>\n'
        + '\n'.join(wake_entries) + '\n  </Collection>\n</VTKFile>\n'
    )

    # 2. PVD + VTU：6 帧三维非结构网格瞬态热传导扩散（t = 0.0 ~ 0.5）。
    (CASES / 'transient/thermal_diffusion').mkdir(parents=True, exist_ok=True)
    heat_times = [round(step * .1, 2) for step in range(6)]
    base_img = vtk.vtkImageData()
    base_img.SetDimensions(3, 3, 2)
    base_img.SetSpacing(.45, .45, .5)
    base_hex = vtk.vtkAppendFilter()
    base_hex.AddInputData(base_img)
    base_hex.Update()
    base_ugrid = base_hex.GetOutput()
    hpts = np.array([base_ugrid.GetPoint(i) for i in range(base_ugrid.GetNumberOfPoints())])
    heat_entries = []
    for step, t in enumerate(heat_times):
        ugrid = vtk.vtkUnstructuredGrid()
        ugrid.DeepCopy(base_ugrid)
        sigma = .12 + .45 * t
        temp = 300 + (90 / (1 + 1.8 * t)) * np.exp(-((hpts - np.array([.45, .45, .25])) ** 2).sum(1) / sigma)
        ugrid.GetPointData().AddArray(_array('temperature', temp.astype('float32')))
        rel = f'thermal_diffusion/step_{step:02d}.vtu'
        _xml(vtk.vtkXMLUnstructuredGridWriter(), ugrid, CASES / 'transient' / rel)
        heat_entries.append(f'    <DataSet timestep="{t:.1f}" part="0" file="{rel}"/>')
    out('transient/thermal_diffusion.pvd').write_text(
        '<?xml version="1.0"?>\n<VTKFile type="Collection" version="0.1">\n  <Collection>\n'
        + '\n'.join(heat_entries) + '\n  </Collection>\n</VTKFile>\n'
    )

    # 3. PVD + 多块 VTM：5 帧流固耦合瞬态（每帧含 fluid + solid 两块，验证 PVD 仍收敛为 1 个可视化资产）。
    vtm_root = CASES / 'transient/coupled_blocks'
    vtm_root.mkdir(parents=True, exist_ok=True)
    vtm_entries = []
    for step in range(5):
        t = round(step * .1, 2)
        sdir = vtm_root / f'step_{step:02d}'
        sdir.mkdir(parents=True, exist_ok=True)
        fluid = vtk.vtkImageData()
        fluid.SetDimensions(6, 4, 1)
        fluid.SetSpacing(.25, .25, 1)
        fluid.SetOrigin(0, 0, 0)
        fy, fx = np.meshgrid(np.linspace(0, .75, 4), np.linspace(0, 1.25, 6), indexing='ij')
        fluid.GetPointData().AddArray(_array('temperature', (340 + 25 * np.sin(2.5 * fx - 5 * t) * (1 - fy)).astype('float32').ravel()))
        _xml(vtk.vtkXMLImageDataWriter(), fluid, sdir / 'fluid.vti')
        solid = vtk.vtkImageData()
        solid.SetDimensions(6, 3, 1)
        solid.SetSpacing(.25, .2, 1)
        solid.SetOrigin(0, -.45, 0)
        sy, sx = np.meshgrid(np.linspace(-.45, -.05, 3), np.linspace(0, 1.25, 6), indexing='ij')
        solid.GetPointData().AddArray(_array('temperature', (300 + 40 * (t + .2) * np.exp(-abs(sy) / .35) * (1 - .3 * sx)).astype('float32').ravel()))
        _xml(vtk.vtkXMLImageDataWriter(), solid, sdir / 'solid.vti')
        vtm_rel = f'coupled_blocks/step_{step:02d}/coupled.vtm'
        (CASES / 'transient' / vtm_rel).write_text(
            '<?xml version="1.0"?>\n'
            '<VTKFile type="vtkMultiBlockDataSet" version="1.0" byte_order="LittleEndian">\n'
            '  <vtkMultiBlockDataSet>\n'
            '    <DataSet index="0" name="fluid" file="fluid.vti"/>\n'
            '    <DataSet index="1" name="solid" file="solid.vti"/>\n'
            '  </vtkMultiBlockDataSet>\n'
            '</VTKFile>\n'
        )
        vtm_entries.append(f'    <DataSet timestep="{t:.1f}" part="0" file="{vtm_rel}"/>')
    out('transient/coupled_blocks.pvd').write_text(
        '<?xml version="1.0"?>\n<VTKFile type="Collection" version="0.1">\n  <Collection>\n'
        + '\n'.join(vtm_entries) + '\n  </Collection>\n</VTKFile>\n'
    )

    # 4. 单文件时序 VTKHDF：8 帧瞬态行波场（t = 0.0 ~ 0.7，与 cylinder_wake.pvd 时间网格完全对齐）。
    wave_plane = vtk.vtkPlaneSource()
    wave_plane.SetResolution(7, 4)
    wave_plane.SetOrigin(0, -.6, 0)
    wave_plane.SetPoint1(2.4, -.6, 0)
    wave_plane.SetPoint2(0, .6, 0)
    wave_plane.Update()
    wave_surf = _bare(wave_plane.GetOutput())
    wpts = np.array([wave_surf.GetPoint(i) for i in range(wave_surf.GetNumberOfPoints())])
    wave_series = [np.sin(3.6 * wpts[:, 0] - 7.0 * t) * np.exp(-wpts[:, 1] ** 2 / .2) for t in wake_times]
    _temporal_hdf(wave_surf, wake_times, {'wave_u': wave_series}, out('transient/traveling_wave.vtkhdf'))

    # 5. 单文件时序 VTKH5：6 帧三维脉动温度场（t = 0.0 ~ 0.5，与 thermal_diffusion.pvd 时间网格对齐）。
    pulse_box = vtk.vtkImageData()
    pulse_box.SetDimensions(4, 3, 3)
    pulse_box.SetSpacing(.35, .35, .35)
    pulse_hex = vtk.vtkAppendFilter()
    pulse_hex.AddInputData(pulse_box)
    pulse_hex.Update()
    pulse_grid = pulse_hex.GetOutput()
    ppts = np.array([pulse_grid.GetPoint(i) for i in range(pulse_grid.GetNumberOfPoints())])
    pulse_series = [
        300 + (55 + 35 * math.sin(2 * math.pi * t * 2)) * np.exp(-((ppts - np.array([.525, .35, .35])) ** 2).sum(1) / .22)
        for t in heat_times
    ]
    _temporal_hdf(pulse_grid, heat_times, {'temperature': pulse_series}, out('transient/thermal_pulse.vtkh5'))


# ---------- 张量 ----------

def tensor_cases():
    """NPY 2/4/5 维与 NPZ 多成员。"""
    x, y = grid(36, 64)
    field = 20 + 60 * np.exp(-((x + .4) ** 2 + (y - .2) ** 2) / .08) + 35 * np.exp(-((x - .5) ** 2 + (y + .3) ** 2) / .05)
    np.save(out('tensor/plate_temperature_2d.npy'), field.astype('float32'))

    x, y = grid(12, 16)
    x = (x + 1) * 2
    inside = (x - .8) ** 2 + y ** 2 < .12
    frames = []
    for t in range(8):
        phase = x * 2 - t * .8
        u = 1 - .6 * np.exp(-y ** 2 / .3) * (x > .8) + .1 * np.sin(phase) * y
        v = .4 * np.sin(phase) * np.exp(-y ** 2 / .5) * (x > .5)
        p = -.5 * (u ** 2 + v ** 2)
        frames.append([np.where(inside, np.nan, c) for c in (u, v, p)])
    np.save(out('tensor/cylinder_wake_4d.npy'), np.array(frames, dtype='float16'))

    x, y = grid(10, 12)
    data = np.empty((3, 5, 2, 10, 12))
    for m in range(3):
        for t in range(5):
            for k in range(2):
                cx = -.6 + .25 * t + .1 * (m - 1)
                data[m, t, k] = (10 - 4 * k) * np.exp(-((x - cx) ** 2 + (y - .1 * m) ** 2) / .15)
    np.save(out('tensor/ensemble_forecast_5d.npy'), data.astype('float16'))

    x, y = grid(16, 24)
    u, v, p = [], [], []
    for t in range(6):
        phase = 3 * x - t * .6
        u.append(1 + .3 * np.sin(phase) * np.cos(2 * y))
        v.append(.3 * np.cos(phase) * np.sin(2 * y))
        p.append(-.5 * (u[-1] ** 2 + v[-1] ** 2))
    residual = np.log10(np.abs(np.sin(5 * x) * np.cos(5 * y)) + 1e-6)
    residual[3, 4], residual[10, 18] = np.inf, -np.inf
    members = {'u': np.array(u, 'float16'), 'v': np.array(v, 'float16'), 'p': np.array(p, 'float16'),
               'x': np.linspace(0, 2.3, 24).astype('float32'), 'y': np.linspace(-.8, .8, 16).astype('float32'), 'residual': residual.astype('float32')}
    # 与 np.savez_compressed 同格式，但用最高压缩级别。
    with zipfile.ZipFile(out('tensor/flow_fields.npz'), 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, array in members.items():
            with archive.open(f'{name}.npy', 'w') as handle:
                np.lib.format.write_array(handle, array)


def torch_cases():
    """PT 单张量（转置后的非连续视图）与 PTH 权重字典；需要真实 torch。"""
    import torch

    torch.manual_seed(20261205)
    x, y = grid(16, 24)
    maps = np.stack([np.sin((k + 1) * 3 * x) * np.cos((k + 1) * 2 * y) for k in range(4)]).astype('float32')
    tensor = torch.from_numpy(np.ascontiguousarray(maps.transpose(0, 2, 1))).transpose(1, 2)
    torch.save(tensor, out('tensor/feature_maps.pt'))
    weights = OrderedDict([
        ('conv1.weight', torch.randn(8, 3, 3, 3)),
        ('conv1.bias', torch.randn(8) * .1),
        ('bn1.running_mean', torch.randn(8) * .2),
        ('bn1.num_batches_tracked', torch.tensor(1500)),
        ('fc.weight', torch.randn(10, 32) * .2),
        ('fc.bias', torch.zeros(10, dtype=torch.float64)),
        ('embed.weight', (torch.randn(16, 12) * .5).half()),
    ])
    torch.save(weights, out('tensor/model_state_dict.pth'))


# ---------- 表格 / 折线 / 文本 ----------

def table_cases():
    """四种文本表格后缀各一个。"""
    rows = ['case,airfoil,Re,Mach,alpha_deg,CL,CD,Cm']
    for i, (foil, re) in enumerate([(f, r) for f in ('NACA0012', 'NACA2412', 'NACA4415') for r in (3e5, 1e6, 3e6)]):
        for alpha in (0, 4, 8, 12):
            cl = (.11 * alpha + .25 * int(foil[5]) / 2) * (1 - .002 * alpha ** 2)
            rows.append(f'C{i:02d}-{alpha:02d},{foil},{re:.0e},{.15 + .05 * (i % 3):.2f},{alpha},{cl:.4f},{.006 + .0004 * alpha ** 2 * (1e6 / re) ** .2:.5f},{-.02 * int(foil[5]) - .002 * alpha:.4f}')
    out('table/airfoil_cases.csv').write_text('\n'.join(rows) + '\n')

    mats = [('铝合金 6061', 2700, 68.9, .33, 167, 896), ('不锈钢 304', 8000, 193, .29, 16.2, 500), ('钛合金 TC4', 4430, 113.8, .34, 6.7, 526),
            ('紫铜', 8960, 117, .34, 401, 385), ('碳纤维复合材料', 1600, 135, .3, 7, 1100), ('PEEK', 1320, 3.6, .4, .25, 1340), ('氧化铝陶瓷', 3950, 370, .22, 30, 880)]
    out('table/materials.tsv').write_text('材料\t密度_kg_m3\t杨氏模量_GPa\t泊松比\t导热系数_W_mK\t比热_J_kgK\n' + ''.join('\t'.join(map(str, m)) + '\n' for m in mats))

    lines = ['# 网格无关性验证：圆柱绕流 Re=100', 'cells  y_plus  Cd  St  wall_time_s']
    for n in (12000, 24000, 48000, 96000, 192000, 384000):
        lines.append(f'{n}  {30 / math.sqrt(n / 12000):.3f}  {1.33 + .2 * (12000 / n) ** .8:.4f}  {.1648 + .01 * (12000 / n):.4f}  {n * .0021:.1f}')
    out('table/mesh_independence.txt').write_text('\n'.join(lines) + '\n')

    lines = ['probe x y z U_mean p_mean T_mean']
    for i in range(24):
        x, z = .1 + .08 * (i % 6), .05 * (i // 6)
        lines.append(f'{i + 1} {x:.3f} 0.000 {z:.3f} {1.2 - .4 * math.exp(-((x - .35) / .1) ** 2):.4f} {101325 - 30 * x:.2f} {300 + 5 * z:.2f}')
    out('table/probe_points.dat').write_text('\n'.join(lines) + '\n')


def chart_cases():
    """四种文本后缀各一个折线案例：首列为横轴，其余列为曲线。"""
    lines = ['epoch,train_loss,val_loss,learning_rate']
    for e in range(1, 151):
        lr = 1e-3 * .5 * (1 + math.cos(math.pi * e / 150))
        train = 2.2 * math.exp(-e / 25) + .08 + .02 * rng.standard_normal()
        lines.append(f'{e},{train:.4f},{train * 1.08 + .03 + .015 * rng.standard_normal() + max(0, e - 110) * .002:.4f},{lr:.6f}')
    out('chart/training_log.csv').write_text('\n'.join(lines) + '\n')

    lines = ['alpha_deg\tCL_NACA0012\tCL_NACA2412']
    for a in range(-4, 21):
        stall = lambda a0: 1 / (1 + math.exp((a - a0) / 1.2))
        lines.append(f'{a}\t{.11 * a * stall(15) + (1.1 - .02 * (a - 15)) * (1 - stall(15)):.4f}\t{(.23 + .108 * a) * stall(17) + (1.5 - .03 * (a - 17)) * (1 - stall(17)):.4f}')
    out('chart/lift_polar.tsv').write_text('\n'.join(lines) + '\n')

    lines = ['# 测点 P1 / P2 压力脉动，采样 2 kHz', 'time_s p1_Pa p2_Pa']
    for i in range(240):
        t = i / 2000
        lines.append(f'{t:.4f} {120 * math.sin(2 * math.pi * 45 * t) + 15 * rng.standard_normal():.2f} {80 * math.sin(2 * math.pi * 45 * t - 1.1) + 30 * math.sin(2 * math.pi * 135 * t):.2f}')
    out('chart/probe_pressure.txt').write_text('\n'.join(lines) + '\n')

    lines = ['iteration Ux Uy p k omega']
    for it in range(0, 1200, 8):
        base = math.exp(-it / 180)
        lines.append(f'{it} ' + ' '.join(f'{base * s * (1 + .3 * math.sin(it / 23 + s)) + 1e-6:.3e}' for s in (1, .8, 3, .5, .6)))
    out('chart/residual_history.dat').write_text('\n'.join(lines) + '\n')


def text_cases():
    """求解器日志（非数字文本）与 JSON 作业配置。"""
    log = ['[2026-12-05 09:12:03] INFO  求解器 simpleFoam v2312 启动，进程数 16',
           '[2026-12-05 09:12:03] INFO  读取网格 constant/polyMesh：48000 单元，96120 面',
           '[2026-12-05 09:12:04] INFO  湍流模型 kOmegaSST，壁面函数 nutkWallFunction',
           '[2026-12-05 09:12:04] WARN  边界 outlet 未给出 k 的入流值，使用 zeroGradient']
    for it in range(1, 41):
        log.append(f'[2026-12-05 09:{12 + it // 6:02d}:{(it * 9) % 60:02d}] INFO  Time = {it * 25}  Ux 残差 {math.exp(-it / 6):.3e}  p 残差 {3 * math.exp(-it / 7):.3e}  连续性误差 {1e-5 * math.exp(-it / 9):.2e}')
    log += ['[2026-12-05 09:19:58] INFO  残差低于 1e-3，判定收敛', '[2026-12-05 09:19:58] INFO  写出 1000/ 时间步，耗时 475.2 s', '[2026-12-05 09:19:58] INFO  结束']
    out('text/solver_run.log.txt').write_text('\n'.join(log) + '\n')

    config = {
        'job': {'name': 'cylinder-re100', 'project': 'ai4e-demo', 'solver': 'simpleFoam', 'cores': 16},
        'mesh': {'cells': 48000, 'refinement': {'wake': 2, 'wall': 3}, 'y_plus_target': 1.0},
        'physics': {'Re': 100, 'U_inf': [1.0, 0.0, 0.0], 'nu': 1e-4, 'turbulence': 'kOmegaSST'},
        'numerics': {'schemes': {'div(phi,U)': 'bounded Gauss linearUpwind grad(U)', 'laplacian': 'Gauss linear corrected'},
                     'relaxation': {'U': .7, 'p': .3}, 'residual_tolerance': 1e-3, 'max_iterations': 2000},
        'outputs': {'fields': ['U', 'p', 'k', 'omega'], 'probes': [[.5, 0, 0], [1, .2, 0], [2, 0, 0]], 'write_interval': 100},
        'surrogate': {'model': 'FNO2d', 'modes': 16, 'width': 64, 'epochs': 150, 'checkpoint': 'model_state_dict.pth'},
    }
    out('text/job_config.json').write_text(json.dumps(config, ensure_ascii=False, indent=2) + '\n')


def write_index():
    """写案例清单并校验每个案例（含附属文件）不超过 10KB。"""
    items = []
    for identity, name, category, view, path, extras, *more in INDEX:
        files = [CASES / path]
        for extra in extras:
            target = CASES / extra
            files += [p for p in target.rglob('*') if p.is_file()] if target.is_dir() else [target]
        missing = [f for f in files if not f.exists()]
        assert not missing, f'{identity} 缺少文件：{missing}'
        size = sum(f.stat().st_size for f in files)
        assert size <= LIMIT, f'{identity} 共 {size} 字节，超过 10KB'
        print(f'{size:6d}  {identity:24s} {path}')
        items.append({'id': identity, 'name': name, 'category': category, 'view': view, 'path': path, 'extras': extras, **(more[0] if more else {})})
    (CASES / 'index.json').write_text(json.dumps(items, ensure_ascii=False, indent=1) + '\n')


if __name__ == '__main__':
    for make in (mesh_cases, transient_cases, tensor_cases, torch_cases, table_cases, chart_cases, text_cases):
        make()
    write_index()
