"""生成「选择案例导入」里的内置小案例：十大类（含三维瞬态、三维模型、点云、图片、视频）、覆盖每种支持的后缀，每个案例（含附属文件）不超过 10KB。

输出到 server/src/ai4e_viz/resources/examples/cases/<类别>/，并写 cases/index.json 作为案例清单。
    uv run --no-sync python scripts/make-examples.py --groups model3d,pointcloud,image,video
固定随机种子；重复生成内容一致。
"""
import argparse
import base64
import json
import math
import struct
import subprocess
import tempfile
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
    ('model3d-stl-flange', '阶梯圆筒法兰（STL）', 'model3d', 'mesh', 'model3d/mounting_flange.stl', []),
    ('model3d-obj-torus', '光滑三维圆环面（OBJ）', 'model3d', 'mesh', 'model3d/torus_ring.obj', []),
    ('model3d-ply-polyhedron', '顶点彩色多面体网格（PLY）', 'model3d', 'mesh', 'model3d/colored_polyhedron.ply', []),
    ('model3d-glb-capsule', '流线型返回舱实体（GLB）', 'model3d', 'mesh', 'model3d/aerospace_capsule.glb', []),
    ('model3d-gltf-bracket', '阶梯支架模型（glTF）', 'model3d', 'mesh', 'model3d/stepped_bracket.gltf', []),
    ('model3d-off-geodesic', '测地多面体外壳（OFF）', 'model3d', 'mesh', 'model3d/geodesic_shell.off', []),
    ('model3d-step-block', '开源 CAD 锥台壳体（STEP）', 'model3d', 'mesh', 'model3d/cad_frustum.step', []),
    ('model3d-stp-cylinder', '开源 CAD 轴套实体（STP）', 'model3d', 'mesh', 'model3d/cad_sleeve.stp', []),
    ('model3d-iges-cone', '开源 CAD 喷管锥体（IGES）', 'model3d', 'mesh', 'model3d/cad_nozzle.iges', []),
    ('model3d-igs-block', '开源 CAD 球体实模（IGS）', 'model3d', 'mesh', 'model3d/cad_sphere.igs', []),
    ('pointcloud-ply-terrain', '曲面高程真彩色点云（PLY）', 'pointcloud', 'mesh', 'pointcloud/terrain_rgb.ply', []),
    ('pointcloud-pcd-helix', '双螺旋扫描点云（PCD）', 'pointcloud', 'mesh', 'pointcloud/helix_scan.pcd', []),
    ('pointcloud-xyz-peak', '高斯山峰散点云（XYZ）', 'pointcloud', 'mesh', 'pointcloud/gaussian_peak.xyz', []),
    ('pointcloud-pts-pipe', '管道截面激光扫描点云（PTS）', 'pointcloud', 'mesh', 'pointcloud/pipe_scan.pts', []),
    ('pointcloud-las-lidar', '城市地形与建筑 LiDAR 点云（LAS）', 'pointcloud', 'mesh', 'pointcloud/urban_lidar.las', []),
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
    ('image-png-heatmap', '热场等值线示意图（PNG · 含透明通道）', 'image', 'image', 'image/thermal_contour.png', []),
    ('image-jpg-flow', '圆柱尾迹流场快照（JPG）', 'image', 'image', 'image/wake_snapshot.jpg', []),
    ('image-jpeg-section', '网格剖面参考图（JPEG）', 'image', 'image', 'image/mesh_section.jpeg', []),
    ('image-webp-vorticity', '涡量分布伪彩图（WebP）', 'image', 'image', 'image/vorticity_map.webp', []),
    ('image-gif-wave', '行波演化 5 帧动图（GIF）', 'image', 'image', 'image/wave_anim.gif', []),
    ('image-bmp-colorbar', '标定色卡位图（BMP）', 'image', 'image', 'image/calibration_card.bmp', []),
    ('image-svg-airfoil', '翼型升阻力矢量图（SVG）', 'image', 'image', 'image/airfoil_forces.svg', []),
    ('image-tif-microscopy', '显微 16-bit 多页切片（TIF · 2 页）', 'image', 'image', 'image/microscopy_slices.tif', []),
    ('image-tiff-thermal', '红外热成像伪彩图（TIFF）', 'image', 'image', 'image/infrared_field.tiff', []),
    ('video-mp4-wave', '行波演化 16 帧动画（MP4）', 'video', 'video', 'video/wave_field.mp4', []),
    ('video-webm-vortex', '涡旋演进 16 帧动画（WebM）', 'video', 'video', 'video/vortex_shedding.webm', []),
    ('video-mov-particles', '粒子轨道 16 帧动画（MOV）', 'video', 'video', 'video/particle_orbit.mov', []),
    ('video-avi-heat', '热传导扩散 16 帧动画（AVI）', 'video', 'video', 'video/heat_diffusion.avi', []),
    ('video-mkv-flow', '通道流动 16 帧动画（MKV）', 'video', 'video', 'video/channel_flow.mkv', []),
    ('video-wmv-pulse', '脉动热源 16 帧动画（WMV）', 'video', 'video', 'video/thermal_pulse.wmv', []),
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


