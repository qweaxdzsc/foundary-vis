/** 独立HTTP站点兼容：UUID仍使用浏览器CSPRNG，不依赖仅安全上下文开放的randomUUID。 */
export function prepareBrowserCrypto(cryptoApi:Crypto=globalThis.crypto){
 if(typeof cryptoApi?.randomUUID==='function')return;
 if(typeof cryptoApi?.getRandomValues!=='function')throw new Error('浏览器不支持安全随机数，请使用现代浏览器');
 /** 按RFC 9562生成UUID v4，保留请求幂等身份与场景对象身份的随机性。 */
 cryptoApi.randomUUID=()=>{
  const bytes=cryptoApi.getRandomValues(new Uint8Array(16));
  bytes[6]=(bytes[6]&0x0f)|0x40;bytes[8]=(bytes[8]&0x3f)|0x80;
  const hex=Array.from(bytes,value=>value.toString(16).padStart(2,'0')).join('');
  return `${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}` as ReturnType<Crypto['randomUUID']>;
 };
}
