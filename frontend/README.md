# React 可视化工作台

从仓库根运行前端脚本。Node.js 需要 24 或以上，依赖版本由 `pnpm-lock.yaml` 固定。

```sh
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend check
pnpm --dir frontend test
pnpm --dir frontend contracts:check
pnpm --dir frontend build
```

`build` 同时生成独立站点 `dist-site/` 和宿主库 `dist/`。开发入口为 `pnpm --dir frontend dev`，默认端口 28092；`VIS_BACKEND_URL` 指向独立候选服务，默认 `http://127.0.0.1:8092`。这条命令不会启动 Python 服务或改变正式服务。

## 宿主使用

```tsx
import {createVisClient, VisWorkbench} from '@foundry/vis';
import '@foundry/vis/style.css';

const client = createVisClient({baseUrl: '/vis', contextId: authorizedContext});
<VisWorkbench client={client} session={{ownership: 'owned'}} />;
```

`baseUrl` 是 VIS HTTP 与 WebSocket 都可达的明确服务前缀。`contextId` 由可信调用方预先登记；浏览器不能自行传用户名扩大授权。已有 context 验证失败会显示错误，不自动退到其他用户。独立入口未提供 context 时才使用已有的 bootstrap 接口。

React、React DOM、Ant Design 和 lucide-react 为宿主共享 peer 依赖；vtk.js 与 WSLink 由 VIS 包锁定。库不包含第二份 React。JupyterLab 官方目录组件随包带许可证及固定校验清单，宿主应托管这些静态资源并传 `fileBrowserAssetsUrl`。可直接复制 [examples/host](examples/host/README.md) 验证实际 tarball 安装、共享会话扩展和固定修订输出。

`ownership: 'owned'` 由工作台创建并负责释放会话；`ownership: 'borrowed', id` 只借用已有会话，卸载不会删除它。所有业务提交均通过统一后端命令；LocalView 只显示几何副本，RemoteView 只显示服务端图像。表单草稿、窗口选择和客户端呈现不会形成第二份科学计算结果。

## 契约与验证边界

后端 `contracts/openapi.json` 是业务类型来源。执行 `pnpm --dir frontend generate` 更新生成文件，不手改 `src/api/generated/openapi.ts`。`contracts:check` 只比较，不写入。

前端测试分别验证请求编码、目录授权与分页、会话租约、操纵器资源释放、渲染连接取消、真实字节类型转换、布局、时间索引和媒体流释放。替身生命周期测试不能证明真实 GPU、渲染画面、Linux 阴影或生产宿主接入；实际界面验收在根 `tests/browser/`，结果与当前运行版本分别记录。

## 与 Studio 同步

`frontend/src`、`frontend/tests`、`frontend/public` 与 `contracts/openapi.json` 与 Studio 的 `packages/visualization` 逐字节相同。两边都可以改，开发期以本仓库为主；同步与差异检查用 Studio 仓库的 `scripts/sync-visualization.mjs`，规则见该包 `SOURCES.md`。