# ---------- 三维模型（含开源 CAD STEP/IGES） ----------

def _write_gltf_mesh(verts: np.ndarray, indices: np.ndarray, path: Path, *, binary: bool):
    """按 glTF 2.0 规范写出紧凑单文件 .glb 或内嵌 data-URI 的 .gltf。"""
    v_bytes = np.ascontiguousarray(verts, dtype='<f4').tobytes()
    i_bytes = np.ascontiguousarray(indices, dtype='<u2').tobytes()
    pad_v = (4 - len(v_bytes) % 4) % 4
    pad_i = (4 - len(i_bytes) % 4) % 4
    buf = v_bytes + b'\x00' * pad_v + i_bytes + b'\x00' * pad_i
    v_min = verts.min(axis=0).astype(float).tolist()
    v_max = verts.max(axis=0).astype(float).tolist()
    doc = {
        'asset': {'version': '2.0', 'generator': 'ai4e-vis-examples'},
        'scene': 0,
        'scenes': [{'nodes': [0]}],
        'nodes': [{'mesh': 0}],
        'meshes': [{'primitives': [{'attributes': {'POSITION': 0}, 'indices': 1}]}],
        'accessors': [
            {'bufferView': 0, 'componentType': 5126, 'count': int(len(verts)), 'type': 'VEC3', 'min': v_min, 'max': v_max},
            {'bufferView': 1, 'componentType': 5123, 'count': int(len(indices)), 'type': 'SCALAR'},
        ],
        'bufferViews': [
            {'buffer': 0, 'byteOffset': 0, 'byteLength': len(v_bytes), 'target': 34962},
            {'buffer': 0, 'byteOffset': len(v_bytes) + pad_v, 'byteLength': len(i_bytes), 'target': 34963},
        ],
        'buffers': [{'byteLength': len(buf)}],
    }
    if not binary:
        doc['buffers'][0]['uri'] = 'data:application/octet-stream;base64,' + base64.b64encode(buf).decode('ascii')
        path.write_text(json.dumps(doc, separators=(',', ':')), encoding='utf-8')
        return
    json_bytes = json.dumps(doc, separators=(',', ':')).encode('utf-8')
    json_pad = (4 - len(json_bytes) % 4) % 4
    json_chunk = json_bytes + b' ' * json_pad
    total_len = 12 + 8 + len(json_chunk) + 8 + len(buf)
    header = struct.pack('<III', 0x46546C67, 2, total_len)
    c0 = struct.pack('<II', len(json_chunk), 0x4E4F534A) + json_chunk
    c1 = struct.pack('<II', len(buf), 0x004E4942) + buf
    path.write_bytes(header + c0 + c1)


def _polydata_to_tris(poly):
    """提取三角化 vtkPolyData 的顶点数组与 uint16 索引数组。"""
    import vtk
    from vtk.util.numpy_support import vtk_to_numpy

    tri = vtk.vtkTriangleFilter()
    tri.SetInputData(poly)
    tri.Update()
    out_poly = tri.GetOutput()
    verts = vtk_to_numpy(out_poly.GetPoints().GetData()).astype(np.float32)
    conn = vtk_to_numpy(out_poly.GetPolys().GetConnectivityArray()).astype(np.uint16)
    return verts, conn


