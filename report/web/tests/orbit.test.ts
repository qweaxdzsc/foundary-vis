/** 三维导出按几何、相机和画幅约束取景，不依赖机器上的 WebGL。 */
import { describe, expect, it } from 'vitest'
import { fitOrbit } from '../src/elements/scene3d/orbit'

describe('冻结场景的相机转动', () => {
  it('同时计算横向与纵向画幅内的完整包围盒', () => {
    const bounds = [-2, 2, -1, 1, -0.5, 0.5]
    const wide = fitOrbit(bounds, [[0, 0, 1]], [0, 1, 0], 2, 0.5)
    expect(wide.center).toEqual([0, 0, 0])
    expect(wide.scale).toBeCloseTo(1.07)
    expect(wide.distance).toBeCloseTo(2.64)
    const narrow = fitOrbit(bounds, [[0, 0, 1]], [0, 1, 0], 0.5, 0.5)
    expect(narrow.scale).toBeCloseTo(4.28)
    expect(narrow.distance).toBeCloseTo(9.06)
  })

  it('整段固定取景覆盖最不利的转角，不随帧改变缩放', () => {
    const result = fitOrbit([2, 6, 3, 5, 7, 15], [[0, 0, 1], [1, 0, 0]], [0, 1, 0], 1, 1)
    expect(result.center).toEqual([4, 4, 11])
    expect(result.scale).toBeCloseTo(4.28)
    expect(result.distance).toBeCloseTo(6.28)
  })

  it('退化场景停止生成短片', () => {
    expect(() => fitOrbit([0, 0, 0, 0, 0, 0], [[0, 0, 1]], [0, 1, 0], 1, 1)).toThrow()
    expect(() => fitOrbit([-1, 1, 0, 0, 0, 0], [[0, 1, 0]], [0, 1, 0], 1, 1)).toThrow()
  })
})
