/** 曲线原始数据、平滑展示与CSV的纯计算，不依赖DOM。 */
export interface Point { key?: string; step: number; timestamp: number; value: number | null }
export interface Series { key: string; points: Point[]; unit?: string | null; color?: string }

/** 原始点与平滑展示分开，非有限或对数无效值只在显示层隐藏。 */
export function smoothValues(points: Point[], amount: number): (number | null)[] {
  let previous: number | null = null
  return points.map(point => {
    if (point.value === null || !Number.isFinite(point.value)) return null
    const current = previous === null ? point.value : amount * previous + (1 - amount) * point.value
    previous = current
    return current
  })
}

/** 相同step的所有采样都保留，用有序复合身份对齐多条线。 */
export function align(series: Series[], smooth: number, log: boolean) {
  const rows = series.flatMap((line, lineIndex) => line.points.map((point, index) => ({ point, lineIndex, index }))).sort((a, b) => a.point.step - b.point.step || a.point.timestamp - b.point.timestamp || a.lineIndex - b.lineIndex || a.index - b.index)
  const displayed = series.map(line => smoothValues(line.points, smooth))
  const data: (number | null)[][] = [rows.map(row => row.point.step), ...series.map(() => rows.map(() => null as number | null))]
  rows.forEach((row, index) => { const value = displayed[row.lineIndex][row.index]; data[row.lineIndex + 1][index] = value === null || log && value <= 0 ? null : value })
  return data
}

/** 安全计算当前对数刻度，避免极窄范围或非正范围触发库异常。 */
export function logTicks(min: number, max: number): number[] {
  if (!(min > 0 && max >= min)) return []
  const lower = Math.max(-300, Math.floor(Math.log10(min))), upper = Math.min(300, Math.ceil(Math.log10(max)))
  const values: number[] = []
  for (let exponent = lower; exponent <= upper; exponent += 1) for (const factor of [1, 2, 5]) { const value = factor * 10 ** exponent; if (value >= min && value <= max) values.push(value) }
  return values.length ? values : [min, max]
}

/** CSV始终导出原始值、step和timestamp，不导出平滑值或当前可见子集。 */
export function seriesCsv(series: Series[]): string {
  const escape = (value: unknown) => `"${String(value ?? '').replaceAll('"', '""')}"`
  return ['key,step,timestamp,value', ...series.flatMap(line => line.points.map(point => [escape(line.key), point.step, point.timestamp, point.value ?? ''].join(',')))].join('\r\n')
}
