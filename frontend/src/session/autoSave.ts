/** 四重混合自动保存前端控制器：关键点 0s 落盘 + 2s 防抖 / 15s maxWait + 30s 周期兜底 + 切页/退出 keepalive 强刷。 */

export type AutoSaveCategory = 'readonly' | 'milestone' | 'debounced';

export interface AutoSaveStatus {
 state: 'idle' | 'dirty' | 'saving' | 'saved' | 'error';
 dirty: boolean;
 lastSavedRevision: number;
 lastSavedAt: number | null;
 lastError: string;
}

export interface AutoSaveOptions {
 onSave: (reason: string, opts?: { keepalive?: boolean }) => Promise<{ workspace_revision?: number } | void>;
 onStatusChange?: (status: AutoSaveStatus) => void;
 enabled?: () => boolean;
 debounceMs?: number;
 maxWaitMs?: number;
 periodicMs?: number;
}

export const AUTOSAVE_DEBOUNCE_MS = 2000;
export const AUTOSAVE_MAX_WAIT_MS = 15000;
export const AUTOSAVE_PERIODIC_MS = 30000;

const READONLY_OPS = new Set([
 'snapshot', 'object_defaults', 'field_info', 'scene_pick', 'chart_data',
 'probe', 'temporal', 'entity', 'pick', 'delete_preview', 'request_status',
 'plot_over_line', 'camera', 'live_camera', 'presentation_update',
 'visibility', 'playback', 'preview_update', 'preview_clear', 'plane_drag',
]);

const MILESTONE_OPS = new Set([
 'object_create', 'object_update', 'object_delete', 'object_rename',
 'object_copy', 'probe_create', 'probe_update', 'source_remove',
 'append_sources', 'view_create', 'view_close', 'apply',
]);

/** 与后端 visSession/autoSave.py 保持一致的操作三分类：视口探索免锁、结构变更 0s 立即落盘、参数微调走防抖。 */
export function classifyFrontendOperation(operation: string | undefined): AutoSaveCategory {
 if (!operation || READONLY_OPS.has(operation)) return 'readonly';
 if (MILESTONE_OPS.has(operation)) return 'milestone';
 return 'debounced';
}

/** 单飞四重自动保存引擎：确保连续滑块微调不打爆 OSS，且切页、关闭或 30s 周期内绝不丢改动。 */
export class AutoSaveController {
 private debounceTimer: ReturnType<typeof setTimeout> | undefined;
 private maxWaitTimer: ReturnType<typeof setTimeout> | undefined;
 private periodicTimer: ReturnType<typeof setInterval> | undefined;
 private inFlight = false;
 private dirtyWhileInFlight = false;
 private disposed = false;
 private status: AutoSaveStatus = {
  state: 'idle',
  dirty: false,
  lastSavedRevision: 0,
  lastSavedAt: null,
  lastError: '',
 };

 private readonly debounceMs: number;
 private readonly maxWaitMs: number;
 private readonly periodicMs: number;
 private readonly enabled: () => boolean;
 private readonly onSave: AutoSaveOptions['onSave'];
 private readonly onStatusChange?: AutoSaveOptions['onStatusChange'];

 constructor(options: AutoSaveOptions) {
  this.onSave = options.onSave;
  this.onStatusChange = options.onStatusChange;
  this.enabled = options.enabled ?? (() => true);
  this.debounceMs = options.debounceMs ?? AUTOSAVE_DEBOUNCE_MS;
  this.maxWaitMs = options.maxWaitMs ?? AUTOSAVE_MAX_WAIT_MS;
  this.periodicMs = options.periodicMs ?? AUTOSAVE_PERIODIC_MS;
 }

 private emit(patch: Partial<AutoSaveStatus>) {
  this.status = { ...this.status, ...patch };
  this.onStatusChange?.(this.status);
 }

 getStatus(): AutoSaveStatus {
  return this.status;
 }

 isDirty(): boolean {
  return this.status.dirty;
 }

 private clearDebounceAndMaxWait() {
  if (this.debounceTimer !== undefined) {
   clearTimeout(this.debounceTimer);
   this.debounceTimer = undefined;
  }
  if (this.maxWaitTimer !== undefined) {
   clearTimeout(this.maxWaitTimer);
   this.maxWaitTimer = undefined;
  }
 }

