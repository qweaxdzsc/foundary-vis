/** 三维容错，避免损坏的单个素材影响同页对照组。 */
import { expect, it } from 'vitest'
import { checkSurfaceHeader } from '../src/elements/scene3d/vtp'
const bytes = (s: string) => new TextEncoder().encode(s).buffer
it('支持带 XML 声明、注释和追加数据的表面文件', () => {
  expect(() => checkSurfaceHeader(bytes("<?xml version='1.0'?><!--example--><VTKFile type = 'PolyData' version='1.0'><AppendedData>"))).not.toThrow()
})
it.each(['<invalid/>', '', '<VTKFile type="ImageData">', '<!-- <VTKFile type="PolyData"> --><error/>'])('拒绝错误的表面文件头 %s', input => {
  expect(() => checkSurfaceHeader(bytes(input))).toThrow('VTP')
})
