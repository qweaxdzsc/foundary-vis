/** 使用真实后端进度对象渲染React，回归时序输出不再因对象子节点崩溃。 */
import {describe,it,expect} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {ExportProgress} from '../src/workbench/ExportProgress';
describe('真实输出进度对象',()=>{
 it('completed/total显示计数和百分比，而非直接渲染对象',()=>{const output=renderToStaticMarkup(<ExportProgress progress={{completed:3,total:10}}/>);expect(output).toContain('3 / 10（30%）');expect(output).toContain('输出进度');});
 it('尚未收到进度不伪造百分比，total零不显示无穷值',()=>{expect(renderToStaticMarkup(<ExportProgress/>)).toBe('');expect(renderToStaticMarkup(<ExportProgress progress={{completed:0,total:0}}/>)).toContain('0 / 0');expect(renderToStaticMarkup(<ExportProgress progress={{completed:0,total:0}}/>)).not.toContain('%');});
});
