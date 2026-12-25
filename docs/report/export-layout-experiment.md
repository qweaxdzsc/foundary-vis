# 报告画布导出实验

实验分支 `experiment/report-export-layout-20261216`，基线 `e3ada2b`。本记录描述本地实验，未合入主分支，也未部署到 193。

## 如何选格式

| 需求 | 推荐格式 | 内容与边界 |
| --- | --- | --- |
| 交付可复查的科学结果 | ZIP | 解压后打开 `index.html`，按元素访问离线报告、全量曲线、表格、引用媒体和几何。HTML 保留工作流与可用的三维交互。 |
| 固定页面发给评审 | PDF | A4、矢量曲线、可搜索文字、跨页重复表头、附录链接。三维为保存视角和色标。 |
| 继续改文案与数据 | Word | 原生标题、正文、参数、表格、代码和内部书签。图像、工作流与曲线保留图形。 |
| 汇报时对照模型和工况 | PowerPoint | 16∶9 分组，支持双图、三图加说明、主图与侧栏、四宫格以及长表续页。适配的曲线为可编辑 XY 图。 |
| 单文件直接转动模型 | HTML | 本地浏览器需支持 WebGL。导出内容随修订固定，打开文件不重新请求 Control、MLflow 或 VIS。 |

## 同一批数据怎样生成不同文件

1. 仅在冻结的修订内按画布的 `y, x` 稳定排序，多作业顺序遵循元素的 `jobs`。标题和分隔符决定章节，明确的分页符优先。同排视觉元素保留宽度比例，长表和代码按格式重排。
2. 浏览器禁网。等待所有快照就绪、图片解码、Studio 回执与三维画布绘制。工作流直接取 Studio 的实际卡片、连线和布局，裁掉空白与编辑控件。节点概览读自同一工作流快照。参数和对比表取 Studio 输出的单元格，不再翻译一次绑定逻辑。对于缩略值，只有分组、参数路径和前缀能唯一对应到冻结值时才补全。
3. PDF 将图和可分页内容分开，使用真实浏览器的行高、表头与分页。Word 用原生段落、书签、表格和同排的无框布局表。混合报告中的参数表、关键指标超过 36 行时，原位置提供附录链接，指标同时显示前 6 行。代码超过 32 行或 2,300 字符时按需移到附录。超过 90 行且至少九成短于或等于 42 个半角宽度的代码使用双栏。
4. PPT 以章节和手工分页为边界。先切分必须分页的表格、正文，再枚举相邻 1 至 4 个内容块的排列。每个候选先检查正文行距、可用列宽、实际表行高、图像比例和最小绘图高度。动态规划求前缀的最小累计代价。页数、空白面积、拆开原同排、图与说明分离会增加代价。先排好的位置由写出器直接使用。每页保留原题和来源备注。
5. 普通表格在 PPT 全量展示。超过 6 列时分组并复用首列。超过 14 行的参数表、超过 13 行的关键指标、超过 15 行或 1,200 字符的代码在 PPT 备注保留完整内容。长指标表在正文预览前几行并标明总数。超长备注每 23,000 字符分段。未知数据与缺失状态如实标明。
6. 常规指标曲线使用带工作簿的 XY 散点连线图，保留原步号、重复步、横轴间距和对数轴。平滑、局部缩放、多作业叠加、有断点、对数非正值、特殊图例、超过 6 条线或累计超过 32,000 点的曲线使用阅读器图像。PDF 曲线使用 SVG。ZIP 的 CSV 仍保存原始全量点，不按可见范围删点。
7. 三维海报保留作者保存的相机、背景、真实几何、字段与色标。PPT 为前 4 个三维场景尝试附加 H.264 视频。基于可见包围盒的八个角与 17 个方向求出固定取景，按原相机方向左右转动 32°，16 帧每秒，共 81 帧。既有 MP4 只为已识别的 H.264 直接嵌入。兼容预览器可用同位静态图。相机运动不代表物理时间变化。自由旋转、换字段需使用 HTML。
8. ZIP 的 `report.html` 保持与独立 HTML 字节相同。`report.json` 使用 `archive_schema: 2`，保留文档和快照，使用 `media_paths` 代替第二份 base64 文件映射，Studio 程序仅嵌入自包含 HTML。旧工具若直接读取 `report.json.files` 或 `studioPage` 需要适配。`manifest.json` 校验除自身外所有文件，`datapackage.json` 是便于程序定位的资源索引。CSV 给可能触发表格公式的文本加单引号，原值仍在快照 JSON。

## 开源依据与取舍

