/** 在 vtk.js 分配几何之前检查文件头，避免错误页或其他 VTK 类型被当作表面。 */
export function checkSurfaceHeader(bytes: ArrayBuffer) {
  const header = new TextDecoder().decode(new Uint8Array(bytes, 0, Math.min(65536, bytes.byteLength)))
  const root = header.replace(/<!--[\s\S]*?-->/g, '').match(/^\s*(?:<\?[^>]*>\s*)*<VTKFile\b([^>]*)>/)
  if (!root || !/\stype\s*=\s*(['"])PolyData\1(?:\s|$)/.test(root[1])) {
    throw new Error('三维快照不是有效的 VTP 表面，请检查来源或替换该素材')
  }
}
