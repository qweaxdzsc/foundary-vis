/** 页面位于 `<前缀>/workspace/` 时VIS服务根为 `<前缀>`；经Studio `/vis-backend/` 转发时仍指向VIS而不是Studio。 */
export function visBaseUrl(href:string){return new URL('..',href).pathname.replace(/\/+$/,'');}
