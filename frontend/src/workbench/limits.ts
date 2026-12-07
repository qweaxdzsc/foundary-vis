/** 单个可视化会话的资产上限与批量加载节流配置；后端 /api/formats 返回 limits 时以服务端为准。 */
export interface SessionAssetLimits {
  /** 单个会话连接允许加载的最大可视化资产数（三维来源 + 数据资产）。 */
  maxSessionAssets: number;
  /** 批量导入数据文件时默认自动打开的窗口上限；其余加入左侧资产栏按需点击显示。 */
  autoOpenDataWindows: number;
  /** 批量顺序加载每项之间的间隔（毫秒），防止一次性并发渲染造成浏览器卡死或崩溃。 */
  sequentialLoadDelayMs: number;
}

export const DEFAULT_SESSION_ASSET_LIMITS: SessionAssetLimits = {
  maxSessionAssets: 20,
  autoOpenDataWindows: 4,
  sequentialLoadDelayMs: 60,
};

export function parseSessionLimits(value: unknown, base: SessionAssetLimits = DEFAULT_SESSION_ASSET_LIMITS): SessionAssetLimits {
  const raw = (value as { limits?: { max_session_assets?: unknown; auto_open_windows?: unknown } } | null)?.limits;
  const maxSessionAssets = typeof raw?.max_session_assets === 'number' && Number.isInteger(raw.max_session_assets) && raw.max_session_assets > 0
    ? raw.max_session_assets : base.maxSessionAssets;
  const autoOpenDataWindows = typeof raw?.auto_open_windows === 'number' && Number.isInteger(raw.auto_open_windows) && raw.auto_open_windows > 0
    ? raw.auto_open_windows : base.autoOpenDataWindows;
  return { ...base, maxSessionAssets, autoOpenDataWindows };
}
