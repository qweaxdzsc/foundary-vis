# Blunt Fin 三维翼片外流场

原始文件来自 PyVista Example Data，固定版本 `5a3de12d34c24aa5dd5e5db1cbc2defebc0d4da3`。

- [PLOT3D 网格 bluntfinxyz.bin](https://github.com/pyvista/data/blob/5a3de12d34c24aa5dd5e5db1cbc2defebc0d4da3/Data/bluntfinxyz.bin)，SHA-256 `b0748b066152c7001d2979245e729da32b44eb6f171b0c49cf6ed0eb84fe0e6a`。
- [PLOT3D 流场 bluntfinq.bin](https://github.com/pyvista/data/blob/5a3de12d34c24aa5dd5e5db1cbc2defebc0d4da3/Data/bluntfinq.bin)，SHA-256 `1fa8642d08f6bbbda6a7bc95571a06ec26afa8abac556a7330bfc74b60899397`。
- [上游数据仓库许可](https://github.com/pyvista/data/blob/5a3de12d34c24aa5dd5e5db1cbc2defebc0d4da3/LICENSE)，副本 `LICENSE-blunt-fin.txt`。

使用 `vtkMultiBlockPLOT3DReader` 读取原网格与解，启用格式自动检测、标量函数 110（Pressure）和向量函数 200（Velocity），使用默认比热比 1.4。使用 `vtkAppendFilter`（关闭点合并）将原体单元显式化，再用 `vtkUnstructuredGridWriter` 以 Legacy VTK Binary 写出单文件。点坐标和场数组逐值一致。网格为 40×32×32 个点、37,479 个体单元，保留密度、动量、总能量以及 VTK 派生的压力与速度。数值按源 PLOT3D 归一化尺度保留。
