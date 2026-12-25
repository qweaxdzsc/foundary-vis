/** 根据可见几何包围盒为整段相机转动确定固定取景，避免逐帧重置导致缩放跳动。 */
type Vec = [number, number, number]

/** 摄影机坐标轴用单位向量计算投影。 */
function cross(a: Vec, b: Vec): Vec {
  const v: Vec = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
  const m = Math.hypot(...v)
  if (m < 1e-9) throw new Error('相机方向与上方向共线')
  return [v[0] / m, v[1] / m, v[2] / m]
}

/** 包围盒顶点沿相机轴的有向长度。 */
function dot(a: Vec, b: Vec) {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

/** 遍历视角和八个角，分别约束透视距离与平行投影半高，留出 7% 边距。 */
export function fitOrbit(bounds: readonly number[], directions: Vec[], up: Vec, aspect: number, verticalTan: number) {
  const center: Vec = [(bounds[0] + bounds[1]) / 2, (bounds[2] + bounds[3]) / 2, (bounds[4] + bounds[5]) / 2]
  let distance = 0
  let scale = 0
  for (const n of directions) {
    const right = cross(up, n), vertical = cross(n, right)
    for (let i = 0; i < 8; i++) {
      const d: Vec = [bounds[i & 1] - center[0], bounds[2 + ((i >> 1) & 1)] - center[1], bounds[4 + ((i >> 2) & 1)] - center[2]]
      const half = 1.07 * Math.max(Math.abs(dot(d, right)) / aspect, Math.abs(dot(d, vertical)))
      scale = Math.max(scale, half)
      distance = Math.max(distance, dot(n, d) + half / verticalTan)
    }
  }
  if (!Number.isFinite(distance) || !Number.isFinite(scale) || distance <= 0 || scale <= 0) throw new Error('场景包围盒不可用')
  return { center, scale, distance }
}