 private ensurePeriodic() {
  if (this.periodicTimer !== undefined || this.disposed) return;
  this.periodicTimer = setInterval(() => {
   if (this.disposed) return;
   if (this.status.dirty && this.enabled()) {
    void this.flush('periodic');
   }
  }, this.periodicMs);
 }

 /** 连续高频微调后标脏：重置 2s 防抖，并在未启动时开启 15s maxWait 上限与 30s 周期巡检。 */
 markDirty() {
  if (this.disposed || !this.enabled()) return;
  if (this.inFlight) {
   this.dirtyWhileInFlight = true;
  }
  this.emit({ state: this.inFlight ? 'saving' : 'dirty', dirty: true, lastError: '' });
  if (this.debounceTimer !== undefined) clearTimeout(this.debounceTimer);
  this.debounceTimer = setTimeout(() => {
   this.debounceTimer = undefined;
   void this.flush('debounce');
  }, this.debounceMs);
  if (this.maxWaitTimer === undefined) {
   this.maxWaitTimer = setTimeout(() => {
    this.maxWaitTimer = undefined;
    void this.flush('max_wait');
   }, this.maxWaitMs);
  }
  this.ensurePeriodic();
 }

 /** 后端关键节点 0s 落盘或外部显式保存成功后清除脏标记并更新修订号。 */
 markSaved(revision?: number) {
  if (this.disposed) return;
  this.clearDebounceAndMaxWait();
  this.dirtyWhileInFlight = false;
  const nextRev = typeof revision === 'number' && revision > 0
   ? Math.max(this.status.lastSavedRevision, revision)
   : this.status.lastSavedRevision;
  this.emit({
   state: nextRev > 0 ? 'saved' : 'idle',
   dirty: false,
   lastSavedRevision: nextRev,
   lastSavedAt: Date.now(),
   lastError: '',
  });
 }

 /** 立即将未落盘变动刷盘 OSS（支持单飞合并与卸载阶段 keepalive 直发）。 */
 async flush(reason: string, opts?: { keepalive?: boolean }): Promise<void> {
  if (this.disposed || !this.status.dirty || !this.enabled()) return;
  if (this.inFlight && !opts?.keepalive) {
   this.dirtyWhileInFlight = true;
   return;
  }
  this.clearDebounceAndMaxWait();
  this.inFlight = true;
  this.dirtyWhileInFlight = false;
  this.emit({ state: 'saving', lastError: '' });
  try {
   const result = await this.onSave(reason, opts);
   if (this.disposed) return;
   const savedRev = typeof result?.workspace_revision === 'number' && result.workspace_revision > 0
    ? Math.max(this.status.lastSavedRevision, result.workspace_revision)
    : this.status.lastSavedRevision;
   if (this.dirtyWhileInFlight) {
    this.dirtyWhileInFlight = false;
    this.inFlight = false;
    this.emit({ state: 'dirty', dirty: true, lastSavedRevision: savedRev, lastSavedAt: Date.now(), lastError: '' });
    this.markDirty();
    return;
   }
   this.emit({ state: 'saved', dirty: false, lastSavedRevision: savedRev, lastSavedAt: Date.now(), lastError: '' });
  } catch (exc) {
   if (this.disposed) return;
   const status = (exc as { status?: number })?.status;
   const msg = (exc as Error)?.message || '自动保存失败';
   // 锁已被接管/过期（423）或无写权限（403）时不再死循环重试
   if (status === 423 || status === 403) {
    this.clearDebounceAndMaxWait();
    this.dirtyWhileInFlight = false;
    this.emit({ state: 'idle', dirty: false, lastError: '' });
   } else {
    this.emit({ state: 'error', dirty: true, lastError: msg });
   }
  } finally {
   this.inFlight = false;
  }
 }

 reset(revision = 0) {
  this.clearDebounceAndMaxWait();
  if (this.periodicTimer !== undefined) {
   clearInterval(this.periodicTimer);
   this.periodicTimer = undefined;
  }
  this.inFlight = false;
  this.dirtyWhileInFlight = false;
  this.emit({
   state: revision > 0 ? 'saved' : 'idle',
   dirty: false,
   lastSavedRevision: revision,
   lastSavedAt: revision > 0 ? Date.now() : null,
   lastError: '',
  });
 }

 dispose() {
  this.disposed = true;
  this.clearDebounceAndMaxWait();
  if (this.periodicTimer !== undefined) {
   clearInterval(this.periodicTimer);
   this.periodicTimer = undefined;
  }
 }
}
