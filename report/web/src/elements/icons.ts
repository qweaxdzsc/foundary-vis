/** 元素图标映射：与设计稿中左侧元素列表图标 1:1 对齐。 */
import {
  BookOpenText, Box, ChartLine, CircleAlert, CodeXml, FileDiff, Film, Gauge,
  GitCompareArrows, Heading, Image, ImageUp, Info, ListTree, Network, Server,
  SeparatorHorizontal, SlidersHorizontal, SquareChartGantt, Table2, TableOfContents,
  Type, Workflow, type LucideIcon,
} from 'lucide-react'

const ICONS: Record<string, LucideIcon> = {
  echarts: ChartLine,
  'job-info': Info,
  'key-metrics': Gauge,
  steps: SquareChartGantt,
  environment: Server,
  'workflow-canvas': Workflow,
  parameters: SlidersHorizontal,
  yaml: CodeXml,
  'metric-curve': ChartLine,
  image: Image,
  table: Table2,
  visualization: Box,
  scene3d: Box,
  video: Film,
  'workflow-diff': Network,
  'change-list': ListTree,
  'yaml-diff': GitCompareArrows,
  'parameter-diff': FileDiff,
  'curve-overlay': ChartLine,
  'metric-comparison': Table2,
  heading: Heading,
  text: Type,
  conclusion: CircleAlert,
  cover: BookOpenText,
  toc: TableOfContents,
  'page-break': SeparatorHorizontal,
  'upload-image': ImageUp,
  'upload-video': Film,
}

export function elementIcon(type: string): LucideIcon {
  return ICONS[type] ?? Info
}
