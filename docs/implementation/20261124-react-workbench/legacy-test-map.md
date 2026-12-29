# H03旧UI测试逐项迁移审阅

## 使用边界

以下逐函数清单保留退役前审阅快照，其“部分/待补”不可当作全部对等证明。H03实际退役、补测及实现语义差异见本文末尾；旧文件已删除，不再是可运行入口。

本清单是删除旧 `server/src/ai4e_viz/trameUI/` 和旧静态壳之前的审阅材料。本清单不授权删除源码、测试、断言或门禁。初次映射时后端完整回归为302项通过；后续LIC修复及六类行为补测后为317项通过（30.85秒），**其中仍包含旧UI测试**。下面新增的独立后端断言及预览边界修复不能解释为“删除旧UI后通过”。真实浏览器验收由主agent独立回读，本清单引用当前脚本中的具体步骤，不预判尚未结束的结果。

每行保留旧函数名，区分科学数值、显示对象、事务、React行为和旧框架实现细节。`已映射`表示有对应断言落点，仍须在H03实际删除后执行；`部分/待补`表示原断言尚未获得等强度的独立落点，不能据此直接删除；`保留`表示原测试本身不应删除；`旧markup可退役`只针对旧字符串/标签/样式实现，不取消相应产品功能。

## 引用与测试层级

后端缩写均指文件中的同名测试函数：

- **E**：[test_headless_equivalence.py](../../../server/tests/modules/test_headless_equivalence.py)，13个函数、参数化后24项。保留早期科学等价断言，不能沿用旧“23项”计数。
- **P**：[test_headless_parity_remaining.py](../../../server/tests/modules/test_headless_parity_remaining.py)，当前参数化后63项。使用原 `temperature=x+y+z` 场，保留glyph长度0.5/1/1.5、contour等值3/6/9、中央模型像素>2000等原阈值；其余函数须逐行对应，不能因文件名parity而推断完整覆盖。
- **W**：[test_headless_workbench.py](../../../server/tests/modules/test_headless_workbench.py)，统一业务会话、防重、修订、默认值、查询及播放。解析场为 `x+2y+3z`，与旧fixture不同的数值按各自解析解核验。
- **R**：[test_render_runtime.py](../../../server/tests/modules/test_render_runtime.py) 的 `test_two_view_protocol_preserves_scene_layout_and_camera`，真实worker/WSLink、多窗口订阅、几何数组、远程JPEG、关闭订阅与相机边界。
- **LS**：[test_local_display_serializers.py](../../../server/tests/modules/test_local_display_serializers.py) 的 `test_scalar_bar_serialization_uses_real_layout_and_fonts`、`test_orientation_marker_has_real_parallel_camera_and_label_geometry`、`test_runtime_corner_annotation_reflows_to_actual_window`，分别验证真实VTK色标、轴相机/XYZ文字及三种窗口比例角注记；不等于浏览器已正确绘制。
- **API**：[test_standalone_api.py](../../../server/tests/test_standalone_api.py)，真实HTTP/worker、来源、固定修订、PVD、TLS/WSS与typed-array射线回放。
- **SF**：[test_server_files.py](../../../server/tests/modules/test_server_files.py)，服务端根目录授权、路径与上下文边界；原测试继续保留。

前端统一说明见 [frontend/tests/README.md](../../../frontend/tests/README.md)。下列是精确测试标题/位置，均执行实际React或纯适配代码，但网络/渲染边界允许替身，不能充当真实VTK数值或首帧证据：