def model3d_cases():
    """十种三维模型（含开源 CAD STEP/STP/IGES/IGS）小案例。"""
    import vtk
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeSphere
    from OCP.IGESControl import IGESControl_Controller, IGESControl_Writer
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    # 1. 二进制 STL：阶梯圆筒法兰（约 64 面）
    cyl = vtk.vtkCylinderSource()
    cyl.SetResolution(16)
    cyl.SetRadius(.6)
    cyl.SetHeight(1.2)
    cyl.Update()
    tri = vtk.vtkTriangleFilter()
    tri.SetInputData(cyl.GetOutput())
    tri.Update()
    stl_w = vtk.vtkSTLWriter()
    stl_w.SetFileTypeToBinary()
    stl_w.SetFileName(str(out('model3d/mounting_flange.stl')))
    stl_w.SetInputData(tri.GetOutput())
    stl_w.Write()

    # 2. OBJ：光滑参数圆环面
    nu, nv = 12, 8
    R, r = 1.0, .35
    obj_lines = ['# AI4E-VIS Torus Model (OBJ)']
    for i in range(nu):
        u = 2 * math.pi * i / nu
        for j in range(nv):
            v = 2 * math.pi * j / nv
            x = (R + r * math.cos(v)) * math.cos(u)
            y = (R + r * math.cos(v)) * math.sin(u)
            z = r * math.sin(v)
            obj_lines.append(f'v {x:.4f} {y:.4f} {z:.4f}')
    for i in range(nu):
        ni = (i + 1) % nu
        for j in range(nv):
            nj = (j + 1) % nv
            a, b = i * nv + j + 1, ni * nv + j + 1
            c, d = ni * nv + nj + 1, i * nv + nj + 1
            obj_lines.append(f'f {a} {b} {c}')
            obj_lines.append(f'f {a} {c} {d}')
    out('model3d/torus_ring.obj').write_text('\n'.join(obj_lines) + '\n', encoding='utf-8')

    # 3. PLY：带顶点 RGB 真彩色的多面体网格
    sph = vtk.vtkSphereSource()
    sph.SetThetaResolution(14)
    sph.SetPhiResolution(10)
    sph.SetRadius(.8)
    sph.Update()
    surf = _bare(sph.GetOutput())
    pts = np.array([surf.GetPoint(i) for i in range(surf.GetNumberOfPoints())])
    rgb = np.stack([
        np.clip((pts[:, 0] + .8) / 1.6 * 255, 0, 255),
        np.clip((pts[:, 1] + .8) / 1.6 * 255, 0, 255),
        np.clip((pts[:, 2] + .8) / 1.6 * 255, 0, 255),
    ], axis=-1).astype(np.uint8)
    surf.GetPointData().AddArray(_array('RGB', rgb, 3))
    ply_w = vtk.vtkPLYWriter()
    ply_w.SetFileTypeToBinary()
    ply_w.SetArrayName('RGB')
    ply_w.SetFileName(str(out('model3d/colored_polyhedron.ply')))
    ply_w.SetInputData(surf)
    ply_w.Write()

    # 4. GLB：流线型锥体返回舱
    cone = vtk.vtkConeSource()
    cone.SetResolution(20)
    cone.SetRadius(.7)
    cone.SetHeight(1.4)
    cone.Update()
    verts, conn = _polydata_to_tris(cone.GetOutput())
    _write_gltf_mesh(verts, conn, out('model3d/aerospace_capsule.glb'), binary=True)

    # 5. glTF：内嵌 buffer 阶梯支架
    box1 = vtk.vtkCubeSource()
    box1.SetBounds(-1.0, 1.0, -.5, .5, 0.0, .35)
    box1.Update()
    box2 = vtk.vtkCubeSource()
    box2.SetBounds(-.4, .4, -.35, .35, .35, 1.05)
    box2.Update()
    app = vtk.vtkAppendPolyData()
    app.AddInputData(box1.GetOutput())
    app.AddInputData(box2.GetOutput())
    app.Update()
    verts, conn = _polydata_to_tris(app.GetOutput())
    _write_gltf_mesh(verts, conn, out('model3d/stepped_bracket.gltf'), binary=False)

    # 6. OFF：测地壳体多面体
    geo = vtk.vtkPlatonicSolidSource()
    geo.SetSolidTypeToIcosahedron()
    geo.Update()
    sub = vtk.vtkLinearSubdivisionFilter()
    sub.SetInputData(geo.GetOutput())
    sub.SetNumberOfSubdivisions(1)
    sub.Update()
    gverts, gconn = _polydata_to_tris(sub.GetOutput())
    gverts = gverts / np.linalg.norm(gverts, axis=1, keepdims=True)
    off_lines = ['OFF', f'{len(gverts)} {len(gconn) // 3} 0']
    off_lines += [f'{v[0]:.4f} {v[1]:.4f} {v[2]:.4f}' for v in gverts]
    for k in range(0, len(gconn), 3):
        off_lines.append(f'3 {gconn[k]} {gconn[k + 1]} {gconn[k + 2]}')
    out('model3d/geodesic_shell.off').write_text('\n'.join(off_lines) + '\n', encoding='utf-8')

    # 7 & 8. 开源 CAD STEP / STP（OpenCASCADE 写出标准 ISO-10303-21）
    def write_step(shape, rel_path):
        w = STEPControl_Writer()
        w.Transfer(shape, STEPControl_AsIs)
        w.Write(str(out(rel_path)))

    write_step(BRepPrimAPI_MakeCone(0.85, 0.35, 1.4).Shape(), 'model3d/cad_frustum.step')
    write_step(BRepPrimAPI_MakeCylinder(0.6, 1.6).Shape(), 'model3d/cad_sleeve.stp')

    # 9 & 10. 开源 CAD IGES / IGS
    IGESControl_Controller.Init_s()

    def write_iges(shape, rel_path):
        w = IGESControl_Writer()
        w.AddShape(shape)
        w.ComputeModel()
        w.Write(str(out(rel_path)))

    write_iges(BRepPrimAPI_MakeCone(0.8, 0.3, 1.5).Shape(), 'model3d/cad_nozzle.iges')
    write_iges(BRepPrimAPI_MakeSphere(0.75).Shape(), 'model3d/cad_sphere.igs')


