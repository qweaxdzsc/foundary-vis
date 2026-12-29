/** Foundry Reef Ant Design 主题配置与通用科学数值/时间格式化。 */
import { theme as antTheme, type ThemeConfig } from 'antd'

export const JOB_COLORS = ['#2a78d6', '#eb6834', '#1baf7a', '#8a5cd6', '#c2850c', '#c9478f', '#4c6b8a', '#7a8b1f'] as const

const palettes = {
  light: {
    page: '#f4f6f8', surface: '#ffffff', ink: '#0f1a1b', muted: '#515963',
    well: '#eef0f3', hoverBg: '#f2f4f7', line: '#dadee3', control: '#81858a', controlHover: '#71757a',
    primary: '#146b8c', hover: '#175a75', active: '#174d62', onPrimary: '#ffffff',
    selected: '#edf6f8', selectedHover: '#e2f0f3', selectedInk: '#175a75',
    selectedEdge: '#1c7f9d', selectedEdgeHover: '#146b8c',
    segmentedTrack: '#e8ecf0', segmentedThumb: '#ffffff', segmentedHover: 'rgba(15, 26, 27, 0.04)',
    danger: ['#b32322', '#f2e6e4', '#d99891'] as const,
    success: ['#007136', '#eaf2ec', '#489666'] as const,
    warning: ['#785300', '#f2efe9', '#9e8e4c'] as const,
    info: ['#355cd4', '#f0f6ff', '#b6cefa'] as const,
  },
  dark: {
    page: '#191919', surface: '#222222', ink: '#ececec', muted: '#9d9d9d',
    well: '#1c1c1c', hoverBg: '#272727', line: '#303030', control: '#7a7a7a', controlHover: '#8c8c8c',
    primary: '#6ecbd3', hover: '#9fe7e7', active: '#54b8c7', onPrimary: '#0f1a1b',
    selected: '#1b2a2e', selectedHover: '#203338', selectedInk: '#9fe7e7',
    selectedEdge: '#6ecbd3', selectedEdgeHover: '#9fe7e7',
    segmentedTrack: '#151515', segmentedThumb: '#282828', segmentedHover: 'rgba(255, 255, 255, 0.04)',
    danger: ['#d4746b', '#2a1b1b', '#583633'] as const,
    success: ['#5eae76', '#19241d', '#2e4a37'] as const,
    warning: ['#bda15a', '#262219', '#50462d'] as const,
    info: ['#6e8edc', '#1c1f2c', '#343f5b'] as const,
  },
}

const fontFamily = "'Inter Variable', 'Noto Sans SC Variable', ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif"

