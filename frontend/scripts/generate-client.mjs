/** 从主agent审阅后的后端OpenAPI唯一源生成前端类型，禁止手改生成文件。 */
import fs from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import openapiTS,{astToString} from 'openapi-typescript';
const schema=new URL('../../contracts/openapi.json',import.meta.url);
const output=new URL('../src/api/generated/openapi.ts',import.meta.url);
const ast=await openapiTS(JSON.parse(await fs.readFile(schema,'utf8')));
const generated=astToString(ast);if(process.argv.includes('--check')){if(await fs.readFile(output,'utf8')!==generated)throw new Error('前端生成契约已漂移，请运行pnpm generate');}else await fs.writeFile(output,generated);
console.log(`Generated ${fileURLToPath(output)} from ${fileURLToPath(schema)}`);
