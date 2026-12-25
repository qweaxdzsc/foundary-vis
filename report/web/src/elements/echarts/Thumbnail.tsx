/** 图表库的轻量图标。只绘制示意几何，真实数据始终由画布内的 ECharts 渲染。 */
import type { Preset } from './options'

const blue = '#3187dc',
  orange = '#ef944c',
  teal = '#31aa99'
const colors = [blue, orange, teal]
/** 用形状区分统计语义，避免给每张缩略图创建独立图表实例。 */
export function Thumbnail({ kind }: { kind: Preset }) {
  const line = 'M3 24L13 11L23 18L36 5L46 12L57 4'
  const bars = [12, 21, 16, 24, 10, 17]
  const common = bars.map((h, i) => (
    <rect
      key={i}
      x={3 + i * 9.3}
      y={28 - h}
      width={kind === 'stacked' ? 7 : 6}
      height={h}
      rx={1.4}
      fill={kind === 'stacked' ? blue : colors[i % 2]}
    />
  ))
  const shapes: Record<Preset, React.ReactNode> = {
    line: <path d={line} />,
    area: <path d={line + 'V28H3Z'} fill={blue} fillOpacity=".18" />,
    step: <path d="M3 25H18V17H33V11H48V4H57" />,
    bar: <g stroke="none">{common}</g>,
    horizontal: (
      <g stroke="none">
        {[27, 49, 36, 20].map((v, i) => (
          <rect key={v} x="5" y={2 + i * 7} rx="1.5" width={v} height="5" fill={colors[i % 2]} />
        ))}
      </g>
    ),
    stacked: (
      <g stroke="none">
        {common}
        {bars.map((h, i) => (
          <rect key={i} x={3 + i * 9.3} y={28 - h} width={7} height={h * 0.48} rx={1} fill={orange} />
        ))}
      </g>
    ),
    stackedArea: (
      <>
        <path d={line + 'V28H3Z'} fill={blue} fillOpacity=".28" />
        <path d="M3 27L13 22L23 24L36 16L46 20L57 13V28H3Z" fill={orange} stroke={orange} fillOpacity=".65" />
      </>
    ),
    combo: (
      <>
        <g stroke="none" opacity=".75">
          {common}
        </g>
        <path d="M3 15L14 7L24 12L34 10L44 14L56 5" stroke={teal} />
      </>
    ),
    scatter: (
      <g stroke="none">
        {[
          [4, 23],
          [10, 18],
          [17, 21],
          [18, 9],
          [26, 15],
          [32, 7],
          [38, 13],
          [45, 8],
          [50, 11],
          [56, 4],
        ].map(([x, y], i) => (
          <circle key={x} cx={x} cy={y} r="2.5" fill={colors[i % 2]} />
        ))}
      </g>
    ),
    heatmap: (
      <g stroke="none">
        {Array.from({ length: 18 }, (_, i) => (
          <rect
            key={i}
            x={4 + (i % 6) * 9}
            y={2 + 9 * Math.floor(i / 6)}
            width="8"
            height="8"
            rx="1"
            fill={i % 5 === 2 ? orange : blue}
            opacity={0.3 + ((i * 7) % 11) / 16}
          />
        ))}
      </g>
    ),
    boxplot: (
      <>
        {[0, 1, 2].map((i) => (
          <g
            key={i}
            transform={'translate(' + (i * 17 + 12) + ' ' + (i === 1 ? -3 : 0) + ')'}
            stroke={colors[i]}
            strokeWidth="1.6"
          >
            <path d="M0 5V28M-4 5H4M-4 28H4" />
            <rect x="-6" y="10" width="12" height="13" fill={colors[i]} />
            <path d="M-5 16H5" stroke="white" />
          </g>
        ))}
      </>
    ),
    radar: (
      <>
        <path d="M30 2L46 11L40 27H20L14 11Z" opacity=".4" />
        <path d="M30 6L45 11L35 22L21 26L22 14Z" fill={blue} fillOpacity=".3" />
      </>
    ),
    parallel: (
      <>
        <path d="M5 3V27M22 3V27M39 3V27M56 3V27" opacity=".4" />
        <path d="M5 6L22 22L39 8L56 16" />
        <path d="M5 23L22 12L39 17L56 5" stroke={orange} />
      </>
    ),
    pie: (
      <>
        <circle cx="30" cy="15" r="13" fill={blue} stroke="none" />
        <path d="M30 15V2A13 13 0 0 1 43 15Z" fill={orange} stroke="none" />
      </>
    ),
    ring: (
      <>
        <circle cx="30" cy="15" r="11" strokeWidth="6" />
        <path d="M30 4A11 11 0 0 1 41 15" strokeWidth="6" stroke={orange} />
      </>
    ),
    treemap: (
      <g stroke="none">
        <rect x="7" y="2" width="22" height="26" fill={blue} />
        <rect x="31" y="2" width="22" height="15" fill={orange} />
        <rect x="31" y="19" width="22" height="9" fill={teal} />
      </g>
    ),
    sunburst: (
      <>
        <circle cx="30" cy="15" r="7" strokeWidth="5" />
        <circle cx="30" cy="15" r="13" strokeWidth="3" strokeDasharray="12 3" stroke={teal} />
      </>
    ),
    funnel: (
      <g stroke="none">
        <path d="M5 2H55L48 10H12Z" fill={blue} />
        <path d="M14 12H46L39 20H21Z" fill={orange} />
        <path d="M23 22H37L32 28H28Z" fill={teal} />
      </g>
    ),
    sankey: (
      <>
        <path d="M6 8C31 8 29 23 54 23" strokeWidth="8" opacity=".88" />
        <path d="M6 22C29 22 32 6 54 6" strokeWidth="5" stroke={orange} />
      </>
    ),
    tree: (
      <>
        <path d="M6 15H22V6H35M22 15V24H35M35 6H49M35 24H49" />
        {[
          [6, 15],
          [22, 6],
          [22, 24],
          [49, 6],
          [49, 24],
        ].map(([x, y]) => (
          <circle key={x + '-' + y} cx={x} cy={y} r="3.6" fill={x === 49 ? orange : blue} stroke="none" />
        ))}
      </>
    ),
  }
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 60 30"
      width="54"
      height="27"
      stroke={blue}
      strokeWidth="2.2"
      strokeLinecap="round"
      strokeLinejoin="round"
      fill="none"
    >
      {shapes[kind]}
    </svg>
  )
}
