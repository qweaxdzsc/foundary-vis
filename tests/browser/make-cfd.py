"""生成三维圆柱绕流解析验证场；用于交互/数值核验，不冒充Navier-Stokes仿真结果。"""
from pathlib import Path
import math,json,hashlib,sys
import numpy as np
import vtk
from vtk.util.numpy_support import numpy_to_vtk
b=Path(sys.argv[1]).resolve();b.mkdir(parents=True,exist_ok=True);a=.5;nr=25;nt=96;nz=17
radii=np.geomspace(a,4,nr);angles=np.arange(nt)*2*np.pi/nt;zs=np.linspace(-1,1,nz)
points=[];vel=[];pressure=[];tracer=[]
for z in zs:
 for rad in radii:
  for theta in angles:
   x,y=rad*np.cos(theta),rad*np.sin(theta);q=a*a/(rad*rad);u=1-q*np.cos(2*theta);v=-q*np.sin(2*theta);w=.08*np.sin(np.pi*z)*np.exp(-((rad-1.5)/2)**2)
   points.append([x,y,z]);vel.append([u,v,w]);pressure.append(1-(u*u+v*v+w*w));tracer.append(x+2*y+3*z)
grid=vtk.vtkUnstructuredGrid();p=vtk.vtkPoints();p.SetData(numpy_to_vtk(np.array(points),deep=True));grid.SetPoints(p)
def ix(i,j,k):
 """闭合周向索引，网格不含重复接缝点。"""
 return (k*nr+i)*nt+(j%nt)
for k in range(nz-1):
 for i in range(nr-1):
  for j in range(nt):
   cell=vtk.vtkHexahedron()
   for n,index in enumerate([ix(i,j,k),ix(i+1,j,k),ix(i+1,j+1,k),ix(i,j+1,k),ix(i,j,k+1),ix(i+1,j,k+1),ix(i+1,j+1,k+1),ix(i,j+1,k+1)]):cell.GetPointIds().SetId(n,index)
   grid.InsertNextCell(cell.GetCellType(),cell.GetPointIds())
for name,values in [('Velocity',vel),('Pressure',pressure),('LinearTruth',tracer)]:
 array=numpy_to_vtk(np.asarray(values),deep=True);array.SetName(name);grid.GetPointData().AddArray(array)
grid.GetPointData().SetActiveVectors('Velocity');grid.GetPointData().SetActiveScalars('Pressure')
path=b/'cylinder-flow-3d.vtk';writer=vtk.vtkUnstructuredGridWriter();writer.SetFileName(str(path));writer.SetInputData(grid);writer.SetFileTypeToBinary();assert writer.Write()
reader=vtk.vtkUnstructuredGridReader();reader.SetFileName(str(path));reader.Update();actual=reader.GetOutput();assert actual.GetNumberOfPoints()==len(points)
report={'kind':'3D cylinder potential-flow validation field with axial variation','not_a_navier_stokes_simulation':True,'points':actual.GetNumberOfPoints(),'hexahedral_cells':actual.GetNumberOfCells(),'bounds':actual.GetBounds(),'fields':['Velocity','Pressure','LinearTruth'],'known_probe':{'position':[2,0,0],'Velocity':[.9375,0,0],'Pressure':.12109375,'LinearTruth':2},'linear_line_truth':'[1,1,0]→[3,1,0]: LinearTruth=3→5','file':path.name,'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()};(b/'cylinder-manifest.json').write_text(json.dumps(report,indent=2));print(json.dumps(report))