export function reefThemeConfig(isDark: boolean): ThemeConfig {
  const c = isDark ? palettes.dark : palettes.light
  const algorithm = isDark ? antTheme.darkAlgorithm : antTheme.defaultAlgorithm
  const colors = {
    colorBgLayout: c.page,
    colorBgContainer: c.surface,
    colorBgElevated: c.surface,
    colorText: c.ink,
    colorTextSecondary: c.muted,
    colorTextPlaceholder: c.muted,
    colorPrimary: c.primary,
    colorPrimaryBg: c.selected,
    colorPrimaryBgHover: c.selectedHover,
    colorPrimaryBorder: c.selectedEdge,
    colorPrimaryBorderHover: c.selectedEdgeHover,
    colorPrimaryHover: c.hover,
    colorPrimaryActive: c.active,
    colorPrimaryText: c.selectedInk,
    colorPrimaryTextHover: c.selectedInk,
    colorPrimaryTextActive: c.selectedInk,
    colorLink: c.selectedInk,
    colorLinkHover: c.selectedInk,
    colorLinkActive: c.selectedInk,
    colorBorder: c.line,
    colorBorderSecondary: c.line,
    colorError: c.danger[0],
    colorErrorText: c.danger[0],
    colorErrorBg: c.danger[1],
    colorErrorBorder: c.danger[2],
    colorSuccess: c.success[0],
    colorSuccessText: c.success[0],
    colorSuccessBg: c.success[1],
    colorSuccessBorder: c.success[2],
    colorWarning: c.warning[0],
    colorWarningText: c.warning[0],
    colorWarningBg: c.warning[1],
    colorWarningBorder: c.warning[2],
    colorInfo: c.info[0],
    colorInfoText: c.info[0],
    colorInfoBg: c.info[1],
    colorInfoBorder: c.info[2],
  }
  const control = {
    borderRadiusLG: 8,
    borderRadiusSM: 8,
    colorBorder: c.control,
    hoverBorderColor: c.controlHover,
    activeBorderColor: c.primary,
  }
  return {
    algorithm: [algorithm, (_seed, derived) => ({ ...derived!, ...colors })],
    token: {
      ...colors,
      colorBgBase: c.surface,
      colorTextBase: c.ink,
      colorTextTertiary: c.muted,
      colorTextLightSolid: c.onPrimary,
      colorFillAlter: c.well,
      controlItemBgHover: c.hoverBg,
      lineWidthFocus: 2,
      borderRadius: 8,
      borderRadiusLG: 12,
      borderRadiusSM: 6,
      borderRadiusXS: 6,
      fontFamily,
      fontSize: 14,
      fontSizeLG: 14,
      fontWeightStrong: 600,
      fontFamilyCode: 'var(--font-mono)',
      lineHeight: 1.5,
      controlHeight: 32,
      controlHeightLG: 40,
      controlHeightSM: 28,
    },
    components: {
      Alert: { containerBorderRadius: 8, defaultPadding: '8px 12px' },
      Menu: {
        itemBg: 'transparent',
        itemSelectedBg: c.selected,
        itemSelectedColor: c.selectedInk,
        itemColor: c.muted,
        itemHoverBg: c.hoverBg,
        itemHeight: 36,
        activeBarBorderWidth: 0,
      },
      Segmented: {
        trackBg: c.segmentedTrack,
        itemSelectedBg: c.segmentedThumb,
        itemSelectedColor: c.ink,
        itemColor: c.muted,
        itemHoverColor: c.ink,
        itemHoverBg: c.segmentedHover,
        trackPadding: 3,
      },
      Table: {
        headerBg: c.well,
        rowHoverBg: c.hoverBg,
      },
      Modal: { contentBg: c.surface, headerBg: c.surface, titleFontSize: 18, titleLineHeight: 28 / 18, borderRadiusLG: 12 },
      Button: {
        borderRadiusLG: 8, borderRadiusSM: 8, primaryColor: c.onPrimary,
        contentFontSizeSM: 13, paddingInline: 14, paddingInlineSM: 11, paddingInlineLG: 18,
        defaultHoverBg: c.hoverBg, defaultHoverBorderColor: c.controlHover, defaultHoverColor: c.ink,
        textHoverBg: c.hoverBg,
        primaryShadow: 'none', defaultShadow: 'none', dangerShadow: 'none',
        colorPrimary: c.primary, colorPrimaryHover: c.hover, colorPrimaryActive: c.active, colorPrimaryBorder: c.primary,
      },
      Input: {
        ...control,
        controlHeight: 38,
        controlHeightSM: 34,
        controlHeightLG: 44,
        paddingBlock: 7.5,
        paddingBlockSM: 5.5,
        paddingInline: 12,
        paddingInlineSM: 10,
        activeShadow: 'none',
        errorActiveShadow: 'none',
        warningActiveShadow: 'none',
      },
      InputNumber: {
        ...control,
        controlHeight: 38,
        controlHeightSM: 34,
        activeShadow: 'none',
      },
      Select: {
        ...control,
        controlHeight: 38,
        controlHeightSM: 34,
        activeOutlineColor: 'transparent',
        colorErrorOutline: 'transparent',
        colorWarningOutline: 'transparent',
        optionSelectedBg: c.selected,
        optionSelectedColor: c.selectedInk,
        controlItemBgActiveHover: c.selected,
      },
    },
  }
}

/** 紧凑时间格式：MM-DD HH:mm，与设计图对齐。 */
export function formatShortTime(value?: string | null): string {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return value
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

/** 人类可读中文用时：52 分、1 小时 12 分、45 秒。 */
export function formatDuration(seconds?: number | null): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return '—'
  const total = Math.max(0, Math.round(seconds))
  if (total < 60) return `${total} 秒`
  const mins = Math.round(total / 60)
  if (mins < 60) return `${mins} 分`
  const hours = Math.floor(mins / 60)
  const rem = mins % 60
  return rem ? `${hours} 小时 ${rem} 分` : `${hours} 小时`
}

/** 科学数值格式化：极小/极大数采用指数记法，其余保留 4 位有效数字。 */
export function formatSci(value?: number | null): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  if (value === 0) return '0'
  const abs = Math.abs(value)
  if (abs < 0.01 || abs >= 1e5) return value.toExponential(2)
  return String(Number(value.toPrecision(4)))
}

/** 归一化作业状态为中文标签与 Ant Tag 色彩。 */
export function normalizeJobStatus(status?: string | null): { kind: 'ok' | 'run' | 'fail' | 'other'; color: string; label: string } {
  const s = String(status ?? '').toLowerCase()
  if (['succeeded', 'completed', 'finished', 'ok', 'success'].includes(s)) return { kind: 'ok', color: 'success', label: '成功' }
  if (['running', 'queued', 'pending', 'starting', 'in_progress', 'run'].includes(s)) return { kind: 'run', color: 'processing', label: '运行中' }
  if (['failed', 'error', 'canceled', 'cancelled', 'fail'].includes(s)) return { kind: 'fail', color: 'error', label: s.includes('cancel') ? '已取消' : '失败' }
  return { kind: 'other', color: 'default', label: status || '未知' }
}

/** 提取作业简短版本标签（优先 version_id 或简短名称）。 */
export function shortVersion(job: { version_id?: string | null; version_name?: string | null }): string {
  return job.version_id || job.version_name || ''
}

/** 报告内作业显示标签：v1 · 初始参数 或 v1 · run_xxx。 */
export function formatJobTag(job: { version_id?: string | null; version_name?: string | null; display_name?: string | null; run_id?: string | null }): string {
  const ver = shortVersion(job)
  const name = job.display_name?.trim() || job.run_id || ''
  return ver && name ? `${ver} · ${name}` : ver || name
}
