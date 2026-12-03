/** 把所安装包携带的固定版本官方widget复制到宿主静态目录，保留全部许可证。 */
import fs from 'node:fs/promises';
const library=import.meta.resolve('@foundry/vis');await fs.cp(new URL('./vendor',library),new URL('./public/vendor',import.meta.url),{recursive:true});
