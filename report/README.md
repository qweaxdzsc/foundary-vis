# Foundry Report

独立的任务科学报告，前端在`web/`，后端在`server/`。不导入VIS、不直连MLflow/Compute、不挂载作业目录。目标和逐卡状态见[实施方案](../docs/report/implementation-plan.md)、[任务卡](../docs/report/task-cards.md)、[实际验证](../docs/report/verification.md)。代码、隔离验证、真实上游和正式发布分别记录。

## 开发与独立构建

本仓库使用已有Python3.12环境。worktree复用原仓库`.venv`的绝对路径，不运行`uv sync`或重装VIS。Node24、pnpm11.9.0仅用于报告前端。

```sh
/Users/jinzonghui/T3_working/dojo_vis/.venv/bin/python -P -m pytest -c report/server/pyproject.toml report/server/tests -q
pnpm --dir report/web check
pnpm --dir report/web test
pnpm --dir report/web build
uv build --wheel --project report/server
```

启动时显式提供源码外、独占的POSIX数据根，固定Control地址与公开origin。数据根不得放在对象存储上；SQLite实例使用文件锁，不能两个写入进程共用。服务读取`REPORT_WEB_ROOT`，缺构建时明确503。

```sh
REPORT_CONTROL_URL=https://staging.foundry.uniforceai.com/api/v1 \
REPORT_PUBLIC_ORIGIN=https://staging.foundry.uniforceai.com \
REPORT_WEB_ROOT=/绝对路径/report-web \
PYTHONPATH=report/server/src \
/Users/jinzonghui/T3_working/dojo_vis/.venv/bin/python -P -m ai4e_report \
  --data-root /独立数据盘/report --host 127.0.0.1 --port 8092
```

生产配置示例在`deploy/report.env.example`。凭据来自当前HTTP请求且只在内存转发，不写配置、快照、导出或日志。`vis_bridge`仍是默认产物来源；运行中只取当前能读到的内容，明确不可读与截断，不填造结果。

## Studio共享viewer

Studio最新任务分支构建同时产生在线`embed/viewer.html`与离线`studio-viewer.html/json`。Report只安装产物，不导入Studio源码。离线包需使用干净提交构建；安装和每次冻结都校验协议、提交和实际HTML摘要。

```sh
python3 report/scripts/install-studio-viewer.py \
  --html /Studio构建/dist/studio-viewer.html \
  --metadata /Studio构建/dist/studio-viewer.json \
  --web-root /Report构建/dist
```

`--allow-dirty`仅用于明确的安装排障；正式冻结仍拒绝dirty构建。在线宿主提供`/embed/viewer.html`，Report入口为`/vis-backend/report/frame.html`，任务路由由Studio持有。消息只含公开任务身份和选定意图，不含Cookie/CSRF或任意服务URL。包含工作流/差异的报告缺少正确viewer时拒绝导出。

基础镜像：`docker build -f deploy/Dockerfile.report -t <镜像> --build-arg REPORT_REVISION=<提交> .`。把已校验的viewer两文件放在独立构建上下文，使用`deploy/Dockerfile.report-viewer`和`--build-arg REPORT_BASE=<不可变基础镜像摘要>`组成候选。镜像仅含报告、Chromium、Office导出和必要媒体/字体依赖，不含VIS服务。

## 用户如何编辑与扩展

画布十二列；设置修改展示参数，刷新才重新固化科学数据。对比元素右侧可替换已加载作业、选择基准/参数参照与指标优劣；失败保留旧成功快照。批量模板、整份刷新及Agent建议接受各有一次撤销边界。模板只保留结构及逻辑选择器，目标任务重新取数；媒体需重新选择或上传。

真实扩展示例在`examples/note.tsx`：复制为`web/src/elements/note.tsx`，在`registry.ts`导入并调用`defineElement(noteDefinition)`。新增元素通过`View`消费自身设置、`Settings`发出统一编辑命令、`initialSettings`设置初值。`local:true`表示不要求科学快照，`exportKind:'text'`表示Office使用`settings.content`中的原生文字。修改`tone`选项即可改变提示样式；新增科学输出须通过公开快照门面提供，不在View取网络数据。

```ts
import { noteDefinition } from './note'
// 保留所有原登记，在文件末尾插入：
defineElement(noteDefinition)
```

重新执行前端build会生成`element-types.json`，后台以部署目录的登记清单判断扩展，浏览器不能自行声称本地类型。复制目录已实际完成构建、编辑、参数修改、保存重开和下载HTML读回，证据见验证记录。新增非文字导出能力需扩展Office映射并实际打开文件验收。

## 导出、备份与清理

HTML/PDF/ZIP/DOCX/PPTX使用已成功的快照及固定布局；导出中修改草稿不会改变文件修订。HTML含完整原始点和媒体，断网可用；ZIP另有原始CSV/JSON、媒体及逐文件摘要。Office文字/数据表原生可编辑，科学图使用固定图片；中文长文分页，宽表重复首列分组。实际渲染失败拒绝交付空白文件。

```sh
ai4e-report --data-root /data/report backup --output /backup/report-唯一时间.zip
ai4e-report restore --archive /backup/report-唯一时间.zip --target /data/report-restored
# 停止本实例后，用同一配置执行；30天宽限及最后引用规则仍生效。
ai4e-report --data-root /data/report gc
```

备份输出必须在数据根外且尚不存在；恢复只允许新目录，并逐摘要校验。发布和导出引用、复制共享快照、撤销宽限均参与清理，Control不可用或403不推断任务已删。维护不读取VIS私有存储。

## 提供方对照与发布准备

`python3 report/scripts/provider-parity.py bridge.zip control.zip --output parity.json`核对真实导出包的清单、所有字节摘要和完整科学值。工具不切换来源；全任务、多成员、运行中和固定修订的真实上游四项条件未满足前，保留bridge。

`scripts/release-report-193.sh <新输出目录> <镜像摘要> <viewer目录>`只生成本地审阅包，不访问193。`report/release/apply.sh`和`rollback.sh`为另行授权后在目标机器显式执行的容器更新/备份恢复脚本；网关和Studio更新仍需配套发布审核。脚本本次仅做语法检查，未在193执行。正式发布及Agent正式网页冒烟是两项独立验收，不能以本地测试替代。
