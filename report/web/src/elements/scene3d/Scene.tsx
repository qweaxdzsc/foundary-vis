/** 冻结表面几何的vtk.js显示副本，只读报告快照，不重建VIS科学场景。 */
import { useEffect, useRef, useState } from 'react'
import { Alert, Button } from 'antd'
import vtkGenericRenderWindow from '@kitware/vtk.js/Rendering/Misc/GenericRenderWindow'
import vtkXMLPolyDataReader from '@kitware/vtk.js/IO/XML/XMLPolyDataReader'
import vtkActor from '@kitware/vtk.js/Rendering/Core/Actor'
import vtkMapper from '@kitware/vtk.js/Rendering/Core/Mapper'
import vtkColorTransferFunction from '@kitware/vtk.js/Rendering/Core/ColorTransferFunction'
import '@kitware/vtk.js/Rendering/Profiles/Geometry'
import { fitOrbit } from './orbit'
import { checkSurfaceHeader } from './vtp'
import type { Snapshot } from '../../api/client'
import type { ReaderSource } from '../../reader/ElementView'

interface SceneObject { id: string; name: string; file: string; visible?: boolean; opacity?: number; color?: [number, number, number]; array?: string; field_label?: string; palette?: [number, number, number][]; association?: 'points' | 'cells'; range?: [number, number] }
interface Camera { position: number[]; focal_point: number[]; view_up: number[]; parallel_projection?: boolean; parallel_scale?: number }
interface SceneManifest { schema: 1; objects: SceneObject[]; background?: [number, number, number]; camera?: Camera }

