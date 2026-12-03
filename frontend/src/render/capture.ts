/** 明确由渲染适配器交付的录制源，不猜测页面最大的canvas或宿主DOM。 */
export interface CaptureSource {canvas:HTMLCanvasElement;image:()=>HTMLImageElement|null;requestFrame?:()=>void}