| 资料 | 采用的思路 |
| --- | --- |
| [Pandoc PowerPoint 写出器](https://github.com/jgm/pandoc/blob/main/src/Text/Pandoc/Writers/Powerpoint/Presentation.hs) 与 [Quarto PowerPoint](https://quarto.org/docs/presentations/powerpoint.html) | 章节组织、对照栏和演讲者备注。保留用户的标题语义与同排关系。 |
| [PptxGenJS 的表格分页](https://gitbrent.github.io/PptxGenJS/docs/api-tables/) 与 [实现](https://github.com/gitbrent/PptxGenJS/blob/master/src/gen-tables.ts) | 列宽、有效行高、分页和重复表头。宽表额外重复第一列方便回查。 |
| [TeX 的断点优化](https://github.com/TeX-Live/texlive-source/blob/trunk/texk/web2c/tex.web) | 借鉴候选断点累计代价。这里的决策单位是内容片与幻灯片模板，代价函数由报告场景定义。 |
| [Paged.js](https://pagedjs.org/en/documentation/4-how-paged.js-works/) 与 [CSS Fragmentation](https://www.w3.org/TR/css-break-3/) | 正常文档流、避免标题孤行、可续排表格。已有 Chromium 支持所需的纸张语义，沿用同一浏览器。 |
| [python-docx](https://python-docx.readthedocs.io/en/latest/user/text.html) 与 [python-pptx 图表](https://python-pptx.readthedocs.io/en/latest/user/charts.html) | 保持标题与正文、原生表格、可编辑 XY 数据和真实的对数坐标轴。 |
| [vtk.js Camera](https://github.com/Kitware/vtk-js/blob/master/Sources/Rendering/Core/Camera/index.d.ts) 与 [python-pptx 媒体](https://github.com/scanny/python-pptx/blob/master/src/pptx/shapes/shapetree.py) | 相机旋转、内嵌电影、静态海报。Office 的 [Model3D 结构](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.office2019.drawing.model3d.model3d?view=openxml-3.0.1) 无法直接表达 vtk.js 的场值切换、切面控制与色标交互，本次未生成原生 Office 三维对象。 |
| [Frictionless Data Package](https://datapackage.org/standard/data-package/) 与 [OWASP CSV Injection](https://owasp.org/www-community/attacks/CSV_Injection) | 人工入口与机器索引分开，逐文件摘要，表格软件的公式安全处理。未声称通过外部标准认证。 |

沿用已有的 Playwright、Pillow、python-docx、python-pptx、vtk.js 和 FFmpeg，无新增生产依赖、数据库、服务或接口。未将演示用案例和实验输出写入仓库。

## 样本与验证

| 画布 | 元素 | PPT 旧 → 新 | PDF 旧 → 新 | Word 旧 → 新 | ZIP 旧 → 新 |
| --- | ---: | ---: | ---: | ---: | ---: |
| CAE 工况 001，修订 37 | 11 | 15 → 4 | 4 → 4 | 7 → 4 | 3.00 → 1.97 MB |
| FNO 训练，修订 20 | 10 | 10 → 3 | 14 → 12 | 9 → 12 | 3.48 → 2.32 MB |
| 工况 001 三视图重排 | 10 | 4 | 4 | 4 | 0.98 MB |
| FNO 结果先行重排 | 12 | 3 | 12 | 12 | 2.32 MB |

两份重排均来自原有冻结快照，未产生新科学结论。重排仅给实验版页数。旧版 FNO 基于原始报告快照和基线导出器复现。Word 页数来自同一独立字体配置下的 LibreOffice 26.8 预览。FNO 的 Word 从 9 页增加至 12 页，原因是旧版将超长参数与配置转成小图，新版保留 121 行可编辑参数与 674 行 YAML。该报告的前两页可独立阅读主要结果。

- 后端 112 项、前端 29 项测试通过，前端构建成功。正式导出门面使用隔离数据库、临时文件和生成样例，验证五种格式、20,001 个含重复步的点、27 行原生表、10 列宽表、25 段长中文、三维像素和内嵌媒体。另以 1,000 组确定性随机布局检查顺序、边界和内容块重叠。随机布局仅执行分页规划。
- 四套真实文件的页面均已渲染。归档内 86 个相对链接均指向实际文件，核对快照、媒体、曲线、SHA-256 和 HTML 字节。断网打开目录与阅读器，检查字段切换与相机操作。校验 PPT 工作簿、备注、Word 表格、代码原文、媒体解码和文件结构。
- 两份老阅读器文件另行测试了 PDF、Word 和 PPT 重导出。原始三维阅读器没有相机取帧接口时使用静态图。可选视频生成超时、FFmpeg 不可用或短片超过 8 MiB 时保留海报。如果必要科学内容无法渲染，拒绝生成缺图文件。
- PDF 由 Chromium 156 生成，Office 使用 LibreOffice 26.8 预览、结构校验和文件读回。未在微软桌面 Office 验证点击播放。极端长表头、超大场景、罕见字体或第三方元素仍需按真实文件复核。结论限于实验样本和已有元素，不保证任意画布都能无损等价。

## 代码与复验

主要目录为 `report/server/src/ai4e_report/modules/exports/`。其中 `content.py`、`capture.py` 与 `scene_media.py` 负责共享内容，`archive.py` 负责归档，`document_layout.py`、`print_pdf.py`、`word.py` 负责纸张输出，`office_layout.py`、`slide_plan.py`、`slide_chart.py`、`slide_shapes.py`、`slides.py` 负责演示文稿。

在已有报告运行环境内执行。完整测试需要已构建的离线阅读器、同版本的 Studio viewer、Chromium 与 FFmpeg。`WEB_ROOT` 指向包含 `offline-shell.html`、`studio-viewer.html` 和已校验元数据的目录，`OUTPUT` 使用新建临时目录。

```sh
(cd report/web && pnpm test && pnpm build)
(cd report/server && python -m pytest -q)
python report/tests/integration/export_roundtrip.py --web-root "$WEB_ROOT" --output "$OUTPUT/full" --with-viewer
python report/tests/integration/export_roundtrip.py --web-root "$WEB_ROOT" --output "$OUTPUT/stress" --stress
```