# ---------- 点云 ----------

def pointcloud_cases():
    """五种点云后缀（PLY/PCD/XYZ/PTS/LAS）≤10KB 小案例，全部带真彩或物理属性。"""
    # 1. 纯顶点二进制 PLY：曲面高程真彩色点云（0 面片）
    gx, gy = np.meshgrid(np.linspace(-1.2, 1.2, 15), np.linspace(-1.2, 1.2, 12))
    px, py = gx.ravel().astype(np.float32), gy.ravel().astype(np.float32)
    pz = (0.45 * np.sin(2.0 * px) * np.cos(1.8 * py) + 0.25 * np.exp(-(px ** 2 + py ** 2))).astype(np.float32)
    norm_z = (pz - pz.min()) / max(float(pz.max() - pz.min()), 1e-6)
    pr = np.clip(norm_z * 255, 0, 255).astype(np.uint8)
    pg = np.clip((1.0 - np.abs(norm_z - 0.5) * 2) * 235, 0, 255).astype(np.uint8)
    pb = np.clip((1.0 - norm_z) * 255, 0, 255).astype(np.uint8)
    ply_head = (
        'ply\nformat binary_little_endian 1.0\n'
        f'element vertex {len(px)}\n'
        'property float x\nproperty float y\nproperty float z\n'
        'property uchar red\nproperty uchar green\nproperty uchar blue\n'
        'property float elevation\nend_header\n'
    ).encode('ascii')
    ply_body = bytearray()
    for i in range(len(px)):
        ply_body.extend(struct.pack('<fffBBBf', float(px[i]), float(py[i]), float(pz[i]), int(pr[i]), int(pg[i]), int(pb[i]), float(pz[i])))
    out('pointcloud/terrain_rgb.ply').write_bytes(ply_head + bytes(ply_body))

    # 2. 二进制 PCD：双螺旋扫描点云（带强度与打包 RGB）
    n_pcd = 200
    t = np.linspace(0, 4 * math.pi, n_pcd, dtype=np.float32)
    arm = (np.arange(n_pcd) % 2) * math.pi
    hx = (0.75 * np.cos(t + arm)).astype(np.float32)
    hy = (0.75 * np.sin(t + arm)).astype(np.float32)
    hz = np.linspace(-1.0, 1.0, n_pcd, dtype=np.float32)
    intensity = (0.5 + 0.5 * np.sin(t * 1.5)).astype(np.float32)
    hr = np.clip(((hz + 1.0) / 2.0) * 255, 0, 255).astype(np.uint32)
    hg = np.clip((1.0 - np.abs(hz)) * 220 + 30, 0, 255).astype(np.uint32)
    hb = np.clip((1.0 - (hz + 1.0) / 2.0) * 255, 0, 255).astype(np.uint32)
    rgb_packed = ((hr << 16) | (hg << 8) | hb).astype(np.uint32)
    pcd_head = (
        '# .PCD v0.7 - Point Cloud Data file format\n'
        'VERSION 0.7\nFIELDS x y z intensity rgb\nSIZE 4 4 4 4 4\n'
        'TYPE F F F F U\nCOUNT 1 1 1 1 1\n'
        f'WIDTH {n_pcd}\nHEIGHT 1\nVIEWPOINT 0 0 0 1 0 0 0\n'
        f'POINTS {n_pcd}\nDATA binary\n'
    ).encode('ascii')
    pcd_body = bytearray()
    for i in range(n_pcd):
        pcd_body.extend(struct.pack('<ffffI', float(hx[i]), float(hy[i]), float(hz[i]), float(intensity[i]), int(rgb_packed[i])))
    out('pointcloud/helix_scan.pcd').write_bytes(pcd_head + bytes(pcd_body))

    # 3. 文本 XYZ：高斯山峰散点云（带表头与 intensity）
    xx, yy = np.meshgrid(np.linspace(-1.5, 1.5, 13), np.linspace(-1.5, 1.5, 13))
    xx, yy = xx.ravel(), yy.ravel()
    zz = np.exp(-0.7 * (xx ** 2 + yy ** 2)) + 0.45 * np.exp(-1.5 * ((xx - 0.8) ** 2 + (yy + 0.6) ** 2))
    xyz_lines = ['# AI4E-VIS Gaussian Peak Point Cloud', 'x y z intensity']
    for x0, y0, z0 in zip(xx, yy, zz):
        xyz_lines.append(f'{x0:.3f} {y0:.3f} {z0:.3f} {z0 * 100:.1f}')
    out('pointcloud/gaussian_peak.xyz').write_text('\n'.join(xyz_lines) + '\n', encoding='utf-8')

    # 4. 激光扫描仪 PTS：管道截面扫描点云（首行点数 + x y z intensity r g b）
    nt, nz = 20, 8
    pts_lines = [str(nt * nz)]
    for iz in range(nz):
        z0 = -0.8 + iz * 0.22
        for it in range(nt):
            ang = 2 * math.pi * it / nt
            rad = 0.65 + 0.04 * math.sin(3 * ang + iz * 0.5)
            inten = int(80 + 160 * (iz / max(nz - 1, 1)))
            r_c = int(40 + 200 * (iz / max(nz - 1, 1)))
            g_c = int(170 - 70 * abs(math.cos(ang)))
            b_c = int(240 - 180 * (iz / max(nz - 1, 1)))
            pts_lines.append(f'{rad * math.cos(ang):.3f} {rad * math.sin(ang):.3f} {z0:.3f} {inten} {r_c} {g_c} {b_c}')
    out('pointcloud/pipe_scan.pts').write_text('\n'.join(pts_lines) + '\n', encoding='utf-8')

    # 5. ASPRS LAS 1.2（点格式 2，含强度、分类与 RGB，220 点约 5.9 KB，居中于原点便于首帧居中显示）
    pts_las = []
    # 地面点（分类=2）+ 建筑屋顶（分类=6）+ 植被点（分类=4）
    for ix in range(12):
        for iy in range(12):
            lx, ly = ix * 0.5 - 2.75, iy * 0.5 - 2.75
            in_bldg = -1.25 <= lx <= 0.75 and -1.25 <= ly <= 0.75
            if in_bldg:
                lz, cls, inten, cr, cg, cb = 1.6, 6, 42000, 235, 125, 85
            else:
                lz = -0.4 + 0.15 * math.sin((lx + 2.75) * 0.7) * np.cos((ly + 2.75) * 0.7)
                cls, inten, cr, cg, cb = 2, 18000, 110, 145, 175
            pts_las.append((lx, ly, lz, inten, cls, cr, cg, cb))
    for k in range(76):
        ang = k * 0.45
        rad = 0.2 + 0.65 * (k / 76)
        lx, ly = 1.75 + rad * math.cos(ang), -1.45 + rad * math.sin(ang)
        lz = -0.2 + 1.8 * (1.0 - rad / 0.9)
        pts_las.append((lx, ly, lz, 31000, 4, 65, 210, 95))

    coords = np.array([(p[0], p[1], p[2]) for p in pts_las], dtype=np.float64)
    scale = 0.001
    n_las = len(pts_las)
    header = bytearray(227)
    header[0:4] = b'LASF'
    struct.pack_into('<BB', header, 24, 1, 2)  # LAS 1.2
    header[26:58] = b'AI4E-VIS Example'.ljust(32, b'\x00')
    header[58:90] = b'make-examples.py'.ljust(32, b'\x00')
    struct.pack_into('<H', header, 94, 227)  # Header Size
    struct.pack_into('<I', header, 96, 227)  # Offset to point data
    struct.pack_into('<B', header, 104, 2)   # Point Data Format 2 (XYZ + Intensity + Classification + RGB)
    struct.pack_into('<H', header, 105, 26)  # Record length
    struct.pack_into('<I', header, 107, n_las)
    struct.pack_into('<I', header, 111, n_las)
    struct.pack_into('<ddd', header, 131, scale, scale, scale)
    struct.pack_into('<ddd', header, 155, 0.0, 0.0, 0.0)
    struct.pack_into('<dddddd', header, 179,
                     float(coords[:, 0].max()), float(coords[:, 0].min()),
                     float(coords[:, 1].max()), float(coords[:, 1].min()),
                     float(coords[:, 2].max()), float(coords[:, 2].min()))
    body = bytearray()
    for lx, ly, lz, inten, cls, cr, cg, cb in pts_las:
        body.extend(struct.pack(
            '<iiiHBBbBH3H',
            int(round(lx / scale)), int(round(ly / scale)), int(round(lz / scale)),
            int(inten), 0x11, int(cls), 0, 0, 1,
            int(cr) << 8, int(cg) << 8, int(cb) << 8,
        ))
    out('pointcloud/urban_lidar.las').write_bytes(bytes(header) + bytes(body))