- **FB25**：[workbench-behavior.test.tsx:25](../../../frontend/tests/workbench-behavior.test.tsx#L25)，“非法JSON保留原场景和表单，合法配置才提交”。当前函数实际断言非法输入不提交；合法JSON真实提交另见X08。
- **FB26**：同文件:26，“旧列表迟到不覆盖新表单或关闭新对话框”。
- **FB27**：同文件:27，“服务器提交中的晚选择被锁，失败保留表单，离开后旧选择不可污染新表单”。
- **FB28**：同文件:28，“快捷field/legend/opacity只提交已保存部分，不消费自定义范围草稿”。
- **FB29**：同文件:29，“应用一个视图不提交或清理另一个视图范围草稿”。
- **FB30**：同文件:30，“自动范围预填真实字段，切换字段重置，切回记忆原自定义范围”。
- **FB31**：同文件:31，“visible属性通过同一个会话显式暂停通知，不卸载或丢失草稿”。
- **FB33**：同文件:33，“旧版线取样fields保持只读展示，重新应用声明清空旧选择”。
- **FB34**：同文件:34，“glyph按同计算矢量缩放转换成vector，cone不泄漏旧arrow参数”。该测试直接断言同向量转换，另一个scalar分支不能自动视为同一覆盖。
- **FB35**：同文件:35，“Probe点选开关可见，旋转关闭开关，应用后不持久化拾取模式”。
- **FB36**：同文件:36，“超出字段范围的等值文本保持，换字段只刷新滑条范围且不修改科学声明”。
- **FB37**：同文件:37，“色标草稿跟随对象身份，切对象取消不会清除另一个对象草稿”。
- **FB40/41/42**：同文件:40/41/42，分别为LIC同一次提交及首帧失败精确修订补偿、后续修订冲突只发一次、成功首帧后断线不补偿。
- **FB44**：同文件:44，“服务器打开旧成功迟到不能关闭或清理新表单”。
- **FB46**：同文件:46，“折线图窗对象树仅列线采样，切回渲染窗恢复其他节点”。
- **FS**：[session.test.tsx](../../../frontend/tests/session.test.tsx)，命令串行/旧会话响应隔离/quiet预览/精确过渡回执/owned与borrowed释放；各行再写具体标题。
- **FI**：[state-interaction.test.ts](../../../frontend/tests/state-interaction.test.ts)，旧修订拒绝、逐对象草稿清除、射线最近命中/未命中、正交射线、point/cell及命名面身份。
- **FV**：[viewport-lifecycle.test.tsx](../../../frontend/tests/viewport-lifecycle.test.tsx)，实际vtk.js操纵器卸载顺序、typed-array射线转数组、订阅/数组同步/远程首帧迟到释放。
- **FC**：[client.test.ts](../../../frontend/tests/client.test.ts)，前缀、context、request_id、修订冲突和固定下载身份。
- **FD**：[directory.test.ts](../../../frontend/tests/directory.test.ts)，完整分页、越根/未知根/反斜线、伪造选择与无进展分页。
- **FG**：[gestures.test.ts](../../../frontend/tests/gestures.test.ts)，远程pan/zoom/rotate修饰键及select禁用相机按键。
- **FY**：[synchronization.test.ts](../../../frontend/tests/synchronization.test.ts)，二进制字节与完整几何状态移除旧renderer/actor。
- **FT**：[presentation.test.ts](../../../frontend/tests/presentation.test.ts)，父分割、实际非均匀时间/stride/反向、逐field/component/view范围身份。
- **FConn**：[connection.test.ts](../../../frontend/tests/connection.test.ts)，握手/图像订阅取消、幂等关闭、鉴权拒绝；不发送服务退出。

根浏览器脚本是实际React→HTTP/WS→worker→VTK验收。以下别名只代表列出的步骤断言；最终是否通过以主agent锁定源码后的实际report为准：

- **M01–M06**：[react-workbench.cjs](../../../tests/browser/react-workbench.cjs)，依次为“新建空场景与真实local握手”“官方目录浏览与原路径打开”“云图独立着色与网格显示”“Slice真实计算”“两个视口混用及切换”“保存固定修订”。
- **S01–S10**：[react-science.cjs](../../../tests/browser/react-science.cjs)，依次为“云图调色板/范围/色标/透明度与即时线框”“Clip剖切及取消草稿”“矢量Glyph真实几何”“流线真实积分及种子切换”“Isosurface独立等值几何”“Contour独立等高线与线宽”“Probe真实点数值等于解析解1”“线上点采样/曲线/表格逐值一致”“线采样CSV实际下载与曲线表格逐值一致”“重命名/复制/删除影响与级联保留原文件”。
- **I01–I03**：[react-interaction.cjs](../../../tests/browser/react-interaction.cjs)，依次为“七方向/坐标轴/背景恢复”“多窗口独立显隐/比例/最大化/联动/关闭”“Slice草稿保留/真实六手柄拖动/取消”。I03必须检查全部射线HTTP成功和实际origin/normal变化，不以拖动事件计数代替。
- **IG-local/IG-remote**：同脚本循环生成的“local真实旋转平移缩放/滚轮相机回写”和“remote真实旋转平移缩放/滚轮相机回写”，逐一核验旋转/平移/缩放/滚轮后权威camera变化与非空画面；当前在显示平面手柄之前执行，不证明“手柄显示时相机不回弹”的完整组合。
- **D01–D07**：[react-details.cjs](../../../tests/browser/react-details.cjs)，依次为“官方文件组件导航刷新排序筛选键盘与禁止写入”“向量分量/单元字段/纯色/光照/色标完整显示草稿”“文件操作前全部草稿返回与放弃保持正式场景”“多草稿中途失败保留成功项、修复后继续原保存动作”“其余三类流线种子和真实积分结果”“Remote Surface LIC参数与退出恢复”“Local与Remote真实Probe射线拾取”。D06由Local自动进入Remote并退出恢复Local，不先手动切Remote掩盖缺口。
- **X01–X10**：[react-files-exports.cjs](../../../tests/browser/react-files-exports.cjs)，依次为“Remote新空工作台与PVD原位打开”“时间选择、逐帧及正反播放暂停停止”“Probe三帧时间曲线与表格数值”“PNG固定修订导出下载读回”“Probe CSV重新采样下载读回”“三帧PNG序列/MP4实际文件输出”“实际Remote视口WebM录制及下载”“JSON配置回读应用与工作台保存重开”“本机上传独立资源与原上传资产打开”“案例仅显式导入/复合块原位选择”。
- **L01–L05**：[react-lifecycle.cjs](../../../tests/browser/react-lifecycle.cjs)，依次为失效context不回落bootstrap、关闭通知不改变场景、真实WS关闭后显式重连、固定修订新会话重开、服务端关闭后显示真实失效。
- **H01–H05**：[react-host.cjs](../../../tests/browser/react-host.cjs)，依次为宿主transport空会话、visible暂停并保留草稿、改已有Slice、插入Clip、保存导出并消费PNG。

## Python旧UI依赖逐函数映射

### test_file_actions.py：4个函数

本文件直接导入 `trameUI.file_actions.FileActions`，并使用旧workspace fixture。表单请求序号改为React生命周期身份；产品语义必须继续验证。

- `test_configuration_edit_refreshes_scene_and_rejects_invalid_json` → FB25非法JSON保留；X08真实合法JSON应用；D03文件动作草稿处理。已映射。旧Trame `calls==['update']`是推送实现计数，可退役，保留“成功才变场景”的语义。
- `test_late_result_cannot_close_or_replace_new_form` → FB26、FB44；FS“切换会话后旧state响应不覆盖新state”。已映射。
- `test_export_preserves_frame_selection_and_transparency` → FT“帧索引提交真实非均匀时间，反向保留首尾”；P `test_transparent_sequence_preserves_workspace`；X06真实序列/MP4。部分：原反向/stride参数与真实导出文件的同一次跨端组合尚未在X06执行，不能说X06验证了反向/stride。
- `test_server_explicit_selection_and_late_events` → FB27/44、FD、SF、X09/X10。已映射受控root/path/block和晚到锁；FB27精确保留中文路径及block=2。

### test_phys_display_updates.py：18个函数

本文件的workspace fixture创建真正Trame State，是display_settings/interaction/plot_over_line/views/file_actions的传递依赖。迁移后不能保留该fixture继续声称无UI；以下功能分别交接。

- `test_real_state_visibility_is_independent` → E `test_visibility_is_independent_across_ancestry_and_reopen`；I02逐窗眼睛。部分：原“来源分组id不能批量改显示”属于树行为，现有I02未精确点击来源分组眼睛，删除前需保留对应React断言或明确分组没有显示操作。
- `test_visibility_failure_rolls_back_and_reports` → W `test_v2_revision_idempotency_and_failed_apply`、E `test_display_reuses_mapper_and_invalid_input_rolls_back`验证服务端原子；D04验证可见失败保留。部分：旧 `_sync_tree_visible` 故障注入本身随Trame消失，新的“显隐HTTP拒绝→树/actor保持”尚无同等专门断言。
- `test_slice_draft_pushes_handles_once` → W `test_preview_presentation_and_camera_do_not_commit_science`、FS quiet预览、I03。部分：原连续begin两次只保留一份草稿/只推一次的精确次数尚未在React独立测试断言。
- `test_parent_child_grandchild_visibility_never_propagates` → E `test_visibility_is_independent_across_ancestry_and_reopen`保留三层不传播和非空contour；I02显示链。已映射。
- `test_invalid_normal_retains_last_result_and_handles` → E `test_invalid_cut_preserves_result_and_plane_handles`保留结果对象与手柄身份；D04真实失败后继续；I03取消。已映射。
- `test_hover_and_same_view_do_not_refresh` → W `test_hover_highlights_only_real_handle_without_filter_or_spec_change`、FS quiet预览、I03。部分：无过滤/不改科学事实已映射；旧“60次同窗/hover零snapshot与零push”是性能断言，当前未保留等强度请求次数门槛。
- `test_opacity_reuses_mapper_and_coloring_array` → E `test_display_reuses_mapper_and_invalid_input_rolls_back`；S01。已映射mapper/input身份、opacity=.3和非法opacity回滚。
- `test_profile_cache_invalidates_fields_and_does_not_expose_mutable_cache` → E `test_profile_cache_keeps_caller_mutation_out_and_tracks_arrays`。已映射原画像缓存、返回隔离及Modified失效断言。
- `test_probe_visibility_does_not_apply_pipeline` → E `test_probe_visibility_labels_are_per_view_without_pipeline_rebuild`；S07。已映射，不以spec布尔值代替禁止apply断言。
- `test_first_display_in_another_view_shares_computed_data` → P `test_first_display_in_second_view_shares_real_filter_result`；M05/I02。已映射共享计算结果身份和独立显隐。
- `test_push_failure_restores_old_visibility` → R协议错误、FConn真实连接边界、L03重连仅提供相关覆盖。部分：新链路不再让HTTP提交与浏览器WS送达共用旧 `ui.view.update` 事务，不能将“断线显示错误”冒充原“push失败回退可见状态”。需由主agent审阅新链路的权威提交/送达恢复语义并保留相应测试。
- `test_scalar_cache_separates_components_and_invalidates_modified_values` → P同名函数。已映射3-4-5向量模长、component=0、Modified后缓存失效与旧结果不变。
- `test_probe_labels_visibility_is_per_view` → P `test_probe_label_actor_visibility_is_per_view_without_rebuild`；I02。已映射真实label actor逐窗显隐。
- `test_new_child_commits_display_without_changing_parent` → P `test_new_child_display_preserves_parent_and_delete_preserves_camera`；D02/D03。已映射子对象显示随创建提交且父声明不变。
- `test_delete_preserves_renderer_and_hidden_parent` → P同上函数、`test_deletion_clears_all_affected_chart_bindings_and_reopens_empty_windows`；S10。已映射renderer/camera/mapper身份及隐藏父声明。
- `test_base_coloring_connects_actual_scalar_input` → E `test_display_reuses_mapper_and_invalid_input_rolls_back`；P `test_color_changes_real_central_model_pixels`；M03/S01。已映射真实 `__vis_scalar` 数组和模型区域像素，不以色标出现替代。
- `test_activate_view_refreshes_tree_eyes_without_snapshot` → I02逐窗眼睛；FB29跨窗草稿。部分：可见行为已映射；“激活窗口零snapshot”的精确性能计数尚未转移。
- `test_remote_handoff_ignores_camera_and_remote_end` → FB40/41/42、FV迟到首帧、FConn取消；D06/L03。部分：原Trame `remote_handoff/remote_end` 状态字段退役；handshake期间“不发相机手势”的新适配专门断言见下方旧JS映射，不能仅凭LIC成功计作覆盖。

### test_phys_display_settings.py：30个函数

- `test_display_draft_apply_cancel_and_quick_field` → FB28、P `test_solid_color_real_mapper_and_equal_range_atomicity`、E `test_display_reuses_mapper_and_invalid_input_rolls_back`；S01/D03。部分：非法自定义上下限“Apply拒绝后Cancel回填已保存10”的完整React顺序尚无直接专门断言。
- `test_legend_apply_follows_selected_object` → FB37；E `test_legend_background_and_scalar_range_persist_in_spec`；D02。已映射选中对象/取消/厚度隔离，旧 `apply_legend('slice')` 字符串身份锁的实现入口退役。
- `test_legend_and_empty_background` → E `test_legend_background_and_scalar_range_persist_in_spec`；P `test_background_changes_after_deleting_last_object`；I01。已映射字号22/方向/背景、renderer/camera身份，以及删除最后对象后保留背景并再次改成白色的完整序列。
- `test_transparent_png_readback` → E `test_transparent_png_reads_real_alpha_and_video_rejects_transparency`。已映射RGBA、透明及非透明像素、视频透明拒绝。
- `test_glyph_shapes_scaling_and_spatial_sampling` → E `test_glyph_shapes_scaling_spatial_sampling`；S03。已映射3形状×3模式、27个不重复空间样本、确定性及输入数组不污染。
- `test_background_validation` → E `test_invalid_background_is_rejected`。已映射维度/范围两组拒绝。
- `test_shortcuts_do_not_submit_property_drafts` → FB28，已映射快捷field/legend/opacity不消费范围草稿。
- `test_display_drafts_are_view_local` → FB29、FT范围身份；I02。已映射两个视图独立草稿。
- `test_color_changes_final_pixels` → P `test_color_changes_real_central_model_pixels`；M03/S01真实像素。已映射原中央区域阈值，色标不计作模型着色。
- `test_transparent_sequence_preserves_workspace` → P同名函数；X06实际三张输出读回。已映射后端RGBA/正式spec不变；X06本身不承担透明alpha断言。
- `test_glyph_length_and_direction` → P `test_glyph_length_direction_and_zero_vector`。已映射0.5/1/1.5实际bounds、Y方向与零向量几何；原函数虽无workspace参数，但所在模块的顶层fixture导入会拖入旧UI，迁移后可去重。
- `test_display_settings_reopen` → E `test_legend_background_and_scalar_range_persist_in_spec`；P `test_saved_legend_label_eighteen_length_point_four_reopens`；X08/L04。已映射实际保存/read_asset/Scene重开、label_font_size=18、length=.4、实际VTK标签字号/高度及背景。
- `test_applying_one_view_keeps_other_view_draft` → FB29精确保留两个范围[2,8]/[4,9]；已映射。
- `test_custom_range_prefills_automatic_then_remembers` → FB30；FT范围身份。已映射0/12预填及3/8记忆；旧“先Apply自动范围再切custom”的确切点击顺序与当前测试略不同，需审阅保留行为语义。
- `test_custom_range_follows_new_field` → FB30精确保留pressure范围20/144；D02 point/cell/分量。已映射。
- `test_legend_defaults_are_twenty_five` → FB37默认草稿与P `test_default_legend_three_twenty_fives_reach_real_vtk`。已映射未声明样式时title/label/thickness三项默认25、真实VTK标题/刻度字号25、色条宽×窗口像素×BarRatio=25；不是显式字号22或18的替代。
- `test_invalid_glyph_declarations` → P `test_invalid_glyph_declarations_leave_scene_unchanged`，六组原非法声明及normalizer的glyph错误保留；另外验证会话原子不变。已映射。
- `test_cone_ignores_leftover_arrow_sizes` → P `test_cone_allows_legacy_arrow_residue_and_plain_cone_uses_real_geometry`。已映射历史cone含tip_length=2仍规范化通过。
- `test_cone_glyph_apply_without_tip_sizes` → P同上真实cone几何；FB34不泄漏隐藏arrow参数。已映射。
- `test_glyph_quantity_uses_selected_field` → E/P scalar/vector真实缩放、FB34同向量转换。部分：FB34专门覆盖选同一velocity→vector；“UI选择temperature→scalar且scale_field保留”的专门命令组装断言仍需补齐或精确指认现有断言。
- `test_solid_color_apply_changes_actor` → P `test_solid_color_real_mapper_and_equal_range_atomicity`；D02。已映射红色、无field、标量映射关闭、无legend及真实actor颜色。
- `test_legend_style_shortcut_writes_current_layer` → FB28涵盖快捷legend开关；E/P涵盖色标样式与范围。部分：原快捷title字号18既提交样式又保留未Apply range_max=9的组合未直接迁移。
- `test_contour_line_width_does_not_recompute` → P同名函数；S06。已映射实际actor线宽4和filter_cache/dataset同一对象。
- `test_custom_range_allows_equal_limits` → P `test_solid_color_real_mapper_and_equal_range_atomicity`。已映射[5,5]允许、[5,4]拒绝且原子不变。
- `test_streamline_tube_style_does_not_recompute` → P `test_streamline_tube_style_does_not_reintegrate_and_legacy_stays_line`；S04。已映射tube实际多边形增加、积分结果身份、历史缺键读取。原UI主动写line/thickness1/sides8默认声明的具体断言尚未独立迁移，不能与历史缺键兼容混为一谈。
- `test_surface_lic_requires_point_vector_and_switches_remote` → P `test_lic_requires_point_vector_and_build_failure_is_atomic`、`test_lic_display_is_one_atomic_mode_transition_and_restores_prior_mode`；D06自动Local→Remote→Local。已映射真实LIC mapper与模式同事务，不先手切remote。
- `test_surface_lic_build_or_still_failure_stays_local` → P `test_lic_candidate_first_frame_failure_preserves_full_scene_and_actor`、`test_lic_object_update_display_first_frame_failure_is_atomic`、`test_lic_first_frame_vtk_error_event_is_failure`；FB40/41。已映射mapper/首帧失败与原子恢复；浏览器握手故障用组件边界注入，不能宣称已在真实网络故障中重现每一失败分支。
- `test_lic_parameters_are_saved_on_apply` → P `test_lic_scalar_coloring_keeps_direction_and_parameters_restore`保留22步/.4；D06保留20步/.3。已映射。
- `test_surface_lic_coloring_follows_scalar_field` → P同上LIC方向与着色分离、实际mapper输入；D06。已映射velocity方向不丢、temperature标量数组非恒定。
- `test_default_view_uses_paraview_light_kit_without_shadows` → P `test_default_five_lights_no_shadows_does_not_rewrite_history`；D02。已映射原五灯、无阴影pass和旧spec不回写。

### test_phys_interaction.py：27个函数

其中下列5个函数完全是纯VTK/serializer测试，**原样保留**，只去掉整个模块对旧workspace的顶层传递导入；不能为了删TrameUI连同删除：

- `test_six_handles_and_axis_rotation` → 保留原函数，5.5平面尺寸/绕Z90度法向[0,1,0]/非法plane拖动；W射线输入校验及I03真实六手柄为额外覆盖。
- `test_vector_magnitude_contour_keeps_computed_scalar` → 保留原函数，等值结果消费已计算模长、不同component不复用；S05/S06为真实显示补充。
- `test_sphere_seed_preview_and_compute_share_points` → 保留原函数，20个确定性球面种子逐点相同；S04/D05为真实积分补充。
- `test_empty_renderer_is_serialized_with_old_actor_removal` → 保留原函数，空renderer仍含背景/相机和removeViewProp；FY完整几何移除、S10级联空图窗为补充。
- `test_camera_serializer_omits_pose_unless_pushed` → 保留原函数，默认省略pose/显式push发送[9,8,7]；LS/R及I03真实轨道为补充。

其余22个旧workspace函数分别映射：

- `test_plane_helper_and_late_display_event` → P `test_saved_helper_switch_and_rebuilt_export_exclude_transient_actors`；FB37对象草稿隔离；I03。部分：旧迟到颜色事件不能写父对象的显式identity故障注入尚无同名独立测试，不以一般草稿隔离替代。
- `test_probe_candidate_and_cancel` → E `test_probe_candidate_cancel_never_registers_probe`；S07。已映射真实候选球坐标、取消不登记。
- `test_seed_preview_without_filter` → E `test_seed_preview_has_no_filter_side_effects`，line/sphere/plane三种；P `test_surface_seed_preview_reuses_scene_resolution_and_matches_committed_seeds`增加对象面；D05。已映射注记归属、缓存无副作用及surface与正式种子逐值一致。
- `test_applied_streamline_hides_seeds_without_preview` → P `test_applied_streamline_hides_actual_seeds_without_preview`、`test_streamline_tube_style_does_not_reintegrate_and_legacy_stays_line`；D05。已映射清预览后正式应用、旧预览实际撤下、seeds_visible=false及实际seed actor不可见；按钮可用性由React负责。
- `test_draft_seed_handles_are_disabled` → P `test_line_and_seed_objects_reject_forged_plane_drag`的streamline分支逐一检查line/sphere/plane种子预览无平面手柄，`test_switching_preview_kind_retires_plane_identity_and_real_handles`检查切面→种子/Probe撤下旧六手柄。后端预览事实已映射；React入口由前端专门断言承担。
- `test_plot_over_line_and_streamline_ignore_line_seed_drag` → P `test_line_and_seed_objects_reject_forged_plane_drag`两分支均拒绝伪造拖动，检查权威状态、正式线段/种子参数及候选附件不变；`test_active_plane_rejects_wrong_view_input_or_non_handle_without_changes`补别窗/别来源/辅助平面本体拒绝。API真实worker用`test_recorded_browser_plane_rays_rejected_then_normalized_replayed`验证v2无活动平面422且状态不变，合法preview后原62条射线仍逐条成功。React草稿坐标回填另由前端测试承担。
- `test_probe_apply_fills_table` → W `test_field_range_probe_line_table_and_chart`、E `test_probe_visibility_labels_are_per_view_without_pipeline_rebuild`；S07/X03。已映射真实插值与表格。
- `test_probe_pick_switch_matches_backend` → FB35点选开关/旋转退出/不保存pick_enabled；D07双模式真实射线改变坐标，S07真实插值。已映射可见开关与backend位置；关闭开关后click不提交位置的精确否定断言可保留为前端补充。
- `test_iso_slider_keeps_overrange_value` → FB36；S05。已映射超出范围文本保留，不能自动夹断原值。
- `test_iso_slider_uses_selected_field_range` → W `test_field_range_probe_line_table_and_chart`真实field_info，FB36换场更新min/max；S05。部分：旧pressure场切换后把iso值初始化到50的行为与当前保留文本政策须主agent确认；不能声称两个不同断言相同。
- `test_iso_slider_fallback_explains_invalid_range` → **待补**：缺失字段时0/1范围及解释性提示的专门React测试；现有FB36只测合法字段，不能覆盖该失败分支。
- `test_iso_slider_recomputes_range_without_rewriting_spec` → FB36精确断言只更新滑条、不发object_update；W默认值/field_info。已映射。
- `test_automatic_contour_and_legacy` → P `test_automatic_contour_values_and_conflicting_legacy_declaration`。已映射原3/6/9和values/levels冲突拒绝。
- `test_resize_keeps_six_handles` → P `test_resize_keeps_all_six_real_plane_handles`；I03。已映射真实annotation renderer含全部6个handle。
- `test_helpers_saved_and_export_has_no_transient_actors` → P `test_saved_helper_switch_and_rebuilt_export_exclude_transient_actors`。已映射save/read、helpers开关和导出重建无preview/selection/handles。
- `test_invalid_automatic_level_count` → P `test_invalid_automatic_contour_count`。已映射0/257/True/1.5拒绝。
- `test_constant_levels_and_legacy_form` → P `test_constant_contour_rejected_and_legacy_values_retained`；S06。部分：常量失败和历史values读取已映射；旧UI再应用把legacy values转换为levels/custom的命令组装细节尚未单独迁移。
- `test_seed_preview_shape_switch` → E三种独立preview、D05及P `test_same_streamline_draft_sphere_to_plane_replaces_attachment`。已映射同一草稿sphere→plane连续切换：球面多边形>100、平面恰好1个、旧actor撤下/新actor在注记层、正式spec与过滤缓存不变。
- `test_hide_seed_preview_clears_actors` → E `test_seed_preview_has_no_filter_side_effects`含preview_clear后actors空；D05。部分：旧UI“隐藏预览后Apply不重新出现”的完整按钮顺序还应由React断言承接。
- `test_plane_press_miss_does_not_lock` → FI“选择射线最近的真实手柄，忽略虚构名与未命中区域”；I03实际拖动。已映射几何miss；浏览器具体miss区域不锁的专门动作仍需主agent按I03脚本实际断言确认。
- `test_plane_visible_orbit_does_not_restore_old_camera` → 保留前述camera serializer纯测试；IG-local/IG-remote证明无手柄时真实轨道/滚轮，I03证明手柄hover/拖动，R相机push隔离；L03重连。**部分**：当前根脚本没有把“平面可见→hover→orbit/wheel→刷新仍为新camera”串成同一断言，不能将两步独立成功当成该组合覆盖。旧Trame render_cameras列表字段本身随实现退役。
- `test_plane_press_hit_only_updates_draft` → W `test_preview_presentation_and_camera_do_not_commit_science`；API真实62组射线回放；I03逐handle拖动参数变化及Apply前正式spec不变。已映射；以I03最终HTTP结果为准。

### test_phys_objects.py：3个局部旧UI依赖函数

该模块其余Scene/VTK函数不依赖旧UI，继续保留；不要整文件删除。

- `test_begin_slice_twice_keeps_one_draft` → W预览不登记、I03草稿。部分：连续begin的单草稿身份及一次推送精确次数未专门迁移，见display_updates同项。
- `test_hide_base_display_does_not_rebuild_mesh` → P `test_base_visibility_does_not_snapshot_build_or_apply`，原禁snapshot/build/apply、mapper身份和逐次显隐全部保留。已映射。
- `test_asset_tree_exposes_named_delete_icon` → 旧markup可退役：`mdi-delete-outline`、`request_delete`源码token不要求React复刻。S10必须继续真实验证删除影响、确认、级联及原文件保留；P删除空图窗为后端补充。

### test_phys_plot_over_line.py：11个函数

- `test_sample_line_count_and_arc_length` → E `test_chart_axis_csv_and_line_sampling_stay_consistent`保留11点及0/2/4弧长；W解析值；S08。已映射。
- `test_plot_over_line_object_keeps_resolution` → E同上、S08验证真实固定采样点数和正式对象类型。已映射科学部分；旧query_curve HTML的“s=”字样可退役，曲线可见性由S08承担。
- `test_plot_over_line_opens_line_chart_view` → W `test_defaults_all_scientific_tools_use_real_bounds`、E折线图窗；S08实际polyline/表格。已映射。旧 `phys-line-chart-svg` CSS类本身可退役，不能删掉真实polyline断言。
- `test_line_chart_xy_changes_series` → E `test_chart_axis_csv_and_line_sampling_stay_consistent`、`test_source_chart_update_syncs_every_bound_view_and_preserves_other_sources`；S08逐值核对。已映射换轴不重采样、多个Y列和逐窗覆盖。
- `test_line_chart_csv_columns_and_rows` → E同上真实CSV读回；W `test_csv_export_reconstructs_fixed_source_and_rejects_forgery`；S09实际下载逐值。已映射；不能用文件非空替代列/行/数值一致。
- `test_new_viewport_can_be_line_chart` → W默认值/统一commands；P `test_line_chart_constraint_and_legacy_fields_remain_readable`；I02/S08。已映射两类窗和LineChartView名称；函数末尾读旧viewportGrid.py“三维渲染/折线图”token可退役。
- `test_line_chart_tree_only_lists_plot_over_line` → FB46真实React树过滤；P `test_line_chart_constraint_and_legacy_fields_remain_readable`拒绝非采样层；S08。已映射。
- `test_plot_over_line_apply_clears_sample_fields` → FB33精确命令fields=[]；P同上保留历史fields读取与重新默认应用清空。已映射。
- `test_colorbar_and_probe_and_sample_field_markup` → 旧markup可退役：旧Vuetify attach/content_class、phys-*、menu_props和模板表达式不再是React交付要求。色标身份/Probe开关/无取样字段由FB37/35/33及D02/D07/S08承担。
- `test_legend_position_uses_plain_select` → 旧markup可退役：不继续构造旧build_ui检查Vuetify菜单/CSS。React色标位置控件及实际方向/位置由D02和LS承担；不能以纯字符串扫描验收。
- `test_analysis_icons_are_shrunk` → 旧markup可退役：旧48px/23px CSS文本与icons.py token不要求原样存在。功能入口存在及可操作由M/S/D实际按钮步骤承担；本轮没有对React图标进行旧截图逐像素比较。

### test_phys_views.py：6个函数

- `test_layers_views_and_shared_camera` → **保留原Scene测试**：8色带、opacity=.5、四窗、共享camera对象、不同单位提示及非法链接/opacity原子性；I02为真实界面补充。
- `test_window_tab_layout_sequence` → **保留原纯布局测试**：1/2/3/4窗布局矩形、name/type及CSS矩形换算；FT父分割、I02补真实行为。
- `test_create_view_links_all_windows` → **保留原Scene测试**：新增第3/4窗进入全体相机联动组；I02补真实多窗。
- `test_camera_event_does_not_rebuild_scene` → R协议相机操作/科学网格身份，I03真实相机，W科学修订不变。部分：旧UI resize/camera事件“零snapshot”计数尚未原样迁移；新v2命令会返回权威snapshot，须按“不重读来源/不重跑过滤”制定新边界，不能直接称原计数已保留。
- `test_axes_follow_main_camera` → P `test_axes_follow_actual_main_camera`保留Azimuth35/Elevation20实际轴相机position/viewUp；LS/R及I01补local/remote实际像素。
- `test_surface_lic_parameters_restore_after_reopen` → P `test_lic_scalar_coloring_keeps_direction_and_parameters_restore`、`test_lic_renderer_restore_survives_save_reopen_and_old_remote_is_conservative`；D06/X08。已映射22步/.4、真实LIC mapper及恢复元数据保存读取。

### 独立装配与包边界

- `test_standalone_api.py::test_only_physical_entry_and_api_are_published` → 原API/无平台模块/context不泄露路径断言全部保留；只更换“根最终200旧壳”断言。H03后纯API `/workspace/` 明确503且无旧HTML，React网关M01/X01验证200真前端；不能删除整函数。
- `test_standalone_api.py::test_https_entry_and_authenticated_trame_wss` → 保留真实证书/TLS、WSLink hello、认证secret、关闭会话与进程退出断言；只替换旧 `/workspace/==200` 和读旧bootstrap.js源码两项。FC的HTTPS/WS URL测试只是补充，不能代替真实TLS/WSS。
- `test_package_architecture.py::test_business_and_kernel_do_not_import_interface_or_service` → **保留并强化**无旧UI反向导入检查，不能因旧目录删除而去掉依赖方向门禁。
- `test_package_architecture.py::test_standard_package_has_all_runtime_assets` → 保留标准server wheel包、无sys.path注入、worker/例子资源和.context为空；把旧trameUI资产存在检查改为旧目录不存在且API/render runtime资源齐全。旧资产清单不是应永久保留的产品断言，测试本身不删除。

## 旧client JavaScript逐用例映射

### server/tests/client/server-files.test.cjs：3项

- “分页只加载当前目录，中文子目录和多根身份独立” → FD“完整合并分页，只有列举过的文件能成为选择”、SF及D01真实官方浏览器。部分：FD当前fixture只用单根r与英文job/result.vtk，FB27保留中文路径但不测connector分页；中文子目录/多根切换独立性的connector断言尚须补齐，不能只凭分页标题推断。
- “未知根与越界不发请求，伪造文件选择无效” → FD两条拒绝越根/目录伪装及SF服务端授权。已映射，不把仅前端拒绝当成服务器权限保护。
- “服务失败、错根、错页码和无进展分页不能变成空目录” → FD分页身份/空more、FC真实错误、SF、D01。部分：服务失败原文透出和目录listing空成功不能混淆的每一错误组合须与FD具体断言核对后再删。

### server/tests/client/workspace.test.cjs：7项

- “保存复用受控前缀、当前场景与乐观版本，输出透明参数原样交接” → FC前缀/context/固定下载；API保存和导出；X04/X06/X08。已映射能力链；透明参数原样交接由后端RGBA与独立UI字段测试分别承担，不称为同一次根浏览器透明测试。
- “未保存或保存后改变场景时拒绝导出，不启动输出任务” → frontend `workbench-behavior.test.tsx:32`仅覆盖未保存录制错误；API固定修订/FC固定身份提供相关覆盖。**待补**：未保存导出、保存后变更再导出均不启动export的直接React断言。
- “打开失败保留保存身份，并将服务校验错误返回 Trame” → FB25、FB27/44与API原子应用只是相关覆盖。**待补**：已保存A→打开B应用失败→再次保存仍指向A的确切身份序列。
- “前一个列表的迟到结果不覆盖后一个表单” → FB26。已映射实际React表单身份。
- “切换表单后正在途中的旧轮询不污染界面” → FS旧state响应隔离/FB26仅是相关边界；导出状态现在是独立常驻region，不再随Trame文件表单通道返回。部分：应按新region所有权保留“旧export任务响应不污染新export”专门测试，不能仅用会话切换代替。
- “服务器目录浏览只交接上下文与相对目录，打开与案例走独立入口” → FC只读query/原路径context、FD、SF；M02/X10。已映射。
- “服务器文件打开失败仍在当前表单显示真实错误” → FB27精确失败保留/错误原文、SF。已映射；无需把错误转换成空目录。

### server/tests/client/interaction.test.cjs：8项

- “only the initiating viewport handles movement and release” → I03当前为单活动视图六手柄；FI命中及FV释放提供相关覆盖。**待补**：两viewport同时注册tracker时只有发起窗口处理move/up的精确React事件测试。
- “plane press does not lock until server confirms” → FI ray miss/nearest与I03成功拖动。部分：新React先用真实hit_geometry本地命中，再发plane_drag，并无旧Trame确认字段；需按新协议明确“未命中不锁/命令失败释放”并补否定断言，不能把旧pendingPress字段当成业务要求。
- “rotate pan and wheel skip camera sync and plane hover” → FG modifier、IG-local/IG-remote真实轨道和I03真实hover、W无科学重算。部分：手势期间不发hover与不接受外部pose的专门事件计数尚未独立迁移。
- “axes follow local camera during orbit not only pointerup” → P实际VTK轴相机、LS序列化和I01静态方向；I03真实拖动。**待补**：vtk.js动画帧期间方向轴同步的专门前端测试或持续帧浏览器断言，不能只验证pointerup后的结果。
- “geometry scene reload does not reapply stale cameras” → 保留camera serializer省略pose测试、R相机push、FY完整状态、IG-local/IG-remote相机变更。部分：当前未在浏览器串起“几何reload后新camera保持”的专门断言；旧ready第一次/第二次计数是实现细节，可退役，但防回弹语义须保留。
- “pointer down activates the viewport under the pointer” → I02当前通过RenderView2标签click激活，FB29同样切标签；**待补**画布pointerdown激活对应视口的精确断言，不能自动等价。
- “handoff does not emit remote camera gestures” → FConn取消/握手与FV首帧迟到、FB40失败回退。**待补**：handoff等待期明确不调用远程鼠标RPC的专门事件测试。
- “syncAxes copies main camera orientation onto decoration layer” → P真实VTK轴、LS序列化仅属后端；同上“动画期间轴同步”待补vtk.js侧position/focalPoint/viewUp逐值断言。

## H03审阅结论与下一步门槛

现有E/P/W/R与React/browser脚本已经接住大量原科学、原子性和用户行为，但上面标为部分/待补的项目不能归入“完整对等”。本轮已补齐默认色标、具体重开值、空场景背景、种子附件及无效拖动的后端断言；主要剩余项是React草稿/故障身份序列、无效field解释，以及跨视口/动画期间相机和轴的否定断言；这些应在主agent给出H03实施窗口后补齐或按明确的实现语义差异审阅，**不得以删除旧测试来消除差异**。

H03实际退役时按以下顺序完成：

1. 主agent逐项审阅本清单的部分/待补项，补有意义的科学/React/事件测试；把旧框架计数与新协议性能边界的差异写明，不悄悄改成更弱断言。
2. 保留本清单列出的纯VTK、独立Scene、TLS/WSS和包架构门禁。先解除顶层旧fixture依赖，再删除已迁移的Trame函数及旧client脚本测试；不得整文件批删保留项。
3. 删除旧trameUI源码与静态mount。纯API `/workspace/` 和其子路径明确503或经已授权可信入口redirect，不能继续返回旧壳；React网关负责 `/workspace/`。上下文返回的相对workspace_url继续由网关消费。
4. 生成契约、server全部测试、React测试/严格类型/构建、wheel独立安装与无旧静态资源启动核验分别通过。测试数可能因去重改变，按保留断言清单核对，不能追求维持302这个数字。
5. 锁定最终源码再跑根浏览器全部步骤，读取report中的HTTP错误、真实像素、下载文件和固定修订；重点复验自动LIC、typed-array六手柄、导出/录制、服务器打开以及级联删除后的空图窗。全部当前结果由主agent写入最终回执。

本文及本轮映射补测没有执行H03删除。最小后端修复仅收紧公开工作台的平面拖动归属并互斥清理临时附件，旧纯Scene几何兼容仍保留；8091/193等正式服务未更新。

## H03实际退役回执

2026-11-24已完成server旧UI退役：删除`trameUI`及专属client测试，解除旧workspace fixture；保留纯VTK、Scene/layout、原objects业务和真实TLS/WSS。API-only工作台路径及子路径明确503 `frontend_not_served`；React网关单独交付完整站点。CLI输出API入口，去除trame-vuetify专属检查与依赖声明，没有重装共享环境。

完整后端218项通过。按精确pytest node ID计算，退役前317项中保留208、移除109个旧UI参数化用例，新增10个真实field_info范围/默认值边界；不能把减少用例数当作功能完成。90个旧UI函数移除，9个纯计算/布局函数体hash逐字保留（参数化11项）；其余155个既有函数体不变，3个装配/架构函数只调整静态壳契约。源外证据根中的`h03-function-diff.json`、`h03-test-id-diff.json`及`h03-server-suite-218.log`保留精确清单。新headless parity当前73项，与equivalence、workbench、协议及前端行为共同承接原功能。

此前待补的后端行为已增加精确断言：默认色标title/label/thickness及真实字体25；保存重开label18/length.4；删除最后对象后改背景；正式种子actor隐藏且无候选；sphere→plane附件替换；流线/线采样不挂平面手柄且伪造拖动拒绝；跨input/view错误归属拒绝。统一plane_drag现要求真实活动Slice/Clip预览，原62条合法射线数值不变。

前端已补直接React事件/命令断言：未保存与保存后变更禁止输出；打开B失败仍保留A保存身份；同输入重复begin只留一份草稿；两viewport仅发起窗口拖动；Local逐动画帧方向轴；握手未ready不发远端鼠标；过期camera回读不覆盖新方向；无效field解释；同字段越界保持、换字段越界按后端default_value跟随、用户后输值不被迟到结果覆盖。临时预览已有显示/隐藏，隐藏后编辑或Apply不复活，正式streamline不挂候选预览。前端组件边界与真实网络/GPU边界分别记录，不混称。

旧实现的零snapshot/Trame push次数属于已退役通信层，现以不重读来源、不重跑不变过滤和权威修订/实例身份断言保留科学性能边界。HTTP已经确认的业务事实不因浏览器WS送达失败撤回；重连回读权威状态。LIC首次显示失败仅用该次原子提交精确revision补偿，发生后续修改则409并停止，不盲重放。这两处不能声称与旧Trame内部计数/推送回滚逐字相同。

最终从源码外安装副本经生产静态站点执行的浏览器回执，以及正式入口是否获授权采用，统一以本目录README及feature-status为准；本清单不把正式发布或未测平台标为通过。
