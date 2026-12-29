/** 仅在冻结的 Studio iframe 中执行。读出实际排版，以标准 SVG 记录可见的矢量图元。 */
async () => {
  await document.fonts.ready
  const layer = document.querySelector('.gedit-flow-render-layer')
  const cards = [...document.querySelectorAll('.gedit-flow-activity-node .wf-card[data-node-id]')]
  if (!layer || !cards.length) return null
  // 坐标均来自同一帧，逆变换消除设备像素比、相机平移和适应窗口的缩放。
  const origin = layer.getBoundingClientRect()
  const z = new DOMMatrix(getComputedStyle(layer).transform).a
  if (!(z > 0)) return null
  const num = v => Math.round(v * 100) / 100
  const box = r => ({x:num((r.left-origin.left)/z), y:num((r.top-origin.top)/z),
                      width:num(r.width/z), height:num(r.height/z)})
  const rect = e => box(e.getBoundingClientRect())
  const ns = 'http://www.w3.org/2000/svg'
  // 只构建已知图元。忽略脚本、事件、href、CSS url、外部字体和不可见的命中区域。
  const make = (tag, attrs) => {
    const el = document.createElementNS(ns, tag)
    for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value)
    return el
  }
  const pen = document.createElement('canvas').getContext('2d', {willReadFrequently:true})
  const colors = new Map()
  // Office 不识别 Studio 主题中的 OKLCH，使用浏览器实际颜色空间转换到 sRGB。
  function color(value) {
    if (!value || value === 'none' || !CSS.supports('color', value)) return 'none'
    if (!colors.has(value)) {
      pen.clearRect(0,0,1,1)
      pen.fillStyle = value
      pen.fillRect(0,0,1,1)
      const [r,g,b,a] = pen.getImageData(0,0,1,1).data
      colors.set(value, a ? '#' + [r,g,b].map(v=>Math.round(255-(255-v)*a/255).toString(16).padStart(2,'0')).join('') : 'none')
    }
    return colors.get(value)
  }
  // 直接沿用 Studio 的贝塞尔曲线、箭头、图标路径及其变换矩阵。
  function primitive(e) {
    const m = e.getScreenCTM(), s = getComputedStyle(e)
    if (!m || s.display === 'none' || s.visibility !== 'visible') return null
    const t = [m.a/z,m.b/z,m.c/z,m.d/z,(m.e-origin.left)/z,(m.f-origin.top)/z]
    const attrs = {transform:'matrix('+t.map(v=>Number(v.toFixed(5))).join(' ')+')',
      fill:color(s.fill),stroke:color(s.stroke),'stroke-width':parseFloat(s.strokeWidth),
      'stroke-linecap':s.strokeLinecap,'stroke-linejoin':s.strokeLinejoin}
    if (s.strokeDasharray !== 'none') attrs['stroke-dasharray'] = s.strokeDasharray.replaceAll('px','')
    for (const key of ['d','x','y','rx','ry','r','cx','cy','width','height','x1','y1','x2','y2','points']) {
      const value = e.getAttribute(key)
      if (value && /^[MmZzLlHhVvCcSsQqTtAa0-9eE+.,\s-]+$/.test(value)) attrs[key]=value
    }
    return make(e.localName, attrs)
  }
  // 以实际文本范围测量位置。省略号按可见宽度截断，避免把隐藏值画到相邻端口上。
  function writeText(out, node, style, limit) {
    const range = document.createRange()
    range.selectNodeContents(node)
    const r = box(range.getBoundingClientRect())
    const font = parseFloat(style.fontSize)
    if (!r.width || !r.height || !font || limit <= r.x) return
    let value = node.textContent.replace(/\s+/g,' ').trim()
    if (style.textTransform === 'uppercase') value = value.toUpperCase()
    if (!value) return
    pen.font = style.fontWeight+' '+font+'px '+style.fontFamily
    const max = Math.min(r.width + 1,limit-r.x)
    if (r.width > max+1) {
      const chars = Array.from(value)
      let lo=0, hi=chars.length
      while (lo<hi) {
        const mid=Math.ceil((hi+lo)/2)
        if (pen.measureText(chars.slice(0,mid).join('')+'…').width <= max) lo=mid
        else hi=mid-1
      }
      value=chars.slice(0,lo).join('')+'…'
    }
    const length=Math.min(pen.measureText(value).width,max)
    const text=make('text',{x:r.x,y:num(r.y+r.height/2+font*.35),fill:color(style.color),
      'font-family':'Arial, Noto Sans CJK SC, Microsoft YaHei, sans-serif','font-size':font,
      'font-weight':Number(style.fontWeight)>=550 ? 700 : 400,
      textLength:num(length), lengthAdjust:'spacingAndGlyphs'})
    text.textContent=value
    out.append(text)
  }
  function paint(out, e, limit) {
    const s=getComputedStyle(e), r=rect(e)
    if (s.visibility!=='visible' || s.display==='none' || !Number(s.opacity) || e.matches('.sr-only,.wf-port')) return
    if (e instanceof SVGElement) {
      for (const p of e.querySelectorAll('path,rect,line,polyline,polygon,circle,ellipse')) {
        const shape=primitive(p)
        if (shape) out.append(shape)
      }
      return
    }
    const fill=color(s.backgroundColor), border=parseFloat(s.borderTopWidth)
    if (r.width && r.height && (fill!=='none' || border)) {
      out.append(make('rect',{...r,rx:parseFloat(s.borderRadius)||0,fill,
        stroke:border ? color(s.borderTopColor) : 'none','stroke-width':border||0}))
    }
    if (s.overflowX!=='visible') limit=Math.min(limit,r.x+r.width)
    for (const child of e.childNodes) {
      if (child.nodeType===Node.TEXT_NODE) writeText(out,child,s,limit)
      else if (child instanceof Element) paint(out,child,limit)
    }
  }
  const lines=[...document.querySelectorAll('.wf-line-visual path, .gedit-flow-activity-line path[data-line-curve], .gedit-flow-activity-line path[data-line-arrow]')]
  const boxes=[...cards,...lines].map(rect)
  const left=Math.floor(Math.min(...boxes.map(r=>r.x)))-32, top=Math.floor(Math.min(...boxes.map(r=>r.y)))-32
  const width=Math.ceil(Math.max(...boxes.map(r=>r.x+r.width)))-left+32
  const height=Math.ceil(Math.max(...boxes.map(r=>r.y+r.height)))-top+32
  const edges=make('g',{})
  let count=0
  for (const path of lines) {
    const el=primitive(path)
    if (!el || !el.hasAttribute('d')) continue
    edges.append(el)
    if (path.hasAttribute('data-line-curve')) count++
  }
  const nodes=cards.map(card=>{
    const r=rect(card), group=make('g',{})
    paint(group,card,r.x+r.width)
    return {id:card.dataset.nodeId,...r,body:group.outerHTML}
  })
  return {left,top,width,height,lines:edges.outerHTML,count,nodes}
}