type Field = { label: string; palette: [number, number, number][]; key: string; name: string; low: number; high: number; cells: boolean }
/** 导出机专用。同步抓取一帧，不能修改读者的交互状态或持久化相机。 */
type OfflineHost = HTMLDivElement & { exportView?: (angle: number, fit: boolean) => string }
type Angle = '正视' | '俯视' | '右视' | '等轴'
/** 将场景浮点背景色转换为浏览器颜色输入。 */
function backgroundOf(snapshot: Snapshot, settings: Record<string, unknown>) {
  if (typeof settings.background === 'string' && /^#[0-9a-f]{6}$/i.test(settings.background)) return settings.background
  return '#' + ((snapshot.data.scene as SceneManifest)?.background ?? [1, 1, 1]).map(v => Math.round(v * 255).toString(16).padStart(2, '0')).join('')
}

/** data URL直接解码，离线文件在connect-src none下也无需发起fetch。 */
async function meshBytes(url: string, signal: AbortSignal): Promise<ArrayBuffer> {
  if (url.startsWith('data:')) { const binary = atob(url.slice(url.indexOf(',') + 1)); return Uint8Array.from(binary, char => char.charCodeAt(0)).buffer }
  const response = await fetch(url, { signal, credentials: 'same-origin' })
  if (!response.ok) throw new Error('三维快照文件不可读取')
  return response.arrayBuffer()
}

/** 几何仅在使用三维元素时加载；每个GPU对象及观察器都有明确释放。 */
export function Scene({ snapshot, source, settings, onChange }: { snapshot: Snapshot; source: ReaderSource; settings: Record<string, unknown>; onChange?: (value: Record<string, unknown>) => void }) {
  const root = useRef<HTMLDivElement>(null), [error, setError] = useState(''), [ready, setReady] = useState(false)
  const current = useRef({ settings, onChange }), reset = useRef<() => void>(() => {}), restore = useRef<(view?: Camera) => void>(() => {})
  const [background, setBackground] = useState(() => backgroundOf(snapshot, settings))
  const [fields, setFields] = useState<Field[]>([])
  const [selected, setSelected] = useState<Field>()
  const applyColor = useRef<(hex: string) => void>(() => {})
  const applyField = useRef<(key: string) => void>(() => {})
  const setAngle = useRef<(name: Angle) => void>(() => {})
  current.current = { settings, onChange }
  useEffect(() => {
    const controller = new AbortController(), objects: { delete(): void }[] = []
    let window: ReturnType<typeof vtkGenericRenderWindow.newInstance> | null = null, observer: ResizeObserver | null = null, end: { unsubscribe(): void } | null = null
    const host = root.current as OfflineHost
    setError(''); setReady(false)
    /** 读取清单中的VTP表面，任何缺失或超预算都拒绝显示半份场景。 */
    const load = async () => {
      const scene = snapshot.data.scene as SceneManifest
      if (scene?.schema !== 1 || !Array.isArray(scene.objects) || !scene.objects.length) throw new Error('三维快照清单不完整')
      window = vtkGenericRenderWindow.newInstance({ background: scene.background ?? [1, 1, 1] })
      window.setContainer(root.current!)
      const renderer = window.getRenderer(), render = window.getRenderWindow()
      applyColor.current = hex => {
        renderer.setBackground([1, 3, 5].map(offset => parseInt(hex.slice(offset, offset + 2), 16) / 255))
        render.render()
      }
      const options: Field[] = []
      const paint: ((key: string) => void)[] = []
      let points = 0
      for (const item of scene.objects) {
        if (!((snapshot.data.files ?? []) as { name: string }[]).some(file => file.name === item.file)) throw new Error('几何文件不在快照成功清单中')
        const bytes = await meshBytes(source.file(snapshot.id, item.file), controller.signal)
        if (controller.signal.aborted) return
        checkSurfaceHeader(bytes)
        const reader = vtkXMLPolyDataReader.newInstance(); objects.push(reader)
        reader.parseAsArrayBuffer(bytes)
        const poly = reader.getOutputData(0)
        if (!poly?.getNumberOfPoints()) throw new Error("三维快照缺少可显示的几何点，请替换该素材")
        points += poly.getNumberOfPoints()
        if (points > 5_000_000) throw new Error('此场景超过浏览器五百万表面点预算，请在VIS减少显示几何后重新输出')
        const mapper = vtkMapper.newInstance(); objects.push(mapper)
        mapper.setInputData(poly)
        // 仅用真实表面数组及其数值范围。点数据与单元数据同名时仍能独立选择。
        const available: Field[] = []
        for (const cells of [false, true]) {
          const attributes = cells ? poly.getCellData() : poly.getPointData()
          for (const array of attributes.getArrays()) {
            const name = array.getName()
            if (!name || name.startsWith('vtk') || (array.getNumberOfComponents() !== 1 && name !== item.array)) continue
            const [low, high] = item.array === name && item.range && cells === (item.association === 'cells')
              ? item.range : array.getRange(array.getNumberOfComponents() === 1 ? 0 : -1)
            if (!Number.isFinite(low) || !Number.isFinite(high)) continue
            if (name === '__vis_scalar' && item.array !== name) continue
            const label = name === item.array ? item.field_label ?? name : name
            const palette: Field['palette'] = item.palette ?? [[.267, .005, .329], [.23, .322, .546], [.128, .567, .551], [.369, .789, .383], [.993, .906, .144]]
            available.push({ label, palette, name, key: (cells ? 'cells:' : 'points:') + name, cells, low, high })
          }
        }
        if (item.array && !available.some(f => f.name === item.array)) throw new Error('快照缺少指定的着色字段：' + item.array)
        if (scene.objects.length === 1) options.push(...available)
        const colors = vtkColorTransferFunction.newInstance(); objects.push(colors)
        paint.push(key => {
          const f = available.find(field => field.key === key)
          if (!f) { mapper.setScalarVisibility(false); return }
          const { low, high } = f
          const upper = low === high ? low + Math.max(1, Math.abs(low)) * 1e-6 : high
          colors.removeAllPoints()
          f.palette.forEach((rgb, index) => colors.addRGBPoint(low + (upper - low) * index / (f.palette.length - 1), ...rgb))
          mapper.setLookupTable(colors); mapper.setColorByArrayName(f.name); mapper.setScalarVisibility(true); mapper.setScalarRange(low, upper)
          if (f.cells) mapper.setScalarModeToUseCellFieldData(); else mapper.setScalarModeToUsePointFieldData()
        })
        if (scene.objects.length > 1) paint[paint.length - 1]((item.association ?? 'points') + ':' + item.array)
        const actor = vtkActor.newInstance(); objects.push(actor)
        actor.setMapper(mapper); if (available.length) actor.getProperty().setLighting(false); actor.setVisibility(item.visible !== false)
        actor.getProperty().setOpacity(item.opacity ?? 1)
        if (item.color) actor.getProperty().setColor(...item.color)
        renderer.addActor(actor)
      }
      setFields(options)
      applyField.current = key => {
        if (scene.objects.length !== 1) return
        const first = scene.objects[0]
        const field = key === 'solid' ? undefined : options.find(f => f.key === key)
          ?? options.find(f => f.name === first.array && f.cells === (first.association === 'cells'))
          ?? options.find(f => f.name === 'pressure') ?? options[0]
        paint[0](field?.key ?? 'solid')
        setSelected(field)
        render.render()
      }
      const camera = renderer.getActiveCamera(), view = (current.current.settings.camera ?? scene.camera) as Camera | undefined
      if (view) { camera.setPosition(...view.position as [number, number, number]); camera.setFocalPoint(...view.focal_point as [number, number, number]); camera.setViewUp(...view.view_up as [number, number, number]); camera.setParallelProjection(Boolean(view.parallel_projection)); if (view.parallel_scale) camera.setParallelScale(view.parallel_scale) } else renderer.resetCamera()
      renderer.resetCameraClippingRange(); window.resize(); render.render()
      /** 还原按钮也保存相机，撤销和重开能恢复相同科学视角。 */
      const publish = () => current.current.onChange?.({ ...current.current.settings, camera: { position: camera.getPosition(), focal_point: camera.getFocalPoint(), view_up: camera.getViewUp(), parallel_projection: camera.getParallelProjection(), parallel_scale: camera.getParallelScale() } })
      restore.current = view => { if (view) { camera.setPosition(...view.position as [number, number, number]); camera.setFocalPoint(...view.focal_point as [number, number, number]); camera.setViewUp(...view.view_up as [number, number, number]); camera.setParallelProjection(Boolean(view.parallel_projection)); if (view.parallel_scale) camera.setParallelScale(view.parallel_scale) } else renderer.resetCamera(); renderer.resetCameraClippingRange(); render.render() }
      const initial = { position: [...camera.getPosition()], focal_point: [...camera.getFocalPoint()], view_up: [...camera.getViewUp()], parallel_projection: camera.getParallelProjection(), parallel_scale: camera.getParallelScale() }
      reset.current = () => { restore.current(scene.camera ?? initial); publish() }
      setAngle.current = name => {
        const [x, y, z] = camera.getFocalPoint()
        const [dx, dy, dz] = { 正视: [0, -1, 0], 俯视: [0, 0, 1], 右视: [1, 0, 0], 等轴: [1, -1, 1] }[name]
        camera.setPosition(x + dx, y + dy, z + dz)
        if (name === '俯视') camera.setViewUp(0, 1, 0)
        else camera.setViewUp(0, 0, 1)
        camera.orthogonalizeViewUp()
        renderer.resetCamera(); renderer.resetCameraClippingRange(); render.render(); publish()
      }
      // 仅冻结阅读器所在的导出浏览器启用。逐帧使用真实相机，避免把二维截图扭曲成旋转。
      if (host.closest('.report-offline') && '__REPORT_EXPORT__' in globalThis) {
        let framing: ReturnType<typeof fitOrbit> | undefined
        host.exportView = (angle, fit) => {
          if (!Number.isFinite(angle) || Math.abs(angle) > 180) throw new Error('导出相机角度无效')
          const position = [...camera.getPosition()] as [number, number, number]
          const up = [...camera.getViewUp()] as [number, number, number]
          const focus = [...camera.getFocalPoint()] as [number, number, number]
          const scale = camera.getParallelScale()
          try {
            if (fit && !framing) {
              const aspect = host.clientWidth / host.clientHeight
              const tangent = Math.tan(camera.getViewAngle() * Math.PI / 360) / (camera.getUseHorizontalViewAngle() ? aspect : 1)
              const directions = Array.from({ length: 17 }, (_, i) => {
                camera.setPosition(...position)
                camera.azimuth(i * 4 - 32)
                return [...camera.getViewPlaneNormal()] as [number, number, number]
              })
              framing = fitOrbit(renderer.computeVisiblePropBounds(), directions, up, aspect, tangent)
              camera.setPosition(...position)
            }
            camera.azimuth(angle)
            if (fit && framing) {
              const n = [...camera.getViewPlaneNormal()]
              const { center, distance } = framing
              camera.setFocalPoint(...center)
              camera.setPosition(center[0] + distance * n[0], center[1] + distance * n[1], center[2] + distance * n[2])
              camera.setParallelScale(framing.scale)
            }
            renderer.resetCameraClippingRange()
            render.render()
            const canvas = host.querySelector('canvas')
            if (!canvas?.width || !canvas.height || canvas.width * canvas.height > 12000000) throw new Error('画布不能安全读取')
            return canvas.toDataURL('image/png')
          } finally {
            camera.setPosition(...position)
            camera.setFocalPoint(...focus)
            camera.setParallelScale(scale)
            camera.setViewUp(...up)
            renderer.resetCameraClippingRange()
            if (angle === 0) render.render()
          }
        }
      }
      end = window.getInteractor().onEndAnimation(publish)
      observer = new ResizeObserver(() => { window?.resize(); render.render() }); observer.observe(root.current!)
      setReady(true)
    }
    void load().catch(error => { if (!controller.signal.aborted) setError(error.message) })
    return () => { delete host.exportView; applyColor.current = () => {}; applyField.current = () => {}; setAngle.current = () => {}; reset.current = () => {}; restore.current = () => {}; controller.abort(); observer?.disconnect(); end?.unsubscribe(); objects.reverse().forEach(object => object.delete()); window?.delete() }
  }, [snapshot.id, source])
  useEffect(() => { if (ready) restore.current((settings.camera ?? (snapshot.data.scene as SceneManifest)?.camera) as Camera | undefined) }, [ready, JSON.stringify(settings.camera)])
  useEffect(() => { setBackground(backgroundOf(snapshot, settings)) }, [snapshot.id, settings.background])
  useEffect(() => { if (ready) applyColor.current(background) }, [ready, background])
  useEffect(() => { if (ready) applyField.current(String(settings.field ?? '')) }, [ready, settings.field])
  return <div className="report-scene" data-scene-ready={ready ? 'true' : undefined}>
    {error && <Alert type="error" title={error}/>}
    <div className="report-scene-viewport" style={error ? { display: "none" } : undefined}><div ref={root}/>
      {ready && selected && <div className="report-scene-legend">
        <strong>{selected.label}</strong>
        <i style={{ background: 'linear-gradient(to right,' + selected.palette.map(rgb => 'rgb(' + rgb.map(v => Math.round(v * 255)).join(',') + ')').join(',') + ')' }} />
        <span>{Number(selected.low.toPrecision(5))}</span><span>{Number(selected.high.toPrecision(5))}</span>
      </div>}
    </div>
    {ready && <div className="report-scene-controls">
      {fields.length > 0 && <select aria-label="着色字段" value={selected?.key ?? 'solid'} onChange={event => {
        const field = event.target.value
        applyField.current(field); onChange?.({ ...settings, field })
      }}>
        <option value="solid">纯色</option>
        {fields.map(f => <option key={f.key} value={f.key}>{f.label} · {f.cells ? '单元' : '点'}</option>)}
      </select>}
      <input type="color" aria-label="画布背景色" title="画布背景色" value={background} onChange={event => {
        setBackground(event.target.value); onChange?.({ ...settings, background: event.target.value })
      }}/>
      {(['正视', '俯视', '右视', '等轴'] as const).map(name => <Button key={name} size="small" onClick={() => setAngle.current(name)}>{name}</Button>)}
      <Button size="small" onClick={() => reset.current()}>还原相机</Button>
    </div>}
  </div>
}
