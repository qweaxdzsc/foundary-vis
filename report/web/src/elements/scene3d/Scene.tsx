/** 冻结表面几何的vtk.js显示副本，只读报告快照，不重建VIS科学场景。 */
import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Space } from 'antd'
import vtkGenericRenderWindow from '@kitware/vtk.js/Rendering/Misc/GenericRenderWindow'
import vtkXMLPolyDataReader from '@kitware/vtk.js/IO/XML/XMLPolyDataReader'
import vtkActor from '@kitware/vtk.js/Rendering/Core/Actor'
import vtkMapper from '@kitware/vtk.js/Rendering/Core/Mapper'
import vtkColorTransferFunction from '@kitware/vtk.js/Rendering/Core/ColorTransferFunction'
import '@kitware/vtk.js/Rendering/Profiles/Geometry'
import type { Snapshot } from '../../api/client'
import type { ReaderSource } from '../../reader/ElementView'

interface SceneObject { id: string; name: string; file: string; visible?: boolean; opacity?: number; color?: [number, number, number]; array?: string; association?: 'points' | 'cells'; range?: [number, number] }
interface Camera { position: number[]; focal_point: number[]; view_up: number[]; parallel_projection?: boolean; parallel_scale?: number }
interface SceneManifest { schema: 1; objects: SceneObject[]; background?: [number, number, number]; camera?: Camera }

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
  current.current = { settings, onChange }
  useEffect(() => {
    const controller = new AbortController(), objects: { delete(): void }[] = []
    let window: ReturnType<typeof vtkGenericRenderWindow.newInstance> | null = null, observer: ResizeObserver | null = null, end: { unsubscribe(): void } | null = null
    setError(''); setReady(false)
    /** 读取清单中的VTP表面，任何缺失或超预算都拒绝显示半份场景。 */
    const load = async () => {
      const scene = snapshot.data.scene as SceneManifest
      if (scene?.schema !== 1 || !Array.isArray(scene.objects) || !scene.objects.length) throw new Error('三维快照清单不完整')
      window = vtkGenericRenderWindow.newInstance({ background: scene.background ?? [1, 1, 1] })
      window.setContainer(root.current!)
      const renderer = window.getRenderer(), render = window.getRenderWindow()
      let points = 0
      for (const item of scene.objects) {
        if (!((snapshot.data.files ?? []) as { name: string }[]).some(file => file.name === item.file)) throw new Error('几何文件不在快照成功清单中')
        const bytes = await meshBytes(source.file(snapshot.id, item.file), controller.signal)
        if (controller.signal.aborted) return
        const reader = vtkXMLPolyDataReader.newInstance(); objects.push(reader)
        reader.parseAsArrayBuffer(bytes)
        const poly = reader.getOutputData(0)
        points += poly.getNumberOfPoints()
        if (points > 5_000_000) throw new Error('此场景超过浏览器五百万表面点预算，请在VIS减少显示几何后重新输出')
        const mapper = vtkMapper.newInstance(); objects.push(mapper)
        mapper.setInputData(poly)
        if (item.array) {
          const attributes = item.association === 'cells' ? poly.getCellData() : poly.getPointData(), array = attributes.getArrayByName(item.array)
          if (!array) throw new Error('快照缺少指定的着色字段：' + item.array)
          const range = item.range ?? array.getRange()
          const colors = vtkColorTransferFunction.newInstance(); objects.push(colors)
          colors.addRGBPoint(range[0], .16, .28, .8); colors.addRGBPoint((range[0] + range[1]) / 2, .2, .85, .75); colors.addRGBPoint(range[1], .85, .16, .12)
          mapper.setLookupTable(colors); mapper.setColorByArrayName(item.array); mapper.setScalarVisibility(true); mapper.setScalarRange(range[0], range[1])
          if (item.association === 'cells') mapper.setScalarModeToUseCellFieldData(); else mapper.setScalarModeToUsePointFieldData()
        } else mapper.setScalarVisibility(false)
        const actor = vtkActor.newInstance(); objects.push(actor)
        actor.setMapper(mapper); actor.setVisibility(item.visible !== false)
        actor.getProperty().setOpacity(item.opacity ?? 1)
        if (item.color) actor.getProperty().setColor(...item.color)
        renderer.addActor(actor)
      }
      const camera = renderer.getActiveCamera(), view = (current.current.settings.camera ?? scene.camera) as Camera | undefined
      if (view) { camera.setPosition(...view.position as [number, number, number]); camera.setFocalPoint(...view.focal_point as [number, number, number]); camera.setViewUp(...view.view_up as [number, number, number]); camera.setParallelProjection(Boolean(view.parallel_projection)); if (view.parallel_scale) camera.setParallelScale(view.parallel_scale) } else renderer.resetCamera()
      renderer.resetCameraClippingRange(); window.resize(); render.render()
      /** 还原按钮也保存相机，撤销和重开能恢复相同科学视角。 */
      const publish = () => current.current.onChange?.({ ...current.current.settings, camera: { position: camera.getPosition(), focal_point: camera.getFocalPoint(), view_up: camera.getViewUp(), parallel_projection: camera.getParallelProjection(), parallel_scale: camera.getParallelScale() } })
      restore.current = view => { if (view) { camera.setPosition(...view.position as [number, number, number]); camera.setFocalPoint(...view.focal_point as [number, number, number]); camera.setViewUp(...view.view_up as [number, number, number]); camera.setParallelProjection(Boolean(view.parallel_projection)); if (view.parallel_scale) camera.setParallelScale(view.parallel_scale) } else renderer.resetCamera(); renderer.resetCameraClippingRange(); render.render() }
      reset.current = () => { restore.current(scene.camera); publish() }
      end = window.getInteractor().onEndAnimation(publish)
      observer = new ResizeObserver(() => { window?.resize(); render.render() }); observer.observe(root.current!)
      setReady(true)
    }
    void load().catch(error => { if (!controller.signal.aborted) setError(error.message) })
    return () => { reset.current = () => {}; restore.current = () => {}; controller.abort(); observer?.disconnect(); end?.unsubscribe(); objects.reverse().forEach(object => object.delete()); window?.delete() }
  }, [snapshot.id, source])
  useEffect(() => { if (ready) restore.current((settings.camera ?? (snapshot.data.scene as SceneManifest)?.camera) as Camera | undefined) }, [ready, JSON.stringify(settings.camera)])
  return <div className="report-scene" data-scene-ready={ready ? 'true' : undefined}>{error && <Alert type="error" title={error}/>}<div className="report-scene-viewport" ref={root}/><Space><Button size="small" onClick={() => reset.current()}>还原相机</Button><small>冻结表面几何 · 拖动旋转，滚轮缩放</small></Space></div>
}