# ---------- 图片 ----------

def _colormap_rgb(values: np.ndarray) -> np.ndarray:
    """将 [0,1] 标量场映射为高对比蓝-青-黄-红伪彩 RGB (uint8)。"""
    v = np.clip(values, 0.0, 1.0)
    r = np.clip(1.5 - np.abs(4 * v - 3), 0, 1)
    g = np.clip(1.5 - np.abs(4 * v - 2), 0, 1)
    b = np.clip(1.5 - np.abs(4 * v - 1), 0, 1)
    return (np.stack([r, g, b], axis=-1) * 255).astype(np.uint8)


def image_cases():
    """九种图片后缀（PNG/JPG/JPEG/WebP/GIF/BMP/SVG/TIF/TIFF）≤10KB 小案例。"""
    from PIL import Image, ImageDraw

    # 1. PNG：含透明通道的热场等值线图 (128×96)
    xx, yy = grid(96, 128)
    field = np.exp(-((xx + .35) ** 2 + (yy - .1) ** 2) / .22) + .7 * np.exp(-((xx - .45) ** 2 + (yy + .25) ** 2) / .18)
    norm = field / field.max()
    rgb = _colormap_rgb(norm)
    alpha = np.where(norm > .12, 255, 0).astype(np.uint8)
    contour = np.abs((norm * 8) - np.round(norm * 8)) < .06
    rgb[contour & (alpha > 0)] = [255, 255, 255]
    Image.fromarray(np.dstack([rgb, alpha]), mode='RGBA').save(out('image/thermal_contour.png'), optimize=True)

    # 2. JPG：圆柱尾迹流场快照 (160×100)
    xx, yy = grid(100, 160)
    wake = .5 + .45 * np.sin(5.0 * xx) * np.exp(-yy ** 2 / .28) * np.clip((xx + .6) / 1.0, 0, 1)
    cyl_mask = ((xx + .55) ** 2 + yy ** 2) < .05
    wake_rgb = _colormap_rgb(wake)
    wake_rgb[cyl_mask] = [30, 36, 48]
    Image.fromarray(wake_rgb, mode='RGB').save(out('image/wake_snapshot.jpg'), format='JPEG', quality=76, optimize=True)

    # 3. JPEG：网格剖面参考图 (160×100)
    img_sec = Image.new('RGB', (160, 100), (22, 31, 46))
    draw = ImageDraw.Draw(img_sec)
    for gx_i in range(8, 160, 16):
        draw.line([(gx_i, 8), (gx_i, 92)], fill=(58, 92, 138), width=1)
    for gy_i in range(10, 100, 15):
        draw.line([(8, gy_i), (152, gy_i)], fill=(58, 92, 138), width=1)
    draw.ellipse([54, 24, 106, 76], fill=(235, 118, 62), outline=(255, 224, 130), width=2)
    img_sec.save(out('image/mesh_section.jpeg'), format='JPEG', quality=76, optimize=True)

    # 4. WebP：涡量分布伪彩图 (160×100 RGBA)
    vort = .5 + .5 * np.sin(4.2 * xx - .8) * np.cos(3.0 * yy) * np.exp(-.4 * (xx ** 2 + yy ** 2))
    Image.fromarray(_colormap_rgb(vort), mode='RGB').save(out('image/vorticity_map.webp'), format='WEBP', quality=75)

    # 5. GIF：5 帧波动演化动图 (72×48, 16 色)
    gx, gy = grid(48, 72)
    gif_frames = []
    for step in range(5):
        w = .5 + .48 * np.sin(4.5 * gx - step * (2 * math.pi / 5)) * np.exp(-gy ** 2 / .35)
        gif_frames.append(Image.fromarray(_colormap_rgb(w), mode='RGB').quantize(colors=16))
    gif_frames[0].save(out('image/wave_anim.gif'), save_all=True, append_images=gif_frames[1:], duration=150, loop=0, optimize=True)

    # 6. BMP：标定色卡位图 (64×40 RGB，7734 字节 < 10KB)
    bx, by = grid(40, 64)
    bar = np.repeat(np.linspace(0, 1, 64)[None, :], 40, axis=0)
    bmp_rgb = _colormap_rgb(bar)
    bmp_rgb[:6, :] = [245, 245, 245]
    bmp_rgb[-6:, :] = [24, 28, 36]
    Image.fromarray(bmp_rgb, mode='RGB').save(out('image/calibration_card.bmp'), format='BMP')

    # 7. SVG：翼型受力矢量示意图
    svg = '''<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180" viewBox="0 0 320 180">
  <rect width="320" height="180" fill="#0f172a"/>
  <g stroke="#1e293b" stroke-width="1">
    <line x1="0" y1="45" x2="320" y2="45"/><line x1="0" y1="90" x2="320" y2="90"/><line x1="0" y1="135" x2="320" y2="135"/>
    <line x1="80" y1="0" x2="80" y2="180"/><line x1="160" y1="0" x2="160" y2="180"/><line x1="240" y1="0" x2="240" y2="180"/>
  </g>
  <path d="M 70 100 C 95 62, 175 68, 250 96 C 185 112, 108 118, 70 100 Z" fill="#38bdf8" fill-opacity="0.35" stroke="#38bdf8" stroke-width="2.5"/>
  <line x1="145" y1="92" x2="145" y2="28" stroke="#22c55e" stroke-width="3"/>
  <polygon points="145,20 139,32 151,32" fill="#22c55e"/>
  <text x="154" y="34" fill="#86efac" font-family="sans-serif" font-size="13">Lift (CL)</text>
  <line x1="145" y1="92" x2="225" y2="92" stroke="#f97316" stroke-width="3"/>
  <polygon points="233,92 221,86 221,98" fill="#f97316"/>
  <text x="206" y="114" fill="#fdba74" font-family="sans-serif" font-size="13">Drag (CD)</text>
  <text x="16" y="24" fill="#e2e8f0" font-family="sans-serif" font-size="13">NACA 2412 Airfoil Forces</text>
</svg>
'''
    out('image/airfoil_forces.svg').write_text(svg, encoding='utf-8')

    # 8. TIF：2 页 16-bit 灰度科研显微切片（验证多页切帧 + 16-bit 拉伸）
    mx, my = grid(48, 48)
    p0 = (1200 + 28000 * np.exp(-((mx + .25) ** 2 + (my + .15) ** 2) / .14) + 18000 * np.exp(-((mx - .4) ** 2 + (my - .3) ** 2) / .08)).astype(np.uint16)
    p1 = (1500 + 26000 * np.exp(-((mx - .2) ** 2 + (my + .3) ** 2) / .16) + 22000 * np.exp(-((mx + .35) ** 2 + (my - .25) ** 2) / .10)).astype(np.uint16)
    t0, t1 = Image.fromarray(p0), Image.fromarray(p1)
    t0.save(out('image/microscopy_slices.tif'), save_all=True, append_images=[t1], compression='tiff_deflate')

    # 9. TIFF：红外热成像伪彩图 (96×64 RGB Deflate)
    tx, ty = grid(64, 96)
    ir = np.exp(-((tx - .1) ** 2 / .35 + (ty + .05) ** 2 / .2))
    Image.fromarray(_colormap_rgb(ir), mode='RGB').save(out('image/infrared_field.tiff'), format='TIFF', compression='tiff_deflate')


