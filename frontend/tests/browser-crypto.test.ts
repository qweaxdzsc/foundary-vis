/** 独立IP/HTTP入口必须在缺少randomUUID时仍提供安全且合规的请求身份。 */
import {webcrypto} from 'node:crypto';
import {expect,it,vi} from 'vitest';
import {prepareBrowserCrypto} from '../src/browserCrypto';
it('保留浏览器原生实现，不覆盖安全上下文的能力',()=>{
 const native=vi.fn(()=> 'native'),api={randomUUID:native} as unknown as Crypto;
 prepareBrowserCrypto(api);expect(api.randomUUID).toBe(native);
});
it('HTTP兼容使用安全随机数，生成独立的RFC UUID v4',()=>{
 const api={getRandomValues:vi.fn((bytes:Uint8Array<ArrayBuffer>)=>webcrypto.getRandomValues(bytes))} as unknown as Crypto;
 prepareBrowserCrypto(api);const ids=Array.from({length:100},()=>api.randomUUID());
 expect(new Set(ids).size).toBe(100);expect(api.getRandomValues).toHaveBeenCalledTimes(100);
 for(const id of ids)expect(id).toMatch(/^[\da-f]{8}-[\da-f]{4}-4[\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/);
});
it('没有安全随机源时明确拒绝，不使用Math.random降级',()=>{
 expect(()=>prepareBrowserCrypto({} as Crypto)).toThrow('浏览器不支持安全随机数');
});
