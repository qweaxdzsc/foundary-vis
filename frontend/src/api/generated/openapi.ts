export interface paths {
    "/": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 跳转至工作台入口
         * @description 稳定入口交给前端部署边界，后端本身不伪装可用工作台。
         */
        get: operations["home__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/access-contexts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 申请或更新当前用户的VIS授权
         * @description 由VIS核验宿主登录及项目任务访问，服务端生成context，随后另行创建session。
         */
        post: operations["request_access_api_access_contexts_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/access-contexts/{context_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /**
         * 撤销自己的VIS授权与会话
         * @description 撤销仅影响该context，已有HTTP与WS均不能继续使用。
         */
        delete: operations["revoke_access_api_access_contexts__context_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/artifacts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 列出已上传资产
         * @description 列出当前实例/用户已上传的可视化资产。
         */
        get: operations["list_meshes_api_artifacts_get"];
        put?: never;
        /**
         * 上传可视化文件
         * @description 流式接收并校验上传文件；支持独立 OSS 前缀、全格式与 VTM/PVD 复合文件。
         */
        post: operations["upload_meshes_api_artifacts_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/bootstrap": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 获取默认启动上下文
         * @description 向独立浏览器交接启动时绑定的不透明上下文。
         */
        get: operations["bootstrap_api_bootstrap_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/capabilities": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 查询业务与渲染能力
         * @description 声明产品业务能力与渲染限制，不等同于VTK/EGL健康检查。
         */
        get: operations["capabilities_api_capabilities_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/contexts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 登记可信用户与目录权限
         * @description 仅可信宿主持控制凭据注册用户目录，返回定向交付的工作台能力。
         */
        post: operations["register_context_api_contexts_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/contexts/{identity}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 读取授权上下文摘要
         * @description 只公开来源身份和保存作用域，不暴露机器路径。
         */
        get: operations["context_summary_api_contexts__identity__get"];
        put?: never;
        post?: never;
        /**
         * 可信控制方撤销指定VIS授权
         * @description 仅服务器控制令牌可以撤销其他用户的授权，旧会话同时释放。
         */
        delete: operations["revoke_trusted_context_api_contexts__identity__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/examples": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 列出内置案例
         * @description 提供独立案例清单，不混入上传或服务器来源。
         */
        get: operations["examples_api_examples_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/formats": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 列出支持的文件格式
         * @description 格式配置不含路径或权限，只读公开。
         */
        get: operations["formats_api_formats_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 检查后端存活
         * @description 只报告独立工作台进程可用，不初始化平台示例目录。
         */
        get: operations["health_api_health_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/job-results": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 列出授权任务的作业产物
         * @description 列出当前任务的作业产物：宿主模式现场按需读取Control授权任务的作业目录，否则读取可信宿主显式索引；不从前端路径推导权限。
         */
        get: operations["list_job_results_api_job_results_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/job-results/summary": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 列出授权任务的作业产物轻量摘要
         * @description 按版本与作业返回支持文件总数及格式大类计数，供红点计数与首屏懒加载使用。
         */
        get: operations["list_job_results_summary_api_job_results_summary_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 列出当前上下文的存活工作区
         * @description 按上下文列出存活物理场会话摘要，供外部接入用户当前工作区。
         */
        get: operations["list_sessions_api_phys_sessions_get"];
        put?: never;
        /**
         * 创建可视化工作区
         * @description 建立独立工作区，可显式提供配置或按需从 OSS 恢复当前任务共享工作区。
         */
        post: operations["create_session_api_phys_sessions_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions/{identity}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 读取工作区权威状态
         * @description 断线恢复读取权威快照与任务编辑锁状态，不依赖浏览器控件。
         */
        get: operations["session_state_api_phys_sessions__identity__get"];
        put?: never;
        post?: never;
        /**
         * 关闭可视化工作区
         * @description 显式关闭工作区。
         */
        delete: operations["close_api_phys_sessions__identity__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions/{identity}/commands": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 执行统一业务命令
         * @description 旧调用保持原结果，v2使用唯一业务事务和可查询请求身份。
         *
         *     chart_update是源级轴设置，更新采样对象和所有引用该源的折线图窗；
         *     view仅表示调用上下文，在三维视图属性区调用也会同步图窗。
         *     view_update(settings.chart)只覆盖指定图窗，不修改采样源或其他图窗；
         *     后续显式chart_update会再次统一该源全部图窗。换轴不重算采样点。
         */
        post: operations["command_api_phys_sessions__identity__commands_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions/{identity}/commands/batch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 执行批处理事务命令
         * @description 在单次事务中编排文件加载、三维对象构建与工作台界面更新，修订号按批合并递增。
         */
        post: operations["batch_commands_api_phys_sessions__identity__commands_batch_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions/{identity}/examples": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 导入指定内置案例
         * @description 用户明确选择后才将案例加入当前工作区。
         */
        post: operations["import_example_api_phys_sessions__identity__examples_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions/{identity}/files": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 原位打开服务器结果文件
         * @description 把授权目录内的结果文件原位加载到当前工作区。
         */
        post: operations["open_file_api_phys_sessions__identity__files_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions/{identity}/heartbeat": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 维持工作区租约与任务编辑锁续期
         * @description 活动页面刷新租约并顺带续约任务单人锁；关闭页面或空闲 30 秒自动刷盘释锁。
         */
        post: operations["heartbeat_api_phys_sessions__identity__heartbeat_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions/{identity}/job-imports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 批量追加作业产物
         * @description 统一业务门面原子加载，失败保留原工作台，成功回读来源身份。
         */
        post: operations["import_jobs_api_phys_sessions__identity__job_imports_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions/{identity}/job-imports/{request_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 查询作业导入回执
         * @description 请求结果未知时只查询，不自动重复发起导入。
         */
        get: operations["job_import_receipt_api_phys_sessions__identity__job_imports__request_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions/{identity}/queries": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 执行只读科学查询
         * @description 查询复用同一场景，不允许夹带写入命令。
         */
        post: operations["query_api_phys_sessions__identity__queries_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions/{identity}/render": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 实时抓帧导出当前会话画面
         * @description 只读无头抓帧接口，用于快速获取后端实时渲染画面，临时相机覆盖后自动恢复。
         */
        post: operations["render_session_image_api_phys_sessions__identity__render_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions/{identity}/render-connections": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 申请视图渲染连接
         * @description 只对验证过的上下文、会话和业务视图发连接资料。
         */
        post: operations["render_connection_api_phys_sessions__identity__render_connections_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions/{identity}/sources": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 加载已上传网格
         * @description 独立应用选择登记资产，宿主来源必须经过宿主控制通道。
         */
        post: operations["append_registered_api_phys_sessions__identity__sources_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions/{identity}/workspace-ui": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * 同步工作台布局与非三维数据窗口状态
         * @description 独立界面状态同步通道，与三维渲染同步链物理隔离。
         */
        put: operations["update_workspace_ui_api_phys_sessions__identity__workspace_ui_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions/{identity}/workspace/lock": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 申请、续约或接管任务唯一编辑锁
         * @description Studio 与独立页共用的任务级单人编辑租约锁控制接口。
         */
        post: operations["workspace_lock_api_phys_sessions__identity__workspace_lock_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions/{identity}/workspace/release": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 完成编辑：先刷盘再释放任务编辑锁
         * @description 用户点击「完成编辑」或退出页面时主动刷盘并释放单人编辑锁。
         */
        post: operations["workspace_release_api_phys_sessions__identity__workspace_release_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions/{identity}/workspace/restore": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 同步当前会话至 OSS 任务工作区最新或指定修订
         * @description 浏览态用户收到协作者保存新版本提醒后，一键刷新加载最新已保存工作区。
         */
        post: operations["workspace_restore_api_phys_sessions__identity__workspace_restore_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/sessions/{identity}/workspace/save": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 将当前工作区快照落盘至 OSS 任务修订
         * @description 供前端防抖、maxWait、30s 周期兜底、切页 keepalive 与显式保存调用的 OSS 落盘接口。
         */
        post: operations["workspace_save_api_phys_sessions__identity__workspace_save_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/phys/view/{context_id}/{identity}/{path}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 访问会话渲染资源
         * @description 提供受上下文约束的 Trame 页面和静态资源。
         */
        get: operations["render_http_get"];
        put?: never;
        /**
         * 访问会话渲染资源
         * @description 提供受上下文约束的 Trame 页面和静态资源。
         */
        post: operations["render_http_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/server-files": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 浏览服务器目录
         * @description 浏览本上下文获授权的服务器目录，拒绝任意机器路径。
         */
        get: operations["browse_files_api_server_files_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/server-files/locate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 定位服务器文件或目录
         * @description 定位当前用户授权内的完整文件或目录路径，后续打开仍使用根身份。
         */
        get: operations["locate_file_api_server_files_locate_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/server-files/media": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 流式读取受控图片或视频
         * @description 按授权根输出受控媒体字节流，与同源 Cookie/Fetch Metadata 鉴权无缝兼容。
         */
        get: operations["media_stream_api_server_files_media_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/server-files/media-meta": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 读取受控图片或视频元信息
         * @description 按授权根探测图片或视频元信息，不暴露服务器绝对路径。
         */
        get: operations["media_meta_api_server_files_media_meta_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/server-files/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 预览服务器或已上传数据文件
         * @description 按授权根读取数据文件的一页；越权、格式不支持或参数无效由全局处理转成错误响应。
         */
        get: operations["preview_file_api_server_files_preview_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/server-files/tensor": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 按维度映射切片多维数组
         * @description 读取授权根内数组文件，按维度映射返回切片。
         */
        get: operations["tensor_file_api_server_files_tensor_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/task-workspace": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 查询任务级共享工作区摘要与锁状态
         * @description Studio 嵌入页与独立页入口统一调用本接口，探测当前任务是否已有可继续的 OSS 工作区及锁占用状态。
         */
        get: operations["read_task_workspace_api_task_workspace_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/task-workspace/data": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 读取自动保存的媒体或表格分页
         * @description 不允许用户提交服务端路径，只读经过重新授权的修订成员。
         */
        get: operations["read_workspace_data_api_task_workspace_data_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/task-workspace/files/{file_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 按当前任务清单中的版本引用下载原件或附属文件
         * @description 重新校验清单及版本。续传不允许混合不同文件版本。
         */
        get: operations["download_task_file_api_task_workspace_files__file_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/task-workspace/operations/{request_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 按原请求编号查询委托批处理回执
         * @description 无需原会话、编辑锁或源文件。仅 completed 表示已有持久修订。
         */
        get: operations["read_batch_operation_api_task_workspace_operations__request_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/task-workspace/surface": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 读取已授权的网格或派生对象表面
         * @description 只读投影固定对象，既不打开工作台也不保存导出。
         */
        post: operations["read_surface_api_task_workspace_surface_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/visualizations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 列出已保存可视化配置
         * @description 列出独立工作台的已保存配置。
         */
        get: operations["list_configurations_api_visualizations_get"];
        put?: never;
        /**
         * 保存可视化配置
         * @description 来源身份校验后保存当前三维配置。
         */
        post: operations["save_configuration_api_visualizations_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/visualizations/{visualization_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 读取可视化配置修订
         * @description 读取固定修订；不创建报告表现或重新推荐方法。
         */
        get: operations["read_configuration_api_visualizations__visualization_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/visualizations/{visualization_id}/exports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 创建固定修订输出任务
         * @description 显式生成固定修订输出。
         */
        post: operations["export_task_visualization_api_visualizations__visualization_id__exports_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/visualizations/{visualization_id}/exports/{export_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 查询输出任务状态
         * @description 输出状态与保存修订独立。
         */
        get: operations["export_status_api_visualizations__visualization_id__exports__export_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/visualizations/{visualization_id}/exports/{export_id}/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 取消输出任务
         * @description 取消任务输出。
         */
        post: operations["cancel_export_api_visualizations__visualization_id__exports__export_id__cancel_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/visualizations/{visualization_id}/exports/{export_id}/files/{name}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 下载已提交输出文件
         * @description 只下载成功清单中的文件，禁止任意路径访问。
         */
        get: operations["download_export_api_visualizations__visualization_id__exports__export_id__files__name__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/visualizations/{visualization_id}/recordings": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * 保存浏览器录制视频
         * @description 显式录制上传到当前任务。
         */
        post: operations["upload_recording_api_visualizations__visualization_id__recordings_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/workspace": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 提示使用独立React前端
         * @description 前端由独立React部署提供；误连纯API入口时明确报告不可用。
         */
        get: operations["frontend_not_served_workspace_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/workspace/{path}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * 提示使用独立React前端
         * @description 前端由独立React部署提供；误连纯API入口时明确报告不可用。
         */
        get: operations["frontend_not_served_workspace__path__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /**
         * AccessContextRequest
         * @description Studio只声明当前导航，不提交用户名、角色、目录或输出路径。
         */
        AccessContextRequest: {
            /**
             * Context Id
             * @description 显式切换任务时复用自己的上下文，保留已导入场景；首次申请省略。
             */
            context_id?: string | null;
            /**
             * Project Id
             * @description Control中当前项目标识，VIS服务端核验访问权。
             */
            project_id: string;
            /**
             * Task Id
             * @description 当前任务标识，必须属于该项目。
             */
            task_id: string;
        };
        /**
         * AccessContextResponse
         * @description 服务端签发的VIS授权摘要，不暴露路径、Cookie或内部凭据。
         */
        AccessContextResponse: {
            /**
             * Context Id
             * @description VIS生成的不透明授权标识，仍需当前登录凭据，不是登录令牌。
             */
            context_id: string;
            /**
             * Expires At
             * @description 授权到期Unix秒数；到期需要重新申请。
             */
            expires_at: number;
            /**
             * Target
             * @description 当前project_id、task_id、VIS持久写入权限writable，以及file_sources_configured：作业根下该任务目录是否存在（false时Studio提示目录不存在）。
             */
            target: {
                [key: string]: unknown;
            };
            /**
             * Username
             * @description 从Control核验得到的用户标识。
             */
            username: string;
        };
        /**
         * ActiveSessionItem
         * @description 当前授权上下文下的单个存活物理场会话摘要（不含渲染连接密钥）。
         */
        ActiveSessionItem: {
            /**
             * Last Active Seconds Ago
             * @description 距离最近一次心跳或操作经过的秒数。
             */
            last_active_seconds_ago: number;
            /**
             * Presentation Revision
             * @description 瞬态呈现修订号。
             */
            presentation_revision: number;
            /**
             * Scene Revision
             * @description 科学场景修订号。
             */
            scene_revision: number;
            /**
             * Session Id
             * @description 会话唯一标识。
             */
            session_id: string;
            /**
             * Source Count
             * @description 当前场景已加载三维来源数量。
             */
            source_count: number;
            /**
             * Status
             * @description 会话存活状态。
             * @constant
             */
            status: "ready";
            /**
             * Ui Revision
             * @description 工作台界面状态修订号。
             */
            ui_revision: number;
            /**
             * View Count
             * @description 当前场景已打开三维/折线视图数量。
             */
            view_count: number;
        };
        /**
         * ActiveSessionList
         * @description 当前授权上下文下的存活会话列表。
         */
        ActiveSessionList: {
            /**
             * Items
             * @description 按最近活跃时间倒序排列的存活会话摘要。
             */
            items?: components["schemas"]["ActiveSessionItem"][];
        };
        /**
         * ApplyCommand
         * @description 应用完整科学场景配置（apply）
         */
        ApplyCommand: {
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "apply";
            /** @description 完整科学场景配置。 */
            spec: components["schemas"]["SceneSpec"];
        };
        /**
         * BatchCommandRequest
         * @description v2 强类型批处理事务请求：支持步骤别名引用、默认值合并、幂等重放与原子回滚。
         */
        BatchCommandRequest: {
            /**
             * Atomicity
             * @description 失败策略：rollback 任一步失败整批回滚且修订号不变；best_effort 保留已完成步骤。
             * @default rollback
             * @enum {string}
             */
            atomicity: "rollback" | "best_effort";
            /**
             * Commands
             * @description 有序步骤列表（1~50 步）；每步含 operation、可选 as 别名及对应命令参数，支持 $alias.source_id/id/view_id/asset_key 引用。
             */
            commands: {
                [key: string]: components["schemas"]["JsonValue"];
            }[];
            /**
             * Context Id
             * @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。
             */
            context_id: string;
            /**
             * Expected Scene Revision
             * @description 可选预期科学场景修订号；不匹配时返回 409 冲突。
             */
            expected_scene_revision?: number | null;
            /** Expected Workspace Revision */
            expected_workspace_revision?: number | null;
            /**
             * Fencing Token
             * @description 当前编辑锁单调栅栏令牌（可选）。
             */
            fencing_token?: number | null;
            /**
             * Protocol Version
             * @description 批处理仅支持 v2 协议，强制具备请求防重与修订校验能力。
             * @default 2
             * @constant
             */
            protocol_version: 2;
            /**
             * Request Id
             * @description 调用方生成的稳定请求标识，重试时返回同一幂等结果。
             */
            request_id: string;
        };
        /**
         * BatchOperationStatus
         * @description 批处理持久化结果，只有完成状态携带工作区修订与命令别名。
         */
        BatchOperationStatus: {
            /** Aliases */
            aliases?: {
                [key: string]: unknown;
            } | null;
            /** Applied Count */
            applied_count?: number | null;
            /** Atomicity */
            atomicity?: string | null;
            /** Objects */
            objects?: {
                [key: string]: unknown;
            }[] | null;
            /** Protocol Version */
            protocol_version?: number | null;
            /** Request Id */
            request_id: string;
            /** Rolled Back */
            rolled_back?: boolean | null;
            /** Scene Revision */
            scene_revision?: number | null;
            /**
             * Status
             * @enum {string}
             */
            status: "none" | "running" | "completed" | "failed";
            /** Workspace Revision */
            workspace_revision?: number | null;
        };
        /** Body_upload_meshes_api_artifacts_post */
        Body_upload_meshes_api_artifacts_post: {
            /**
             * Files
             * @description 待上传的文件列表（支持单文件、多文件或保留相对路径的文件夹上传）。
             */
            files: string[];
            /**
             * Relative Paths
             * @description 可选相对路径清单（与 files 一一对应，用于保留文件夹结构以支持 VTM/PVD 多文件联动）。
             */
            relative_paths?: string[] | null;
        };
        /**
         * Camera
         * @description 两种渲染模式共用的规范化相机。
         */
        Camera: {
            /**
             * Clipping Range
             * @description 相机近、远裁剪距离。
             */
            clipping_range?: number[] | null;
            /**
             * Focal Point
             * @description 相机观察焦点的三维世界坐标。
             */
            focal_point?: number[] | null;
            /**
             * Parallel Projection
             * @description 是否使用平行投影；false表示透视投影。
             */
            parallel_projection?: boolean | null;
            /**
             * Parallel Scale
             * @description 平行投影的半高度尺度。
             */
            parallel_scale?: number | null;
            /**
             * Position
             * @description 三维世界坐标；用于相机时表示相机位置，用于Probe时表示采样点。
             */
            position?: number[] | null;
            /**
             * View Angle
             * @description 透视相机视角，单位为度。
             */
            view_angle?: number | null;
            /**
             * View Up
             * @description 相机向上方向向量。
             */
            view_up?: number[] | null;
        } & {
            [key: string]: unknown;
        };
        /**
         * CameraCommand
         * @description 设置相机姿态或标准方向（camera）
         */
        CameraCommand: {
            /** @description 完整相机姿态、投影、尺度和裁剪设置。 */
            camera?: components["schemas"]["Camera"] | null;
            /**
             * Direction
             * @description 相机标准方向、窗口分割方向或播放方向，取值见当前操作枚举。
             */
            direction?: ("+x" | "-x" | "+y" | "-y" | "+z" | "-z" | "iso") | null;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "camera";
            /**
             * View
             * @description 业务视图编号；显隐及视图设置只作用于指定窗口。
             */
            view?: number | null;
        };
        /**
         * ChartSettings
         * @description 已验证数据列的图表映射。
         */
        ChartSettings: {
            /**
             * Source
             * @description 图表的数据源对象标识。
             */
            source?: string | null;
            /**
             * X Array
             * @description 横轴数据列名，默认arc_length弧长。
             * @default arc_length
             */
            x_array: string;
            /**
             * Y Arrays
             * @description 纵轴数据列名列表。
             */
            y_arrays?: string[];
        };
        /**
         * ChartUpdateCommand
         * @description 更新采样源及其图窗坐标轴（chart_update）
         */
        ChartUpdateCommand: {
            /** @description 折线图数据源及横纵轴列设置。 */
            chart: components["schemas"]["ChartSettings"];
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id: string;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "chart_update";
            /**
             * View
             * @description 业务视图编号；显隐及视图设置只作用于指定窗口。
             */
            view?: number | null;
        };
        /**
         * ContextGrant
         * @description 可信调用方为单次工作台授权，浏览器不得自行登记目录。
         */
        ContextGrant: {
            /**
             * Bindings
             * @description 资源引用到真实存储的可信绑定，仅供后端解析。
             */
            bindings?: {
                [key: string]: unknown;
            }[];
            /**
             * File Roots
             * @description 本次允许浏览的目录清单，根标识映射到name/path。省略继承环境默认，空对象禁止浏览；覆盖而非追加。
             */
            file_roots?: {
                [key: string]: unknown;
            };
            /**
             * Job Results
             * @description 可信宿主授权的作业产物索引，包含项目任务版本作业及根身份和相对文件名；不得由普通浏览器登记。
             */
            job_results?: {
                [key: string]: unknown;
            }[];
            /**
             * Scope
             * @description 保存和输出作用域，包含root及项目、任务身份；由可信宿主指定，不向普通浏览器开放登记权限。
             */
            scope?: {
                [key: string]: unknown;
            };
            /**
             * Sources
             * @description 初始受控网格来源清单；空列表创建空工作区。
             */
            sources?: {
                [key: string]: unknown;
            }[];
            /**
             * Username
             * @description 可信调用方提供的用户标识；本字段本身不是登录凭据。
             */
            username: string;
        };
        /**
         * DatasetFieldMetadata
         * @description 数据画像中的真实数组名、归属、分量数和数值范围。
         */
        DatasetFieldMetadata: {
            /**
             * Association
             * @description 数组或实体归属：point表示网格点，cell表示网格单元。
             * @enum {string}
             */
            association: "point" | "cell";
            /**
             * Component
             * @description 分量编号，或magnitude表示向量模。
             */
            component?: number | "magnitude" | null;
            /**
             * Components
             * @description 数组分量数。
             */
            components: number;
            /**
             * Name
             * @description 对象或文件的显示名称。
             */
            name: string;
            /**
             * Range
             * @description 有效数据数值范围；没有有效范围时为null。
             */
            range?: number[] | null;
        } & {
            [key: string]: unknown;
        };
        /**
         * DatasetProfile
         * @description 无完整数组的真实数据画像。
         */
        DatasetProfile: {
            /**
             * Bounds
             * @description 轴对齐包围盒，顺序为xmin/xmax/ymin/ymax/zmin/zmax。
             */
            bounds: number[];
            /**
             * Cells
             * @description 网格单元总数。
             */
            cells: number;
            /**
             * Dimension
             * @description 网格的拓扑维度。
             */
            dimension: number;
            /**
             * Fields
             * @description 可用物理量的元数据列表，含数组名、归属、分量数与范围，不包含完整数组。
             */
            fields: components["schemas"]["DatasetFieldMetadata"][];
            /**
             * Points
             * @description 网格点总数。
             */
            points: number;
        } & {
            [key: string]: unknown;
        };
        /**
         * DeletePreviewCommand
         * @description 查看删除影响范围（delete_preview）
         */
        DeletePreviewCommand: {
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id: string;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "delete_preview";
        };
        /**
         * DisplayCommand
         * @description 设置当前对象当前视图的显示属性（display）
         */
        DisplayCommand: {
            /**
             * Color
             * @description 颜色映射、范围、色标等显示设置。
             */
            color?: {
                [key: string]: components["schemas"]["JsonValue"];
            } | null;
            /** @description 物理量引用，包含数组名、点/单元归属和分量。 */
            field?: components["schemas"]["FieldReference"] | null;
            /**
             * Helpers
             * @description 当前对象的辅助平面、流线种子等附件显示设置。
             */
            helpers?: {
                [key: string]: components["schemas"]["JsonValue"];
            } | null;
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id: string;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "display";
            /**
             * Style
             * @description 表面、线框、透明度、线宽等显示属性。
             */
            style?: {
                [key: string]: components["schemas"]["JsonValue"];
            } | null;
            /**
             * View
             * @description 业务视图编号；显隐及视图设置只作用于指定窗口。
             */
            view: number;
            /**
             * Visible
             * @description 当前对象在目标视图中的可见状态，不向父子对象传播。
             */
            visible?: boolean | null;
        };
        /**
         * EntityCommand
         * @description 读取点或单元数值（entity）
         */
        EntityCommand: {
            /**
             * Association
             * @description 数组或实体归属：point表示网格点，cell表示网格单元。
             * @enum {string}
             */
            association: "point" | "cell";
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id: number;
            /**
             * Input
             * @description 输入科学对象或来源的标识，不是文件路径。
             */
            input: string;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "entity";
        };
        /**
         * ExampleOpen
         * @description 案例只能通过包内稳定身份选择。
         */
        ExampleOpen: {
            /**
             * Context Id
             * @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。
             */
            context_id: string;
            /**
             * Example Id
             * @description 内置案例标识，先通过案例列表查询。
             */
            example_id: string;
            /**
             * Fencing Token
             * @description 当前编辑锁栅栏令牌（可选）。
             */
            fencing_token?: number | null;
        };
        /**
         * ExportFile
         * @description 已提交输出文件的名称、字节数和内容摘要。
         */
        ExportFile: {
            /**
             * Name
             * @description 对象或文件的显示名称。
             */
            name: string;
            /**
             * Sha256
             * @description 已提交文件的SHA-256内容摘要。
             */
            sha256: string;
            /**
             * Size
             * @description 文件字节数。
             */
            size: number;
        } & {
            [key: string]: unknown;
        };
        /**
         * ExportJob
         * @description 保存修订下的输出清单，保留历史额外字段且不虚构缺省进度。
         */
        ExportJob: {
            /**
             * Content Hash
             * @description 固定配置修订的内容摘要。
             */
            content_hash: string;
            /**
             * Error
             * @description 失败原因；未失败时可省略或为null。
             */
            error?: string | null;
            /**
             * Export Id
             * @description 输出任务标识。
             */
            export_id: string;
            /**
             * Files
             * @description 已成功提交的输出文件清单。
             */
            files: components["schemas"]["ExportFile"][];
            /**
             * Format
             * @description 文件或输出格式。
             */
            format: string;
            /** @description 输出任务帧进度；未提供时不虚构百分比。 */
            progress?: components["schemas"]["ExportProgress"] | null;
            /**
             * Revision
             * @description 固定配置修订号；读取时省略表示最新修订。
             */
            revision: number;
            /**
             * Status
             * @description 当前状态，具体可选值见枚举。
             * @enum {string}
             */
            status: "running" | "succeeded" | "failed" | "canceled";
            /**
             * Visualization Id
             * @description 已保存的可视化配置标识。
             */
            visualization_id: string;
        } & {
            [key: string]: unknown;
        };
        /**
         * ExportProgress
         * @description 生产器已经完成的帧数与计划总数，进度不是单个百分比数值。
         */
        ExportProgress: {
            /**
             * Completed
             * @description 已完成的输出帧数。
             */
            completed: number;
            /**
             * Total
             * @description 计划输出的总帧数。
             */
            total: number;
        } & {
            [key: string]: unknown;
        };
        /**
         * FieldReference
         * @description 标量/向量字段的归属和分量身份。
         */
        FieldReference: {
            /**
             * Association
             * @description 数组或实体归属：point表示网格点，cell表示网格单元。
             * @default point
             * @enum {string}
             */
            association: "point" | "cell";
            /**
             * Component
             * @description 分量编号，或magnitude表示向量模。
             * @default magnitude
             */
            component: number | "magnitude";
            /**
             * Name
             * @description 对象或文件的显示名称。
             */
            name: string;
        } & {
            [key: string]: unknown;
        };
        /**
         * FileOpen
         * @description 浏览器只提交授权根身份及相对文件名。
         */
        FileOpen: {
            /**
             * Block
             * @description 复合数据中的块序号，从0开始；省略按原读取逻辑选择。
             */
            block?: number | null;
            /**
             * Context Id
             * @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。
             */
            context_id: string;
            /**
             * Fencing Token
             * @description 当前编辑锁栅栏令牌（可选）。
             */
            fencing_token?: number | null;
            /**
             * Path
             * @description 授权根内的相对文件路径；不接受任意服务器绝对路径。
             */
            path: string;
            /**
             * Root Id
             * @description 授权目录根标识，不是服务器绝对路径；留空使用当前上下文的首个可用根。
             */
            root_id: string;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /**
         * JobImport
         * @description 一次明确选择的已授权作业产物。
         */
        JobImport: {
            /**
             * Artifact Ids
             * @description 从当前授权作业索引选中的产物身份；数量不设上限。
             */
            artifact_ids: string[];
            /**
             * Context Id
             * @description 与会话相同的可信上下文。
             */
            context_id: string;
            /**
             * Fencing Token
             * @description 当前编辑锁栅栏令牌（可选）。
             */
            fencing_token?: number | null;
            /**
             * Request Id
             * @description 本次导入意图的唯一身份，重放不会重复追加。
             */
            request_id: string;
        };
        JsonValue: unknown;
        /**
         * LinkViewsCommand
         * @description 设置相机联动组（link_views）
         */
        LinkViewsCommand: {
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "link_views";
            /**
             * Views
             * @description 相关视图编号列表或逐视图设置，具体结构由当前模型定义。
             */
            views: number[];
        };
        /**
         * ObjectCopyCommand
         * @description 复制对象配置（object_copy）
         */
        ObjectCopyCommand: {
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id: string;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "object_copy";
        };
        /**
         * ObjectCreateCommand
         * @description 创建分析对象（object_create）
         */
        ObjectCreateCommand: {
            /** @description 折线图数据源及横纵轴列设置。 */
            chart?: components["schemas"]["ChartSettings"] | null;
            /**
             * Display
             * @description 创建或更新对象时一并提交的显示草稿。
             */
            display?: {
                [key: string]: components["schemas"]["JsonValue"];
            } | null;
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id?: string | null;
            /**
             * Input
             * @description 输入科学对象或来源的标识，不是文件路径。
             */
            input: string;
            /**
             * Name
             * @description 对象或文件的显示名称。
             */
            name?: string | null;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "object_create";
            /**
             * Parameters
             * @description 所属算法的参数映射，例如Slice的origin/normal、流线的种子与积分设置。
             */
            parameters?: {
                [key: string]: components["schemas"]["JsonValue"];
            } | null;
            /**
             * Type
             * @description 分析对象类型，例如slice切面、clip剖切、glyph矢量、streamline流线、isosurface等值面、contour等高线。
             * @enum {string}
             */
            type: "surface" | "slice" | "clip" | "glyph" | "streamline" | "isosurface" | "contour" | "plot_over_line";
            /**
             * Use Defaults
             * @description 为真时先基于输入数据集包围盒与物理量生成后端科学默认值，再合并显式传入的局部参数。
             */
            use_defaults?: boolean | null;
            /**
             * View
             * @description 业务视图编号；显隐及视图设置只作用于指定窗口。
             */
            view?: number | null;
        };
        /**
         * ObjectDeleteCommand
         * @description 删除对象及可选依赖（object_delete）
         */
        ObjectDeleteCommand: {
            /**
             * Cascade
             * @description 是否同时删除依赖对象；删除不移除原始资源文件。
             */
            cascade?: boolean | null;
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id: string;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "object_delete";
        };
        /**
         * ObjectRenameCommand
         * @description 重命名对象（object_rename）
         */
        ObjectRenameCommand: {
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id: string;
            /**
             * Name
             * @description 对象或文件的显示名称。
             */
            name: string;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "object_rename";
        };
        /**
         * ObjectUpdateCommand
         * @description 更新分析对象参数（object_update）
         */
        ObjectUpdateCommand: {
            /** @description 折线图数据源及横纵轴列设置。 */
            chart?: components["schemas"]["ChartSettings"] | null;
            /**
             * Display
             * @description 创建或更新对象时一并提交的显示草稿。
             */
            display?: {
                [key: string]: components["schemas"]["JsonValue"];
            } | null;
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id: string;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "object_update";
            /**
             * Parameters
             * @description 所属算法的参数映射，例如Slice的origin/normal、流线的种子与积分设置。
             */
            parameters: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /**
             * View
             * @description 业务视图编号；显隐及视图设置只作用于指定窗口。
             */
            view?: number | null;
        };
        /**
         * PickCommand
         * @description 沿射线拾取实体（pick）
         */
        PickCommand: {
            /**
             * Association
             * @description 数组或实体归属：point表示网格点，cell表示网格单元。
             * @default cell
             * @enum {string}
             */
            association: "point" | "cell";
            /**
             * Input
             * @description 输入科学对象或来源的标识，不是文件路径。
             */
            input: string;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "pick";
            /**
             * Ray
             * @description 拾取射线的两个三维世界坐标点。
             */
            ray: number[][];
        };
        /**
         * PipelineNode
         * @description 科学计算对象与开放但JSON可描述的算法参数。
         */
        PipelineNode: {
            /** @description 折线图数据源及横纵轴列设置。 */
            chart?: components["schemas"]["ChartSettings"] | null;
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id: string;
            /**
             * Input
             * @description 输入科学对象或来源的标识，不是文件路径。
             */
            input: string;
            /**
             * Name
             * @description 对象或文件的显示名称。
             */
            name?: string | null;
            /**
             * Parameters
             * @description 所属算法的参数映射，例如Slice的origin/normal、流线的种子与积分设置。
             */
            parameters?: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /**
             * Type
             * @description 分析对象类型，例如slice切面、clip剖切、glyph矢量、streamline流线、isosurface等值面、contour等高线。
             * @enum {string}
             */
            type: "surface" | "slice" | "clip" | "glyph" | "streamline" | "isosurface" | "contour" | "plot_over_line";
        } & {
            [key: string]: unknown;
        };
        /**
         * PlaneDragCommand
         * @description 预览辅助平面拖动（plane_drag）
         */
        PlaneDragCommand: {
            /**
             * Bounds
             * @description 轴对齐包围盒，顺序为xmin/xmax/ymin/ymax/zmin/zmax。
             */
            bounds?: number[] | null;
            /**
             * End
             * @description 拖动当前拾取射线，包含两个世界坐标点。
             */
            end: number[][];
            /**
             * Handle
             * @description 命中的辅助平面平移轴或旋转环标识。
             */
            handle: string;
            /**
             * Input
             * @description 输入科学对象或来源的标识，不是文件路径。
             */
            input?: string | null;
            /**
             * Normal
             * @description 辅助平面的三维法向量。
             */
            normal: number[];
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "plane_drag";
            /**
             * Origin
             * @description 辅助平面的三维原点。
             */
            origin: number[];
            /**
             * Start
             * @description 拖动起始拾取射线，包含两个世界坐标点。
             */
            start: number[][];
            /**
             * View
             * @description 业务视图编号；显隐及视图设置只作用于指定窗口。
             */
            view?: number | null;
        };
        /**
         * PlaybackCommand
         * @description 控制时间播放（playback）
         */
        PlaybackCommand: {
            /**
             * Action
             * @description 播放动作：play播放、pause暂停、stop停止、step单步。
             * @enum {string}
             */
            action: "play" | "pause" | "stop" | "step";
            /**
             * Direction
             * @description 相机标准方向、窗口分割方向或播放方向，取值见当前操作枚举。
             * @default 1
             * @enum {integer}
             */
            direction: -1 | 1;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "playback";
        };
        /**
         * PlotOverLineCommand
         * @description 沿线段提取物理量（plot_over_line）
         */
        PlotOverLineCommand: {
            /**
             * Fields
             * @description 选择的物理量数组名；具体查询中空列表与省略的语义按操作说明执行。
             */
            fields?: string[] | null;
            /**
             * Input
             * @description 输入科学对象或来源的标识，不是文件路径。
             */
            input: string;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "plot_over_line";
            /**
             * Point1
             * @description 线段起点的三维世界坐标。
             */
            point1: number[];
            /**
             * Point2
             * @description 线段终点的三维世界坐标。
             */
            point2: number[];
            /**
             * Resolution
             * @description 线段采样分辨率；查询允许范围为2至20000。
             * @default 1000
             */
            resolution: number;
        };
        /**
         * PresentationUpdateCommand
         * @description 更新瞬态呈现设置（presentation_update）
         */
        PresentationUpdateCommand: {
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "presentation_update";
            /**
             * Settings
             * @description 目标视图或瞬态呈现的设置映射。
             */
            settings: {
                [key: string]: components["schemas"]["JsonValue"];
            };
        };
        /**
         * PreviewClearCommand
         * @description 清除临时预览（preview_clear）
         */
        PreviewClearCommand: {
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "preview_clear";
        };
        /**
         * PreviewUpdateCommand
         * @description 更新临时分析预览（preview_update）
         */
        PreviewUpdateCommand: {
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id?: string | null;
            /**
             * Input
             * @description 输入科学对象或来源的标识，不是文件路径。
             */
            input: string;
            /**
             * Kind
             * @description 临时预览类型：切面、剖切、辅助平面、流线、采样点或线段；具体取值见枚举。
             * @enum {string}
             */
            kind: "slice" | "clip" | "plane" | "streamline" | "probe" | "plot_over_line";
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "preview_update";
            /**
             * Parameters
             * @description 所属算法的参数映射，例如Slice的origin/normal、流线的种子与积分设置。
             */
            parameters: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /**
             * View
             * @description 业务视图编号；显隐及视图设置只作用于指定窗口。
             */
            view?: number | null;
        };
        /**
         * ProbeCommand
         * @description 查询空间点采样（probe）
         */
        ProbeCommand: {
            /**
             * Input
             * @description 输入科学对象或来源的标识，不是文件路径。
             */
            input: string;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "probe";
            /**
             * Positions
             * @description 待采样的三维坐标列表，使用数据集世界坐标。
             */
            positions: number[][];
        };
        /**
         * ProbeCreateCommand
         * @description 创建采样点（probe_create）
         */
        ProbeCreateCommand: {
            /**
             * Fields
             * @description 选择的物理量数组名；具体查询中空列表与省略的语义按操作说明执行。
             */
            fields?: string[] | null;
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id?: string | null;
            /**
             * Input
             * @description 输入科学对象或来源的标识，不是文件路径。
             */
            input: string;
            /**
             * Name
             * @description 对象或文件的显示名称。
             */
            name?: string | null;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "probe_create";
            /**
             * Position
             * @description 三维世界坐标；用于相机时表示相机位置，用于Probe时表示采样点。
             */
            position?: number[] | null;
            /**
             * Use Defaults
             * @description 为真时先基于输入数据集包围盒与物理量生成后端科学默认值，再合并显式传入的局部参数。
             */
            use_defaults?: boolean | null;
            /**
             * View
             * @description 业务视图编号；显隐及视图设置只作用于指定窗口。
             */
            view?: number | null;
            /**
             * Views
             * @description 相关视图编号列表或逐视图设置，具体结构由当前模型定义。
             */
            views?: {
                [key: string]: components["schemas"]["JsonValue"];
            } | null;
        };
        /**
         * ProbeUpdateCommand
         * @description 更新采样点（probe_update）
         */
        ProbeUpdateCommand: {
            /**
             * Fields
             * @description 选择的物理量数组名；具体查询中空列表与省略的语义按操作说明执行。
             */
            fields?: string[] | null;
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id: string;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "probe_update";
            /**
             * Position
             * @description 三维世界坐标；用于相机时表示相机位置，用于Probe时表示采样点。
             */
            position?: number[] | null;
            /**
             * Views
             * @description 相关视图编号列表或逐视图设置，具体结构由当前模型定义。
             */
            views?: {
                [key: string]: components["schemas"]["JsonValue"];
            } | null;
        };
        /**
         * ProbeVisibilityCommand
         * @description 设置采样点与标签显隐（probe_visibility）
         */
        ProbeVisibilityCommand: {
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id: string;
            /**
             * Label
             * @description 是否显示采样点标签。
             */
            label?: boolean | null;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "probe_visibility";
            /**
             * View
             * @description 业务视图编号；显隐及视图设置只作用于指定窗口。
             */
            view: number;
            /**
             * Visible
             * @description 当前对象在目标视图中的可见状态，不向父子对象传播。
             */
            visible?: boolean | null;
        };
        /**
         * PublicAsset
         * @description public_asset现有投影，不包含内部存储路径或摘要。
         */
        PublicAsset: {
            /**
             * Artifact Id
             * @description 上传网格的稳定资产标识。
             */
            artifact_id: string | null;
            /**
             * Companion Count
             * @description 复合索引折叠的附属文件数量。
             */
            companion_count?: number | null;
            /**
             * Format
             * @description 文件或输出格式。
             */
            format: string | null;
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id: string;
            /**
             * Leaf
             * @description 是否为可选择的叶子资产。
             */
            leaf: boolean;
            /**
             * Name
             * @description 对象或文件的显示名称。
             */
            name: string | null;
            /**
             * Size Bytes
             * @description 原始文件的字节数。
             */
            size_bytes: number | null;
            /**
             * Time Steps
             * @description 瞬态多时间步总数（仅多时间步资产返回）。
             */
            time_steps?: number | null;
            /**
             * Updated At
             * @description 资产更新时间。
             */
            updated_at: string | null;
        } & {
            [key: string]: unknown;
        };
        /**
         * PublicAssetList
         * @description GET artifacts列出现有公开资产。
         */
        PublicAssetList: {
            /**
             * Items
             * @description 本次查询或上传返回的条目列表。
             */
            items: components["schemas"]["PublicAsset"][];
        } & {
            [key: string]: unknown;
        };
        /**
         * Query
         * @description 查询只接受已公开能力，不能通过查询通道修改场景。
         */
        Query: {
            /**
             * Association
             * @description 数组或实体归属：point表示网格点，cell表示网格单元。
             */
            association?: ("point" | "cell") | null;
            /**
             * Chart
             * @description 折线图数据源及横纵轴列设置。
             */
            chart?: {
                [key: string]: unknown;
            } | null;
            /**
             * Field
             * @description 物理量引用，包含数组名、点/单元归属和分量。
             */
            field?: {
                [key: string]: unknown;
            } | null;
            /**
             * Fields
             * @description 选择的物理量数组名；具体查询中空列表与省略的语义按操作说明执行。
             */
            fields?: string[] | null;
            /**
             * Height
             * @description 渲染或拾取窗口的像素高度。
             */
            height?: number | null;
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id?: string | number | null;
            /**
             * Input
             * @description 输入科学对象或来源的标识，不是文件路径。
             */
            input?: string | null;
            /**
             * Normalized
             * @description 是否使用归一化屏幕坐标。
             * @default true
             */
            normalized: boolean;
            /**
             * Operation
             * @description 操作名称，用于选择具体业务命令或只读查询。
             * @enum {string}
             */
            operation: "snapshot" | "object_defaults" | "field_info" | "scene_pick" | "chart_data" | "probe" | "temporal" | "entity" | "pick" | "delete_preview" | "request_status" | "plot_over_line";
            /**
             * Point1
             * @description 线段起点的三维世界坐标。
             */
            point1?: number[] | null;
            /**
             * Point2
             * @description 线段终点的三维世界坐标。
             */
            point2?: number[] | null;
            /**
             * Positions
             * @description 待采样的三维坐标列表，使用数据集世界坐标。
             */
            positions?: number[][] | null;
            /**
             * Ray
             * @description 拾取射线的两个三维世界坐标点。
             */
            ray?: number[][] | null;
            /**
             * Request Id
             * @description 调用方生成的稳定请求标识；同一请求重试需保持一致，用于防重或查询执行结果。
             */
            request_id?: string | null;
            /**
             * Resolution
             * @description 线段采样分辨率；查询允许范围为2至20000。
             */
            resolution?: number | null;
            /**
             * Source
             * @description 图表的数据源对象标识。
             */
            source?: string | null;
            /**
             * Type
             * @description 分析对象类型，例如slice切面、clip剖切、glyph矢量、streamline流线、isosurface等值面、contour等高线。
             */
            type?: string | null;
            /**
             * View
             * @description 业务视图编号；显隐及视图设置只作用于指定窗口。
             */
            view?: number | null;
            /**
             * Width
             * @description 渲染或拾取窗口的像素宽度。
             */
            width?: number | null;
            /**
             * X
             * @description 拾取横坐标；normalized=true时使用归一化坐标。
             */
            x?: number | null;
            /**
             * Y
             * @description 拾取纵坐标；normalized=true时使用归一化坐标。
             */
            y?: number | null;
        };
        /**
         * RenderConnection
         * @description 浏览器只得到当前会话的受控路径及渲染能力。
         */
        RenderConnection: {
            /**
             * Mode
             * @description 渲染模式：local由浏览器绘制几何，remote接收服务器渲染图像。
             * @enum {string}
             */
            mode: "local" | "remote";
            /**
             * Protocol Version
             * @description 协议版本。v2提供请求防重与可选修订检查；v1保留兼容。
             * @constant
             */
            protocol_version: "1";
            /**
             * Render Window Id
             * @description 本会话内部的渲染窗口标识，用于授权WSLink交互。
             */
            render_window_id: string;
            /**
             * Revision
             * @description 固定配置修订号；读取时省略表示最新修订。
             */
            revision: number;
            /**
             * Secret
             * @description 短作用域渲染连接凭据；不要写入日志或分享链接。
             */
            secret: string;
            /**
             * View Id
             * @description 业务视图编号，必须属于当前会话。
             */
            view_id: number;
            /**
             * Ws Url
             * @description 当前会话的受控WebSocket地址；相对路径按服务入口解析。
             */
            ws_url: string;
        };
        /**
         * RenderConnectionRequest
         * @description 一个业务视图的渲染连接申请。
         */
        RenderConnectionRequest: {
            /**
             * Context Id
             * @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。
             */
            context_id: string;
            /**
             * Mode
             * @description 渲染模式：local由浏览器绘制几何，remote接收服务器渲染图像。
             * @enum {string}
             */
            mode: "local" | "remote";
            /**
             * View Id
             * @description 业务视图编号，必须属于当前会话。
             */
            view_id: number;
        };
        /**
         * RestoreConflict
         * @description 无法完整恢复工作区时不会创建部分会话。
         */
        RestoreConflict: {
            /**
             * Code
             * @default workspace_restore_incomplete
             */
            code: string;
            /** Issues */
            issues: components["schemas"]["RestoreIssue"][];
        };
        /**
         * RestoreIssue
         * @description 严格恢复时缺失的对象和原因，不含存储路径。
         */
        RestoreIssue: {
            /** Id */
            id: string;
            /** Kind */
            kind: string;
            /** Reason */
            reason: string;
        };
        /**
         * SceneLayer
         * @description 对象在一个视图中的显示实例。
         */
        SceneLayer: {
            /**
             * Color
             * @description 颜色映射、范围、色标等显示设置。
             */
            color?: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /** @description 物理量引用，包含数组名、点/单元归属和分量。 */
            field?: components["schemas"]["FieldReference"] | null;
            /**
             * Helpers
             * @description 当前对象的辅助平面、流线种子等附件显示设置。
             */
            helpers?: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id: string;
            /**
             * Input
             * @description 输入科学对象或来源的标识，不是文件路径。
             */
            input: string;
            /**
             * Style
             * @description 表面、线框、透明度、线宽等显示属性。
             */
            style?: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /**
             * View
             * @description 业务视图编号；显隐及视图设置只作用于指定窗口。
             */
            view: number;
            /**
             * Visible
             * @description 当前对象在目标视图中的可见状态，不向父子对象传播。
             * @default true
             */
            visible: boolean;
        } & {
            [key: string]: unknown;
        };
        /**
         * SceneProbe
         * @description 具有真实输入身份和逐视图可见性的采样点。
         */
        SceneProbe: {
            /**
             * Fields
             * @description 选择的物理量数组名；具体查询中空列表与省略的语义按操作说明执行。
             */
            fields?: string[];
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id: string;
            /**
             * Input
             * @description 输入科学对象或来源的标识，不是文件路径。
             */
            input: string;
            /**
             * Name
             * @description 对象或文件的显示名称。
             */
            name?: string | null;
            /**
             * Position
             * @description 三维世界坐标；用于相机时表示相机位置，用于Probe时表示采样点。
             */
            position: number[];
            /**
             * Views
             * @description 相关视图编号列表或逐视图设置，具体结构由当前模型定义。
             */
            views?: {
                [key: string]: components["schemas"]["JsonValue"];
            };
        } & {
            [key: string]: unknown;
        };
        /**
         * SceneSnapshot
         * @description 会话查询返回的场景与数据事实。
         */
        SceneSnapshot: {
            /**
             * Attachments
             * @description 临时辅助几何和标注信息。
             */
            attachments?: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /**
             * Datasets
             * @description 各来源或对象的数据画像，不包含完整数组字节。
             */
            datasets: {
                [key: string]: components["schemas"]["DatasetProfile"];
            };
            /** @description 当前提取结果，例如Probe或线段采样表。 */
            extraction?: components["schemas"]["JsonValue"];
            /**
             * Missing
             * @description 缺失来源或时间帧列表；缺失不填零。
             */
            missing: string[];
            /**
             * Probes
             * @description 采样点配置或结果映射，具体结构由模型定义。
             */
            probes?: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /**
             * Seed Surfaces
             * @description 可作为流线种子的受控命名面选项。
             */
            seed_surfaces?: components["schemas"]["SeedSurfaceItem"][];
            /**
             * Source Times
             * @description 各瞬态来源各自的时间值列表，按来源 ID 映射；静态来源不在此列。
             */
            source_times?: {
                [key: string]: number[];
            };
            /** @description 完整科学场景配置。 */
            spec: components["schemas"]["SceneSpec"];
            /**
             * Times
             * @description 当前激活时间轴的可用时间值列表。
             */
            times: number[];
        } & {
            [key: string]: unknown;
        };
        /**
         * SceneSource
         * @description 科学场景来源。
         */
        SceneSource: {
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id: string;
            /**
             * Name
             * @description 对象或文件的显示名称。
             */
            name?: string | null;
            /** @description 固定的资源身份和修订引用，不内置文件副本。 */
            ref: components["schemas"]["SourceReference"];
        } & {
            [key: string]: unknown;
        };
        /**
         * SceneSpec
         * @description 前端、保存、输出共用的场景配置。
         */
        SceneSpec: {
            /**
             * Kind
             * @description 配置类型，物理场工作台固定为phys_field。
             * @constant
             */
            kind: "phys_field";
            /**
             * Layers
             * @description 对象在各视图中的显示实例列表。
             */
            layers: components["schemas"]["SceneLayer"][];
            /**
             * Layout
             * @description 窗口排列配置，不改变科学处理对象。
             */
            layout?: {
                [key: string]: components["schemas"]["JsonValue"];
            } | null;
            /**
             * Link Groups
             * @description 相机联动组，组内三维窗口共享完整相机。
             */
            link_groups?: {
                [key: string]: components["schemas"]["JsonValue"];
            }[];
            /**
             * Pipeline
             * @description 已声明的科学处理管线及其参数。
             */
            pipeline: components["schemas"]["PipelineNode"][];
            /**
             * Probes
             * @description 采样点配置或结果映射，具体结构由模型定义。
             */
            probes?: components["schemas"]["SceneProbe"][];
            /**
             * Renderer
             * @description 默认或当前渲染模式：local本地几何，remote远程图像。
             * @default local
             * @enum {string}
             */
            renderer: "local" | "remote";
            /**
             * Schema Version
             * @description 科学场景配置格式版本。
             * @enum {integer}
             */
            schema_version: 1 | 2;
            /**
             * Sources
             * @description 初始受控网格来源清单；空列表创建空工作区。
             */
            sources: components["schemas"]["SceneSource"][];
            /**
             * Time
             * @description 时间步和当前时间设置。
             */
            time?: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /**
             * Views
             * @description 相关视图编号列表或逐视图设置，具体结构由当前模型定义。
             */
            views: components["schemas"]["SceneView"][];
        } & {
            [key: string]: unknown;
        };
        /**
         * SceneView
         * @description 窗口的规范化显示与图表设置。
         */
        SceneView: {
            /**
             * Axes
             * @description 是否显示方向坐标轴。
             * @default true
             */
            axes: boolean;
            /**
             * Background
             * @description 视图背景颜色分量。
             */
            background?: number[] | null;
            /** @description 完整相机姿态、投影、尺度和裁剪设置。 */
            camera?: components["schemas"]["Camera"] | null;
            /** @description 折线图数据源及横纵轴列设置。 */
            chart?: components["schemas"]["ChartSettings"] | null;
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id: number;
            /**
             * Lic Restore Renderer
             * @description 退出Surface LIC时恢复的原渲染模式。
             */
            lic_restore_renderer?: ("local" | "remote") | null;
            /**
             * Name
             * @description 对象或文件的显示名称。
             */
            name?: string | null;
            /**
             * Renderer
             * @description 默认或当前渲染模式：local本地几何，remote远程图像。
             */
            renderer?: ("local" | "remote") | null;
            /**
             * Shadows
             * @description 是否启用阴影；仅在受支持的远程环境开放。
             * @default false
             */
            shadows: boolean;
            /**
             * Type
             * @description 分析对象类型，例如slice切面、clip剖切、glyph矢量、streamline流线、isosurface等值面、contour等高线。
             * @default render
             * @enum {string}
             */
            type: "render" | "line_chart";
        } & {
            [key: string]: unknown;
        };
        /**
         * SeedSurfaceItem
         * @description 流线种子选择器使用的受控来源身份。
         */
        SeedSurfaceItem: {
            /**
             * Text
             * @description 向用户显示的选项文字。
             */
            text: string;
            /**
             * Value
             * @description 选项值或时间值，按操作定义解释。
             */
            value: string;
        };
        /**
         * SessionCommand
         * @description 兼容旧操作载荷，并为显式v2增加请求身份与预期修订。
         */
        SessionCommand: {
            /**
             * Command
             * @description 业务命令。v2按operation选择对应结构；v1保留旧字典载荷。
             */
            command: {
                [key: string]: unknown;
            };
            /**
             * Context Id
             * @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。
             */
            context_id: string;
            /**
             * Expected Scene Revision
             * @description 预期科学场景修订号；不匹配时返回冲突，不覆盖新状态。
             */
            expected_scene_revision?: number | null;
            /**
             * Fencing Token
             * @description 当前编辑锁单调栅栏令牌（可选）；持锁写操作携带以拦截过期迟到写请求。
             */
            fencing_token?: number | null;
            /**
             * Protocol Version
             * @description 协议版本。v2提供请求防重与可选修订检查；v1保留兼容。
             * @default 1
             * @constant
             */
            protocol_version: 1;
            /**
             * Request Id
             * @description 调用方生成的稳定请求标识；同一请求重试需保持一致，用于防重或查询执行结果。
             */
            request_id?: string | null;
        };
        /**
         * SessionQuery
         * @description 上下文绑定的只读业务查询。
         */
        SessionQuery: {
            /**
             * Context Id
             * @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。
             */
            context_id: string;
            /** @description 只读查询结构；不允许通过此通道夹带场景写入。 */
            query: components["schemas"]["Query"];
        };
        /**
         * SessionRenderRequest
         * @description 会话级无头实时抓帧请求，直接复用内存 VTK 场景，不落库且不修改会话状态。
         */
        SessionRenderRequest: {
            /** @description 可选临时相机姿态覆盖；抓帧结束后自动恢复原相机。 */
            camera?: components["schemas"]["Camera"] | null;
            /**
             * Context Id
             * @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。
             */
            context_id: string;
            /**
             * Direction
             * @description 可选临时标准视角覆盖；抓帧结束后自动恢复原相机。
             */
            direction?: ("+x" | "-x" | "+y" | "-y" | "+z" | "-z" | "iso") | null;
            /**
             * Height
             * @description 输出 PNG 高度（像素）。
             * @default 720
             */
            height: number;
            /**
             * Transparent
             * @description 是否导出透明背景（RGBA）。
             * @default false
             */
            transparent: boolean;
            /**
             * View Id
             * @description 目标三维视图编号；省略时渲染整个多视口画布。
             */
            view_id?: number | null;
            /**
             * Width
             * @description 输出 PNG 宽度（像素）。
             * @default 1280
             */
            width: number;
        };
        /**
         * SnapshotCommand
         * @description 读取场景快照（snapshot）
         */
        SnapshotCommand: {
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "snapshot";
        };
        /**
         * SourceReference
         * @description 保存配置引用资源身份，不内置服务器绝对路径。
         */
        SourceReference: {
            /**
             * Asset Id
             * @description 资源的稳定资产标识。
             */
            asset_id: string;
            /**
             * Member
             * @description 资产中的相对成员名称，复合或多文件来源可使用。
             */
            member?: string | null;
            /**
             * Revision
             * @description 来源资源的固定修订或内容身份，按来源登记结果保存，不随路径内容自动更新。
             */
            revision: string;
        } & {
            [key: string]: unknown;
        };
        /**
         * SourceRemoveCommand
         * @description 移除场景来源引用（source_remove）
         */
        SourceRemoveCommand: {
            /**
             * Cascade
             * @description 是否同时删除依赖对象；删除不移除原始资源文件。
             */
            cascade?: boolean | null;
            /**
             * Id
             * @description 目标对象或数据实体标识；具体含义按操作类型确定。
             */
            id: string;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "source_remove";
        };
        /**
         * SurfaceSelection
         * @description 选择一个已授权的作业网格或一个工作区/命名配置中的固定对象，不接受文件路径。
         */
        SurfaceSelection: {
            /** Artifact Id */
            artifact_id?: string | null;
            /** Context Id */
            context_id: string;
            /** Job Id */
            job_id: string;
            /** Node */
            node?: string | null;
            /** Revision */
            revision?: number | null;
            /** Version Id */
            version_id: string;
            /** Visualization Id */
            visualization_id?: string | null;
        };
        /**
         * TaskWorkspaceInfo
         * @description 任务级共享工作区摘要、历史修订与实时编辑锁状态。
         */
        TaskWorkspaceInfo: {
            /**
             * Content Hash
             * @description 当前修订内容摘要。
             */
            content_hash?: string | null;
            /**
             * Data Asset Count
             * @description 非三维数据/图片/视频资产数量。
             * @default 0
             */
            data_asset_count: number;
            /**
             * Exists
             * @description OSS 上是否存在该任务已保存的工作区。
             */
            exists: boolean;
            /**
             * Latest Revision
             * @description OSS 上最新工作区修订号。
             * @default 0
             */
            latest_revision: number;
            /** @description 该任务当前的单人编辑锁状态快照。 */
            lock: components["schemas"]["WorkspaceLockSnapshot"];
            /**
             * Project Id
             * @description 规范化项目标识。
             */
            project_id: string;
            /**
             * Revisions
             * @description 按修订号倒序排列的历史修订列表。
             */
            revisions?: components["schemas"]["TaskWorkspaceRevisionItem"][];
            /**
             * Save Reason
             * @description 最近保存原因。
             */
            save_reason?: string | null;
            /**
             * Source Count
             * @description 三维来源数量。
             * @default 0
             */
            source_count: number;
            /**
             * Task Id
             * @description 规范化任务标识。
             */
            task_id: string;
            /**
             * Updated At
             * @description 最近保存时间。
             */
            updated_at?: string | null;
            /**
             * Updated By
             * @description 最近保存人。
             */
            updated_by?: string | null;
            /**
             * Workspace Revision
             * @description 所选或最新工作区修订号。
             * @default 0
             */
            workspace_revision: number;
            /**
             * Writable
             * @description 当前登录用户对该任务是否具备写权限。
             */
            writable: boolean;
        };
        /**
         * TaskWorkspaceRevisionItem
         * @description OSS 任务工作区历史修订条目摘要。
         */
        TaskWorkspaceRevisionItem: {
            /**
             * Content Hash
             * @description 载荷内容 SHA256 摘要。
             */
            content_hash: string;
            /**
             * Save Reason
             * @description 触发保存的原因（如 milestone/autosave/flush:takeover）。
             */
            save_reason?: string | null;
            /**
             * Updated At
             * @description 修订保存的 ISO8601 UTC 时间。
             */
            updated_at?: string | null;
            /**
             * Updated By
             * @description 保存该修订的用户标识。
             */
            updated_by?: string | null;
            /**
             * Workspace Revision
             * @description 递增工作区修订号。
             */
            workspace_revision: number;
        };
        /**
         * TemporalCommand
         * @description 查询时序采样（temporal）
         */
        TemporalCommand: {
            /**
             * Input
             * @description 输入科学对象或来源的标识，不是文件路径。
             */
            input: string;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "temporal";
            /**
             * Positions
             * @description 待采样的三维坐标列表，使用数据集世界坐标。
             */
            positions: number[][];
        };
        /**
         * TimeCommand
         * @description 切换当前时间（time）
         */
        TimeCommand: {
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "time";
            /**
             * Source
             * @description 图表或时间轴的数据源对象标识。
             */
            source?: string | null;
            /**
             * Value
             * @description 选项值或时间值，按操作定义解释。
             */
            value: number;
        };
        /**
         * TypedSessionState
         * @description 保留响应事实且给生成客户端提供完整核心场景结构。
         */
        TypedSessionState: {
            /**
             * Event Seq
             * @description 事件序号；发现缺口后读取权威快照恢复。
             */
            event_seq: number;
            /** @description 所属任务当前的单人编辑锁实时状态快照。 */
            lock?: components["schemas"]["WorkspaceLockSnapshot"] | null;
            /**
             * Presentation
             * @description 临时呈现状态，不替代已保存的科学配置。
             */
            presentation: {
                [key: string]: unknown;
            };
            /**
             * Presentation Revision
             * @description 瞬态呈现状态修订号，与科学场景独立。
             */
            presentation_revision: number;
            /**
             * Restore Warnings
             * @description 工作区恢复期间失效文件降级跳过告警列表。
             */
            restore_warnings?: string[];
            /**
             * Scene Revision
             * @description 科学场景修订号；相机实时帧和临时预览不逐帧增加此值。
             */
            scene_revision: number;
            /** @description 权威科学场景快照，包含配置、数据画像和提取结果。 */
            snapshot: components["schemas"]["SceneSnapshot"];
            /**
             * Status
             * @description 当前状态，具体可选值见枚举。
             * @constant
             */
            status: "ready";
            /**
             * Ui Revision
             * @description 工作台界面状态（布局与非三维数据窗口）独立修订号，不触发三维渲染重绘。
             * @default 0
             */
            ui_revision: number;
            /**
             * Workspace Revision
             * @description 当前会话对应 OSS 任务工作区修订号。
             * @default 0
             */
            workspace_revision: number;
            /**
             * Workspace Ui
             * @description 工作台布局与非三维数据窗口同步状态，与科学场景独立。
             */
            workspace_ui?: {
                [key: string]: unknown;
            };
        };
        /**
         * UploadedAsset
         * @description 一次上传的现有结果：公开资产投影及其稳定身份。
         */
        UploadedAsset: {
            /** @description 公开资产信息，不包含服务器私有存储路径。 */
            artifact: components["schemas"]["PublicAsset"];
            /**
             * Artifact Id
             * @description 上传网格的稳定资产标识。
             */
            artifact_id: string;
            /**
             * Companion Count
             * @description 复合索引折叠的附属文件数量。
             */
            companion_count?: number | null;
            /**
             * Time Steps
             * @description 瞬态多时间步总数（仅多时间步资产返回）。
             */
            time_steps?: number | null;
        } & {
            [key: string]: unknown;
        };
        /**
         * UploadedAssetList
         * @description POST artifacts返回上传结果，不能将wrapper当作资产本身。
         */
        UploadedAssetList: {
            /**
             * Items
             * @description 本次查询或上传返回的条目列表。
             */
            items: components["schemas"]["UploadedAsset"][];
        } & {
            [key: string]: unknown;
        };
        /** ValidationError */
        ValidationError: {
            /** Context */
            ctx?: Record<string, never>;
            /** Input */
            input?: unknown;
            /** Location */
            loc: (string | number)[];
            /** Message */
            msg: string;
            /** Error Type */
            type: string;
        };
        /**
         * Version2SessionCommand
         * @description v2业务操作具有源端生成的判别联合，不使用任意字典。
         */
        Version2SessionCommand: {
            /**
             * Command
             * @description 业务命令。v2按operation选择对应结构；v1保留旧字典载荷。
             */
            command: components["schemas"]["ApplyCommand"] | components["schemas"]["SnapshotCommand"] | components["schemas"]["ObjectCreateCommand"] | components["schemas"]["ObjectUpdateCommand"] | components["schemas"]["ObjectRenameCommand"] | components["schemas"]["ObjectCopyCommand"] | components["schemas"]["DeletePreviewCommand"] | components["schemas"]["ObjectDeleteCommand"] | components["schemas"]["SourceRemoveCommand"] | components["schemas"]["ProbeCreateCommand"] | components["schemas"]["ProbeUpdateCommand"] | components["schemas"]["ProbeVisibilityCommand"] | components["schemas"]["DisplayCommand"] | components["schemas"]["CameraCommand"] | components["schemas"]["ViewCreateCommand"] | components["schemas"]["ViewCloseCommand"] | components["schemas"]["ViewLayoutCommand"] | components["schemas"]["ViewUpdateCommand"] | components["schemas"]["LinkViewsCommand"] | components["schemas"]["TimeCommand"] | components["schemas"]["PlaneDragCommand"] | components["schemas"]["PreviewUpdateCommand"] | components["schemas"]["PreviewClearCommand"] | components["schemas"]["PresentationUpdateCommand"] | components["schemas"]["VisibilityCommand"] | components["schemas"]["PlaybackCommand"] | components["schemas"]["ChartUpdateCommand"] | components["schemas"]["ProbeCommand"] | components["schemas"]["TemporalCommand"] | components["schemas"]["EntityCommand"] | components["schemas"]["PickCommand"] | components["schemas"]["PlotOverLineCommand"];
            /**
             * Context Id
             * @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。
             */
            context_id: string;
            /**
             * Expected Scene Revision
             * @description 预期科学场景修订号；不匹配时返回冲突，不覆盖新状态。
             */
            expected_scene_revision?: number | null;
            /**
             * Fencing Token
             * @description 当前编辑锁单调栅栏令牌（可选）。
             */
            fencing_token?: number | null;
            /**
             * Protocol Version
             * @description 协议版本。v2提供请求防重与可选修订检查；v1保留兼容。
             * @constant
             */
            protocol_version: 2;
            /**
             * Request Id
             * @description 调用方生成的稳定请求标识；同一请求重试需保持一致，用于防重或查询执行结果。
             */
            request_id: string;
        };
        /**
         * ViewCloseCommand
         * @description 关闭视图（view_close）
         */
        ViewCloseCommand: {
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "view_close";
            /**
             * View
             * @description 业务视图编号；显隐及视图设置只作用于指定窗口。
             */
            view: number;
        };
        /**
         * ViewCreateCommand
         * @description 创建或分割视图（view_create）
         */
        ViewCreateCommand: {
            /**
             * Blank
             * @description 为真时新建空白视图，不复制已有显示；没有任何视图时总是空白。
             * @default false
             */
            blank: boolean;
            /**
             * Direction
             * @description 相机标准方向、窗口分割方向或播放方向，取值见当前操作枚举。
             */
            direction?: ("horizontal" | "vertical") | null;
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "view_create";
            /**
             * Source
             * @description 图表或时间轴的数据源对象标识。
             */
            source?: string | null;
            /**
             * View
             * @description 业务视图编号；显隐及视图设置只作用于指定窗口。
             */
            view?: number | null;
            /**
             * View Type
             * @description 新窗口类型：render三维渲染，line_chart折线图。
             * @default render
             * @enum {string}
             */
            view_type: "render" | "line_chart";
            /**
             * X Array
             * @description 横轴数据列名，默认arc_length弧长。
             */
            x_array?: string | null;
            /**
             * Y Arrays
             * @description 纵轴数据列名列表。
             */
            y_arrays?: string[] | null;
        };
        /**
         * ViewLayoutCommand
         * @description 调整视图排列（view_layout）
         */
        ViewLayoutCommand: {
            /**
             * Layout
             * @description 窗口排列配置，不改变科学处理对象。
             */
            layout: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "view_layout";
        };
        /**
         * ViewUpdateCommand
         * @description 更新当前视图设置（view_update）
         */
        ViewUpdateCommand: {
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "view_update";
            /**
             * Settings
             * @description 目标视图或瞬态呈现的设置映射。
             */
            settings: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /**
             * View
             * @description 业务视图编号；显隐及视图设置只作用于指定窗口。
             */
            view: number;
        };
        /**
         * VisibilityCommand
         * @description 设置场景可见性（visibility）
         */
        VisibilityCommand: {
            /**
             * @description 操作名称，用于选择具体业务命令或只读查询。 (enum property replaced by openapi-typescript)
             * @enum {string}
             */
            operation: "visibility";
            /**
             * Visible
             * @description 当前对象在目标视图中的可见状态，不向父子对象传播。
             */
            visible: boolean;
        };
        /**
         * WorkspaceDataAsset
         * @description 工作台左侧登记的非三维数据资产条目，用于前后端界面同步。
         */
        WorkspaceDataAsset: {
            /**
             * Display Path
             * @description 右侧属性展示的完整路径或 OSS 键。
             */
            display_path?: string | null;
            /**
             * File Name
             * @description 原始文件名（用于类型推导与简短标题）。
             */
            file_name?: string | null;
            /**
             * Job Id
             * @description 所属作业标识（作业产物可选）。
             */
            job_id?: string | null;
            /**
             * Key
             * @description 数据资产唯一键，通常为 root_id:path 或 result:node_id。
             */
            key: string;
            /**
             * Name
             * @description 数据资产展示名称。
             */
            name: string;
            /**
             * Path
             * @description 授权根内的相对路径或资产标识。
             */
            path: string;
            /**
             * Result
             * @description 分析结果表描述（探针或线段提取可选）。
             */
            result?: {
                [key: string]: components["schemas"]["JsonValue"];
            } | null;
            /**
             * Root Id
             * @description 授权目录根标识（如 _uploads、_examples 或作业根）。
             * @default
             */
            root_id: string;
            /**
             * Version Id
             * @description 所属版本标识（作业产物可选）。
             */
            version_id?: string | null;
        } & {
            [key: string]: unknown;
        };
        /**
         * WorkspaceDataWindow
         * @description 工作台舞台上打开的非三维数据窗口描述。
         */
        WorkspaceDataWindow: {
            /**
             * Assets
             * @description 当前窗口展示的数据资产键列表。
             */
            assets?: string[];
            /**
             * Key
             * @description 数据窗口唯一键。
             */
            key: string;
            /**
             * Mode
             * @description 数据视图展示模式。
             * @enum {string}
             */
            mode: "table" | "text" | "chart" | "tensor" | "image" | "video";
            /**
             * View State
             * @description 可选视图内部状态（如折线 X/Y 列、张量轴切片配置）。
             */
            view_state?: {
                [key: string]: components["schemas"]["JsonValue"];
            } | null;
        } & {
            [key: string]: unknown;
        };
        /**
         * WorkspaceLockRequest
         * @description 任务单人编辑锁申请、续约或接管请求。
         */
        WorkspaceLockRequest: {
            /**
             * Action
             * @description 操作类型：acquire 申请锁、renew 续约锁、takeover 强刷原会话并接管编辑。
             * @default acquire
             * @enum {string}
             */
            action: "acquire" | "renew" | "takeover";
            /**
             * Context Id
             * @description 可信上下文标识。
             */
            context_id: string;
            /**
             * Fencing Token
             * @description 续约时可选携带的当前栅栏令牌。
             */
            fencing_token?: number | null;
        };
        /**
         * WorkspaceLockResponse
         * @description 任务单人编辑锁操作响应。
         */
        WorkspaceLockResponse: {
            /**
             * Acquired
             * @description 是否成功持有编辑锁。
             * @default false
             */
            acquired: boolean;
            /**
             * Fencing Token
             * @description 最新栅栏令牌。
             * @default 0
             */
            fencing_token: number;
            /**
             * Idle Released
             * @description 续约期间是否因满 30 秒空闲自动刷盘并释放锁。
             * @default false
             */
            idle_released: boolean;
            /** @description 最新单人编辑锁快照。 */
            lock: components["schemas"]["WorkspaceLockSnapshot"];
            /**
             * Renewed
             * @description 续约操作时是否续约成功。
             * @default false
             */
            renewed: boolean;
            /**
             * Restore Warnings
             * @description 自动对齐期间的断链降级告警。
             */
            restore_warnings?: string[];
            /**
             * State
             * @description 若接锁前自动对齐了最新修订，返回最新权威会话状态。
             */
            state?: {
                [key: string]: unknown;
            } | null;
            /**
             * Synced Revision
             * @description 若接锁前自动对齐了 OSS 最新修订，返回同步后的修订号。
             */
            synced_revision?: number | null;
        };
        /**
         * WorkspaceLockSnapshot
         * @description 任务级单人编辑租约锁实时状态快照。
         */
        WorkspaceLockSnapshot: {
            /**
             * Acquired At
             * @description 首次获取锁的 Unix 时间戳。
             */
            acquired_at?: number | null;
            /**
             * Dirty
             * @description 持锁会话是否存在尚未落盘 OSS 的资产变动。
             * @default false
             */
            dirty: boolean;
            /**
             * Expires At
             * @description 当前租约到期的 Unix 时间戳。
             */
            expires_at?: number | null;
            /**
             * Expires In Seconds
             * @description 距离租约到期剩余秒数。
             * @default 0
             */
            expires_in_seconds: number;
            /**
             * Fencing Token
             * @description 单调递增栅栏令牌，每次授锁/释锁/接管均递增。
             * @default 0
             */
            fencing_token: number;
            /**
             * Holder Session Id
             * @description 当前持锁会话标识。
             */
            holder_session_id?: string | null;
            /**
             * Holder Source
             * @description 持锁来源端（studio 或 standalone）。
             */
            holder_source?: string | null;
            /**
             * Holder User Id
             * @description 当前持锁用户标识。
             */
            holder_user_id?: string | null;
            /**
             * Holder Username
             * @description 当前持锁用户显示名称。
             */
            holder_username?: string | null;
            /**
             * Idle Release Seconds
             * @description 无变更空闲自动释放配置秒数。
             * @default 30
             */
            idle_release_seconds: number;
            /**
             * Idle Seconds
             * @description 距离上次资产变更已空闲秒数。
             * @default 0
             */
            idle_seconds: number;
            /**
             * Is Owner
             * @description 当前请求会话是否为持锁者。
             * @default false
             */
            is_owner: boolean;
            /**
             * Last Edit At
             * @description 最近一次资产修改的 Unix 时间戳。
             */
            last_edit_at?: number | null;
            /**
             * Lease Ttl Seconds
             * @description 租约 TTL 配置秒数。
             * @default 30
             */
            lease_ttl_seconds: number;
            /**
             * Locked
             * @description 当前是否存在有效持锁编辑者。
             */
            locked: boolean;
            /**
             * Project Id
             * @description 规范化项目标识。
             */
            project_id: string;
            /**
             * Saved Revision
             * @description 该任务在 OSS 上已保存的最新工作区修订号。
             * @default 0
             */
            saved_revision: number;
            /**
             * Task Id
             * @description 规范化任务标识。
             */
            task_id: string;
            /**
             * Task Key
             * @description 任务锁唯一主键（project_id/task_id）。
             */
            task_key: string;
        };
        /**
         * WorkspaceReleaseRequest
         * @description 主动完成编辑：先刷盘未落盘改动再释放任务编辑锁。
         */
        WorkspaceReleaseRequest: {
            /**
             * Context Id
             * @description 可信上下文标识。
             */
            context_id: string;
            /**
             * Fencing Token
             * @description 当前持锁栅栏令牌。
             */
            fencing_token?: number | null;
        };
        /**
         * WorkspaceReleaseResponse
         * @description 释放任务编辑锁回执。
         */
        WorkspaceReleaseResponse: {
            /** @description 释锁后的最新锁快照。 */
            lock: components["schemas"]["WorkspaceLockSnapshot"];
            /**
             * Released
             * @description 是否实际释放了本会话持有的锁。
             */
            released: boolean;
            /**
             * Workspace Revision
             * @description 释锁前最终已落盘修订号。
             */
            workspace_revision: number;
        };
        /**
         * WorkspaceRestoreRequest
         * @description 将当前会话恢复或同步至 OSS 最新修订或指定历史修订。
         */
        WorkspaceRestoreRequest: {
            /**
             * Context Id
             * @description 可信上下文标识。
             */
            context_id: string;
            /**
             * Revision
             * @description 指定要恢复的修订号；省略表示恢复 OSS 最新修订。
             */
            revision?: number | null;
        };
        /**
         * WorkspaceRestoreResponse
         * @description 工作区恢复/同步回执。
         */
        WorkspaceRestoreResponse: {
            /** @description 当前任务锁快照。 */
            lock: components["schemas"]["WorkspaceLockSnapshot"];
            /**
             * Restore Warnings
             * @description 失效文件降级跳过告警列表。
             */
            restore_warnings?: string[];
            /**
             * Restored
             * @description 是否找到并应用了已保存修订。
             */
            restored: boolean;
            /**
             * State
             * @description 恢复后的完整权威会话状态。
             */
            state: {
                [key: string]: unknown;
            };
            /**
             * Updated At
             * @description 该修订的保存时间。
             */
            updated_at?: string | null;
            /**
             * Updated By
             * @description 该修订的保存人。
             */
            updated_by?: string | null;
            /**
             * Workspace Revision
             * @description 恢复后的修订号。
             */
            workspace_revision: number;
        };
        /**
         * WorkspaceSaveRequest
         * @description 触发将当前会话快照落盘 OSS 的请求（自动保存、防抖保存或显式保存）。
         */
        WorkspaceSaveRequest: {
            /**
             * Context Id
             * @description 可信上下文标识。
             */
            context_id: string;
            /**
             * Fencing Token
             * @description 当前持锁栅栏令牌。
             */
            fencing_token?: number | null;
            /**
             * Reason
             * @description 保存触发原因标签（如 debounce/max_wait/periodic/unload/manual）。
             * @default autosave
             */
            reason: string;
        };
        /**
         * WorkspaceSaveResponse
         * @description OSS 任务工作区落盘回执。
         */
        WorkspaceSaveResponse: {
            /**
             * Content Hash
             * @description 内容 SHA256 摘要。
             */
            content_hash: string;
            /**
             * Deduplicated
             * @description 本次落盘是否因内容与最新修订一致而跳过重复写入。
             */
            deduplicated: boolean;
            /** @description 最新锁快照。 */
            lock: components["schemas"]["WorkspaceLockSnapshot"];
            /**
             * Save Reason
             * @description 保存原因。
             */
            save_reason?: string | null;
            /**
             * Updated At
             * @description 保存时间。
             */
            updated_at?: string | null;
            /**
             * Updated By
             * @description 保存用户。
             */
            updated_by?: string | null;
            /**
             * Workspace Revision
             * @description 最新落盘修订号（若内容未变化则返回原修订号）。
             */
            workspace_revision: number;
        };
        /**
         * WorkspaceUiState
         * @description 工作台布局与非三维数据窗口状态，与三维科学场景和渲染修订相互独立。
         */
        WorkspaceUiState: {
            /**
             * Active Target
             * @description 当前焦点窗口标识（如 view:0 或 data:data-1）。
             */
            active_target?: string | null;
            /**
             * Data Assets
             * @description 已登记的非三维数据资产列表。
             */
            data_assets?: components["schemas"]["WorkspaceDataAsset"][] | null;
            /**
             * Data Windows
             * @description 已打开的非三维数据窗口列表。
             */
            data_windows?: components["schemas"]["WorkspaceDataWindow"][] | null;
            /**
             * Layout
             * @description 舞台排列模式。
             */
            layout?: ("single" | "columns" | "rows" | "focus") | null;
            /**
             * Updated By
             * @description 最近一次更新该状态的客户端标识，用于前端回音过滤。
             */
            updated_by?: string | null;
        } & {
            [key: string]: unknown;
        };
        /**
         * WorkspaceUiUpdateRequest
         * @description 独立更新工作台布局与非三维数据窗口状态，不触发三维渲染重绘。
         */
        WorkspaceUiUpdateRequest: {
            /**
             * Client Id
             * @description 发起方客户端标识；原样写入 updated_by 以便发起方过滤回音。
             */
            client_id?: string | null;
            /**
             * Context Id
             * @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。
             */
            context_id: string;
            /**
             * Expected Ui Revision
             * @description 可选预期界面修订号；不匹配时返回 409 冲突。
             */
            expected_ui_revision?: number | null;
            /**
             * Fencing Token
             * @description 当前编辑锁单调栅栏令牌（可选）。
             */
            fencing_token?: number | null;
            /** @description 需要合并更新的工作台界面状态片段。 */
            workspace_ui: components["schemas"]["WorkspaceUiState"];
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    home__get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 重定向到/workspace/；完整页面由独立React前端提供。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
        };
    };
    request_access_api_access_contexts_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AccessContextRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AccessContextResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    revoke_access_api_access_contexts__context_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                context_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_meshes_api_artifacts_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 独立站返回实例资产；启用宿主认证后仅返回当前用户的上传资产。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PublicAssetList"];
                };
            };
        };
    };
    upload_meshes_api_artifacts_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_upload_meshes_api_artifacts_post"];
            };
        };
        responses: {
            /** @description 流式写入独立 OSS 前缀并返回公开资产信息和稳定标识；网格走三维追加，数据文件返回 _uploads 视图引用。 */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UploadedAssetList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    bootstrap_api_bootstrap_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 返回启动时登记的context_id；没有默认上下文时返回503。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
        };
    };
    capabilities_api_capabilities_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 返回协议、分析工具、渲染模式、窗口及输出限制；不等于GPU健康检查。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
        };
    };
    register_context_api_contexts_post: {
        parameters: {
            query?: never;
            header?: {
                /** @description 可信宿主控制凭据，格式为Bearer加空格和AI4E_VIS_CONTROL_TOKEN；不要交给普通浏览器。 */
                authorization?: string;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ContextGrant"];
            };
        };
        responses: {
            /** @description 返回本进程有效的context_id和工作台地址；需要服务器控制凭据，不是登录接口。 */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    context_summary_api_contexts__identity__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 可信授权上下文标识，由启动配置或受控登记取得。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 返回用户、来源身份和项目任务摘要，不返回服务器目录或控制凭据。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    revoke_trusted_context_api_contexts__identity__delete: {
        parameters: {
            query?: never;
            header?: {
                /** @description 服务端控制令牌，不得交给浏览器。 */
                "x-control-token"?: string;
            };
            path: {
                /** @description 需要撤销的context_id，可用于权限收回或目录策略变更。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    examples_api_examples_get: {
        parameters: {
            query: {
                /** @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。 */
                context_id: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 按大类（三维网格、三维瞬态、张量、二维表格、折线图、文本）返回案例标识、名称、类别、打开方式view、后缀与字节数（瞬态案例另含time_steps）；数据类案例另给root_id与path，用数据视图接口读取。不会自动加载案例。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    formats_api_formats_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 按 resources/formats.json 返回大类：标识、名称、图标、打开视图 view、界面说明 opens 与后缀。作业扫描、文件浏览、案例清单和宿主作业导入弹窗共用这一份。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
        };
    };
    health_api_health_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 返回独立VIS进程存活信息；不代表VTK、GPU或文件系统已验收。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
        };
    };
    list_job_results_api_job_results_get: {
        parameters: {
            query: {
                context_id: string;
                /** @description 按版本过滤（可重复传多个）；留空返回全部版本 */
                version_id?: string[] | null;
                /** @description 按作业过滤（可重复传多个）；留空返回全部作业 */
                job_id?: string[] | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_job_results_summary_api_job_results_summary_get: {
        parameters: {
            query: {
                context_id: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_sessions_api_phys_sessions_get: {
        parameters: {
            query: {
                /** @description 可信上下文标识。由启动配置或受控登记取得；仅列出该上下文下的存活会话。 */
                context_id: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 按最近活跃时间返回当前上下文存活会话摘要（不含渲染连接密钥）。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ActiveSessionList"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_session_api_phys_sessions_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": {
                    client_source?: string;
                    context_id?: string;
                    /** @description 仅委托。创建不持有编辑锁的私有会话。 */
                    read_only?: boolean;
                    renderer?: string;
                    restore_task_workspace?: boolean;
                    spec?: Record<string, never>;
                    /** @description 委托恢复始终严格，网页可选择开启。 */
                    strict_restore?: boolean;
                    workspace_revision?: number;
                } & {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description 返回工作区标识、连接资料、初始快照与任务锁状态。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description 工作区内容无法完整恢复 */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RestoreConflict"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    session_state_api_phys_sessions__identity__get: {
        parameters: {
            query: {
                /** @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。 */
                context_id: string;
            };
            header?: never;
            path: {
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 返回科学场景、瞬态呈现、各自修订及当前任务锁快照；用于断线或事件缺口恢复。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TypedSessionState"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    close_api_phys_sessions__identity__delete: {
        parameters: {
            query: {
                /** @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。 */
                context_id: string;
            };
            header?: never;
            path: {
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 关闭会话并释放其工作进程和渲染资源。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    command_api_phys_sessions__identity__commands_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Version2SessionCommand"] | components["schemas"]["SessionCommand"];
            };
        };
        responses: {
            /** @description 返回更新后的会话状态和操作结果；v2错误保留request_id及实际错误状态。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    batch_commands_api_phys_sessions__identity__commands_batch_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["BatchCommandRequest"];
            };
        };
        responses: {
            /** @description 单次事务顺序执行多步声明式命令，支持受控加载、别名引用、默认值合并、幂等重放与原子回滚。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    import_example_api_phys_sessions__identity__examples_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ExampleOpen"];
            };
        };
        responses: {
            /** @description 返回添加案例后的场景快照，仅在用户明确选择时执行。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    open_file_api_phys_sessions__identity__files_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["FileOpen"];
            };
        };
        responses: {
            /** @description 返回加载后的场景快照；不上传、不复制、不移动原文件。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    heartbeat_api_phys_sessions__identity__heartbeat_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description 返回alive状态、最新已保存修订与实时任务锁状态；持锁满 30 秒无新改动时自动刷盘并释放锁。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    import_jobs_api_phys_sessions__identity__job_imports_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identity: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["JobImport"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    job_import_receipt_api_phys_sessions__identity__job_imports__request_id__get: {
        parameters: {
            query: {
                context_id: string;
            };
            header?: never;
            path: {
                identity: string;
                request_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    query_api_phys_sessions__identity__queries_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SessionQuery"];
            };
        };
        responses: {
            /** @description 返回对应查询的结果，例如字段范围、拾取、采样或图表；不改变正式配置。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    render_session_image_api_phys_sessions__identity__render_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SessionRenderRequest"];
            };
        };
        responses: {
            /** @description PNG 二进制图像；响应头携带 X-VIS-Scene-Revision、X-VIS-Presentation-Revision 与 X-VIS-Ui-Revision。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                    "image/png": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    render_connection_api_phys_sessions__identity__render_connections_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RenderConnectionRequest"];
            };
        };
        responses: {
            /** @description 返回当前会话指定视图的受控WS地址与凭据；不得泄露到日志。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RenderConnection"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    append_registered_api_phys_sessions__identity__sources_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description 返回追加资产后的场景快照；保留原对象和相机。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_workspace_ui_api_phys_sessions__identity__workspace_ui_put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["WorkspaceUiUpdateRequest"];
            };
        };
        responses: {
            /** @description 合并更新 workspace_ui 并仅递增 ui_revision，不改变三维场景修订也不触发三维重绘。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    workspace_lock_api_phys_sessions__identity__workspace_lock_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["WorkspaceLockRequest"];
            };
        };
        responses: {
            /** @description 返回最新栅栏令牌与锁状态；接管前自动把原持锁会话强刷至 OSS，并把本会话对齐到最新修订。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["WorkspaceLockResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    workspace_release_api_phys_sessions__identity__workspace_release_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["WorkspaceReleaseRequest"];
            };
        };
        responses: {
            /** @description 先将当前会话未落盘改动刷盘 OSS，再递增栅栏令牌释放锁并广播同任务在线会话。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["WorkspaceReleaseResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    workspace_restore_api_phys_sessions__identity__workspace_restore_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["WorkspaceRestoreRequest"];
            };
        };
        responses: {
            /** @description 按当前登录用户权限实时重建可信绑定与工作台窗口，不抢占他人编辑锁。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["WorkspaceRestoreResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    workspace_save_api_phys_sessions__identity__workspace_save_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["WorkspaceSaveRequest"];
            };
        };
        responses: {
            /** @description 校验单人锁与栅栏令牌后生成不可变 OSS 修订，内容无变化时自动去重。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["WorkspaceSaveResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    render_http_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。 */
                context_id: string;
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
                /** @description 会话worker内的渲染协议资源相对路径，不是服务器文件路径。 */
                path: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 透传本会话Trame协议资源；普通业务操作应使用统一命令与查询。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    render_http_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。 */
                context_id: string;
                /** @description 工作区会话标识，创建工作区时返回。 */
                identity: string;
                /** @description 会话worker内的渲染协议资源相对路径，不是服务器文件路径。 */
                path: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 透传本会话Trame协议资源；普通业务操作应使用统一命令与查询。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    browse_files_api_server_files_get: {
        parameters: {
            query: {
                /** @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。 */
                context_id: string;
                /** @description 授权目录根标识，不是服务器绝对路径；留空使用当前上下文的首个可用根。 */
                root_id?: string;
                /** @description 授权根内的相对目录；空字符串表示根目录。 */
                directory?: string;
                /** @description 目录列表偏移量，用于翻页。 */
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 返回授权根、相对目录、文件元数据及分页信息，不读取网格内容。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    locate_file_api_server_files_locate_get: {
        parameters: {
            query: {
                /** @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。 */
                context_id: string;
                /** @description 服务器上的完整文件或目录路径，只能定位当前上下文已授权的范围。 */
                location: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 返回授权根标识、相对目录及可选文件选择；不扩大原目录权限。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    media_stream_api_server_files_media_get: {
        parameters: {
            query: {
                /** @description 可信上下文标识。 */
                context_id: string;
                /** @description 授权目录根标识；_examples 为内置案例根，_uploads 为已上传媒体资产根。 */
                root_id: string;
                /** @description 授权根内的相对文件路径或上传资产 ID，支持图片与视频后缀。 */
                path: string;
                /** @description 多页 TIFF 预览页号（从 0 开始）。 */
                page?: number;
                /** @description 为 true 时以附件方式下载原始未转码文件。 */
                download?: boolean;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 按授权根流式输出图片或视频字节；支持 HTTP 206 Range 拖动、科研 TIFF 按页转 PNG 预览及传统视频按需转 H.264 MP4 缓存。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    media_meta_api_server_files_media_meta_get: {
        parameters: {
            query: {
                /** @description 可信上下文标识。 */
                context_id: string;
                /** @description 授权目录根标识；_examples 为内置案例根，_uploads 为已上传媒体资产根。 */
                root_id: string;
                /** @description 授权根内的相对文件路径或上传资产 ID，支持图片与视频后缀。 */
                path: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 返回媒体类型、分辨率、格式、字节数；图片含色彩模式与页数，视频含时长、帧率、编码与转码提示。只读。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    preview_file_api_server_files_preview_get: {
        parameters: {
            query: {
                /** @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。 */
                context_id: string;
                /** @description 授权目录根标识；_examples 为内置案例根，_uploads 为已上传数据资产根。 */
                root_id: string;
                /** @description 授权根内的相对文件路径或上传资产 ID，后缀为csv/tsv/txt/dat/json/npy/npz/pt/pth。 */
                path: string;
                /** @description NPZ或PT字典内的数组名；留空取第一个。 */
                member?: string;
                /** @description 表格起始行。 */
                offset?: number;
                /** @description 本页行数，1到10000。 */
                limit?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 返回一页表格（列名、行、总行数）与文本前256KiB；NPZ/PT列出数组成员。只读，不进入三维场景。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    tensor_file_api_server_files_tensor_get: {
        parameters: {
            query: {
                /** @description 可信上下文标识。 */
                context_id: string;
                /** @description 授权目录根标识；_examples 为内置案例根，_uploads 为已上传数据资产根。 */
                root_id: string;
                /** @description 授权根内的相对文件路径或上传资产 ID，后缀为npy/npz/pt/pth。 */
                path: string;
                /** @description NPZ或PT字典内的数组名；留空取第一个。 */
                member?: string;
                /** @description 作横轴的维度；留空取最后一维。 */
                x?: number | null;
                /** @description 作纵轴的维度；-1 表示只取一维曲线；留空取倒数第二维。 */
                y?: number | null;
                /** @description 逗号分隔的每一维固定下标，X/Y/小多图维被忽略。 */
                index?: string;
                /** @description 展开成小多图的维度，最多 16 幅。 */
                facet?: number | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 返回当前切片（按步长降采样的二维值，NaN/Inf 为 null）、切片与全局统计、全局直方图，以及可选的小多图。只读。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    read_task_workspace_api_task_workspace_get: {
        parameters: {
            query: {
                /** @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。 */
                context_id: string;
                /** @description 指定查询的修订号；省略表示最新修订。 */
                revision?: number | null;
                /** @description 可选当前会话标识，用于返回 is_owner 判断。 */
                session_id?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 返回当前授权任务在 OSS 上的最新/指定修订元数据、历史修订清单与实时单人编辑锁状态。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TaskWorkspaceInfo"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    read_workspace_data_api_task_workspace_data_get: {
        parameters: {
            query: {
                context_id: string;
                job_id: string;
                version_id: string;
                kind: "image" | "video" | "table";
                revision: number;
                index: number;
                offset?: number;
                limit?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    download_task_file_api_task_workspace_files__file_id__get: {
        parameters: {
            query: {
                context_id: string;
                revision?: number | null;
            };
            header?: never;
            path: {
                file_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    read_batch_operation_api_task_workspace_operations__request_id__get: {
        parameters: {
            query: {
                /** @description 同一用户、工作区、项目和任务的有效上下文，可重新申请。 */
                context_id: string;
            };
            header?: never;
            path: {
                request_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BatchOperationStatus"];
                };
            };
            /** @description 仅限本人的任务级只读委托 */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
            /** @description 暂时无法确认回执 */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
        };
    };
    read_surface_api_task_workspace_surface_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SurfaceSelection"];
            };
        };
        responses: {
            /** @description 首行 JSON 清单，随后按清单顺序排列 VTP 文件字节。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/octet-stream": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_configurations_api_visualizations_get: {
        parameters: {
            query: {
                /** @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。 */
                context_id: string;
                include_exports?: boolean;
                include_assets?: boolean;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 返回当前授权项目和任务作用域内的配置列表。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    save_configuration_api_visualizations_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description 返回配置身份、修订及内容摘要；保存来源引用和参数，不复制原网格。 */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    read_configuration_api_visualizations__visualization_id__get: {
        parameters: {
            query: {
                /** @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。 */
                context_id: string;
                /** @description 固定配置修订号；读取时省略表示最新修订。 */
                revision?: number | null;
            };
            header?: never;
            path: {
                /** @description 已保存的可视化配置标识。 */
                visualization_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 返回指定固定修订；省略revision时读取最新修订。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_task_visualization_api_visualizations__visualization_id__exports_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 已保存的可视化配置标识。 */
                visualization_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description 返回输出任务清单，随后轮询状态；只对指定已保存修订生成产物。 */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ExportJob"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    export_status_api_visualizations__visualization_id__exports__export_id__get: {
        parameters: {
            query: {
                /** @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。 */
                context_id: string;
            };
            header?: never;
            path: {
                /** @description 已保存的可视化配置标识。 */
                visualization_id: string;
                /** @description 输出任务标识。 */
                export_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 返回运行、成功、失败或取消状态、帧进度及已提交文件清单。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ExportJob"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    cancel_export_api_visualizations__visualization_id__exports__export_id__cancel_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                /** @description 已保存的可视化配置标识。 */
                visualization_id: string;
                /** @description 输出任务标识。 */
                export_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": {
                    [key: string]: unknown;
                };
            };
        };
        responses: {
            /** @description 返回取消后的任务清单；不删除已有成功修订或原始网格。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ExportJob"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    download_export_api_visualizations__visualization_id__exports__export_id__files__name__get: {
        parameters: {
            query: {
                /** @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。 */
                context_id: string;
            };
            header?: never;
            path: {
                /** @description 已保存的可视化配置标识。 */
                visualization_id: string;
                /** @description 输出任务标识。 */
                export_id: string;
                /** @description 输出成功清单中的文件名，不能使用任意路径。 */
                name: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 返回成功清单中的文件字节及下载文件名；未提交文件拒绝下载。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    upload_recording_api_visualizations__visualization_id__recordings_post: {
        parameters: {
            query: {
                /** @description 可信上下文标识。由启动配置或受控登记取得；必须与当前会话一致。 */
                context_id: string;
                /** @description 本次录制所属的已保存配置修订号，必须明确指定。 */
                revision: number;
            };
            header?: never;
            path: {
                /** @description 已保存的可视化配置标识。 */
                visualization_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 接收WebM原始字节并返回输出清单；上限256MiB。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ExportJob"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    frontend_not_served_workspace_get: {
        parameters: {
            query?: {
                path?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 后端不提供工作台HTML，实际返回503及frontend_not_served错误。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    frontend_not_served_workspace__path__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                path: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description 后端不提供工作台HTML，实际返回503及frontend_not_served错误。 */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
}