# ---------- 视频（6 种主流现代 + 传统封装，均 ≤ 10KB 且可真实播放） ----------

def _encode_video_frames(frames: list[np.ndarray], target: Path, codec_args: list[str], fps: int = 8):
    """使用随包 imageio-ffmpeg 将 RGB 帧序列编码为紧凑可播视频文件。"""
    import imageio_ffmpeg

    exe = imageio_ffmpeg.get_ffmpeg_exe()
    h, w, _ = frames[0].shape
    raw = b''.join(np.ascontiguousarray(f, dtype=np.uint8).tobytes() for f in frames)
    cmd = [
        exe, '-y', '-hide_banner', '-loglevel', 'error',
        '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w}x{h}', '-r', str(fps),
        '-i', 'pipe:0',
        *codec_args,
        str(target),
    ]
    proc = subprocess.run(cmd, input=raw, capture_output=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f'编码示例视频 {target.name} 失败：{proc.stderr.decode("utf-8", errors="replace")}')


def video_cases():
    """六种视频后缀（MP4/WebM/MOV/AVI/MKV/WMV）真实多帧 ≤10KB 小案例。"""
    w, h, n_frames = 128, 96, 16
    vx, vy = grid(h, w)

    def make_frames(kind: str) -> list[np.ndarray]:
        seq = []
        for i in range(n_frames):
            phase = 2 * math.pi * i / n_frames
            if kind == 'wave':
                val = .5 + .45 * np.sin(3.5 * vx - phase) * np.exp(-vy ** 2 / .5)
            elif kind == 'vortex':
                ang = np.arctan2(vy, vx)
                rad = np.hypot(vx, vy)
                val = .5 + .45 * np.sin(2 * ang - 3.5 * rad + phase) * np.exp(-rad ** 2 / .9)
            elif kind == 'orbit':
                cx, cy = .55 * math.cos(phase), .45 * math.sin(phase)
                val = np.exp(-((vx - cx) ** 2 + (vy - cy) ** 2) / .08) + .35 * np.exp(-((vx + cx) ** 2 + (vy + cy) ** 2) / .12)
            elif kind == 'heat':
                sigma = .08 + .45 * (i / max(n_frames - 1, 1))
                val = np.exp(-(vx ** 2 + vy ** 2) / sigma)
            elif kind == 'channel':
                val = .5 + .4 * np.sin(4.0 * vx - phase) * (1.0 - .6 * vy ** 2)
            else:
                val = (.4 + .5 * math.sin(phase) ** 2) * np.exp(-(vx ** 2 + vy ** 2) / .3)
            seq.append(_colormap_rgb(val))
        return seq

    _encode_video_frames(make_frames('wave'), out('video/wave_field.mp4'), [
        '-c:v', 'libx264', '-preset', 'veryslow', '-crf', '31', '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
    ])
    _encode_video_frames(make_frames('vortex'), out('video/vortex_shedding.webm'), [
        '-c:v', 'libvpx', '-b:v', '24k', '-pix_fmt', 'yuv420p',
    ])
    _encode_video_frames(make_frames('orbit'), out('video/particle_orbit.mov'), [
        '-c:v', 'libx264', '-preset', 'veryslow', '-crf', '31', '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
    ])
    _encode_video_frames(make_frames('heat'), out('video/heat_diffusion.avi'), [
        '-c:v', 'mpeg4', '-q:v', '14', '-pix_fmt', 'yuv420p',
    ])
    _encode_video_frames(make_frames('channel'), out('video/channel_flow.mkv'), [
        '-c:v', 'libx264', '-preset', 'veryslow', '-crf', '31', '-pix_fmt', 'yuv420p',
    ])
    _encode_video_frames(make_frames('pulse'), out('video/thermal_pulse.wmv'), [
        '-c:v', 'wmv2', '-q:v', '14', '-pix_fmt', 'yuv420p',
    ])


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


GENERATORS = {
    'mesh': mesh_cases,
    'transient': transient_cases,
    'model3d': model3d_cases,
    'pointcloud': pointcloud_cases,
    'tensor': tensor_cases,
    'torch': torch_cases,
    'table': table_cases,
    'chart': chart_cases,
    'text': text_cases,
    'image': image_cases,
    'video': video_cases,
}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='生成 VIS 内置 ≤10KB 小案例')
    parser.add_argument('--groups', default='', help='仅生成指定分组（逗号分隔），留空则生成全部分组')
    args = parser.parse_args()
    selected = [g.strip() for g in args.groups.split(',') if g.strip()] or list(GENERATORS)
    for group in selected:
        GENERATORS[group]()
    write_index()
