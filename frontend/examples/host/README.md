# 隔离宿主示例

从本仓库前端生成包，再把此目录复制到隔离目录运行。该示例依赖 **实际打包产物**，无需Python。

```sh
pnpm --dir frontend build
pnpm --dir frontend pack --out /tmp/foundry-vis.tgz
cp -R frontend/examples/host /tmp/vis-host
cd /tmp/vis-host
pnpm add /tmp/foundry-vis.tgz
pnpm install
pnpm dev
```

访问 `http://127.0.0.1:5193/?context=实际授权context`。演示代理默认指向独立候选8092；用 `VIS_BACKEND_URL` 改其地址。

1. 在包工作台「文件→打开服务器文件」选择已授权的真实结果。
2. 创建并应用Slice，点击宿主「修改既有Slice参数」，回读同一会话得到法向X和原点0。
3. 点击「插入既有Clip步骤」，由同一后端默认值与命令创建Clip。
4. 点击「保存并导出PNG」，等待真实任务成功后下载服务返回的文件。

`App.tsx`展示宿主替换HTTP transport；浏览器只携带现有上下文，不放控制令牌。`analysis.ts`示例调用同一typed client。官方FileBrowser静态产物由`prepare-assets.mjs`从所安装包复制，包含许可证；生产宿主也可自行托管并传`fileBrowserAssetsUrl`。

「卸载VIS/挂载VIS」演示真正的组件生命周期，和只隐藏页面不同：owned实例卸载释放自己创建的会话，重挂建立新会话。示例查询参数`borrowed_session=已有会话ID`将传入公开`session={{ownership:'borrowed',id}}`，卸载仅清连接、不删除已有会话；会话必须属于同一授权context，ID本身不增加目录权限。生产调用方仍负责自己会话的关闭。
