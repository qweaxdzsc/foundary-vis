/** 后端契约生成文件，请勿手工编辑。 */
export interface paths {
    "/report/api/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Health
         * @description 返回本实例程序版本，健康响应不代表产品验收。
         */
        get: operations["health_report_api_health_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/context": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Task Context
         * @description 筛选和可编辑状态不由宿主角色或当前列表页推断。
         */
        get: operations["task_context_report_api_projects__project__tasks__task__context_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/jobs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Jobs
         * @description 从真实作业目录加载，不依赖MLflow是否开启。
         */
        get: operations["jobs_report_api_projects__project__tasks__task__jobs_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/jobs/{run}/catalog": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Catalog
         * @description 每个来源独立读取，目录不加载所有素材字节。
         */
        get: operations["catalog_report_api_projects__project__tasks__task__jobs__run__catalog_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Preview
         * @description 明确的预览请求不保存报告数据。
         */
        post: operations["preview_report_api_projects__project__tasks__task__preview_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Reports
         * @description 查询当前任务的报告，权限和范围由依赖确定。
         */
        get: operations["list_reports_report_api_projects__project__tasks__task__reports_get"];
        put?: never;
        /**
         * Create Report
         * @description 创建第一份非空意图的报告，后端仍验证完整文档。
         */
        post: operations["create_report_report_api_projects__project__tasks__task__reports_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{identity}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Read Report
         * @description 只读当前任务中的报告，不向其他任务泄露存在性。
         */
        get: operations["read_report_report_api_projects__project__tasks__task__reports__identity__get"];
        put?: never;
        post?: never;
        /**
         * Delete Report
         * @description 软删除后仍保留恢复所需资源。
         */
        delete: operations["delete_report_report_api_projects__project__tasks__task__reports__identity__delete"];
        options?: never;
        head?: never;
        /**
         * Rename Report
         * @description 重命名也不得覆盖其他编辑者修订。
         */
        patch: operations["rename_report_report_api_projects__project__tasks__task__reports__identity__patch"];
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{identity}/draft": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * Save Draft
         * @description 原子保存草稿并交还新修订。
         */
        put: operations["save_draft_report_api_projects__project__tasks__task__reports__identity__draft_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{identity}/duplicate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Duplicate Report
         * @description 复制布局与引用，不复制快照文件。
         */
        post: operations["duplicate_report_report_api_projects__project__tasks__task__reports__identity__duplicate_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{identity}/restore": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Restore Report
         * @description 在宽限期内恢复同一份报告。
         */
        post: operations["restore_report_report_api_projects__project__tasks__task__reports__identity__restore_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{report_id}/drafting/evidence": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Evidence
         * @description 返回脱敏证据包，此动作本身不调用模型或发送消息。
         */
        post: operations["evidence_report_api_projects__project__tasks__task__reports__report_id__drafting_evidence_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{report_id}/drafting/validate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Validate
         * @description 合法建议仍只是预览，接受须走正常草稿命令和修订校验。
         */
        post: operations["validate_report_api_projects__project__tasks__task__reports__report_id__drafting_validate_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{report_id}/exports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Create Export
         * @description 导出允许阅读成员发起，202只是受理。
         */
        post: operations["create_export_report_api_projects__project__tasks__task__reports__report_id__exports_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{report_id}/exports/{identity}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export Status
         * @description 查询当前报告的固定修订导出状态。
         */
        get: operations["export_status_report_api_projects__project__tasks__task__reports__report_id__exports__identity__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{report_id}/exports/{identity}/file": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Export File
         * @description 下载只从成功清单取字节，文件名不来自客户端。
         */
        get: operations["export_file_report_api_projects__project__tasks__task__reports__report_id__exports__identity__file_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{report_id}/mcp": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Mcp
         * @description 单请求 JSON-RPC；不接受客户端传入的任务身份、权限或任意工具名。
         */
        post: operations["mcp_report_api_projects__project__tasks__task__reports__report_id__mcp_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{report_id}/operations/{identity}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Operation
         * @description 返回可恢复状态和点数/页数，不返回检查点或凭据。
         */
        get: operations["operation_report_api_projects__project__tasks__task__reports__report_id__operations__identity__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{report_id}/operations/{identity}/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Cancel
         * @description 取消不会删除旧快照或撤下已有元素。
         */
        post: operations["cancel_report_api_projects__project__tasks__task__reports__report_id__operations__identity__cancel_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{report_id}/operations/{identity}/resume": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Resume
         * @description 新登录后使用当前用户凭据续取。
         */
        post: operations["resume_report_api_projects__project__tasks__task__reports__report_id__operations__identity__resume_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{report_id}/publications": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Publications
         * @description 返回当前任务报告的发布目录。
         */
        get: operations["publications_report_api_projects__project__tasks__task__reports__report_id__publications_get"];
        put?: never;
        /**
         * Publish
         * @description 发布为不可改写版本，不自动对外公开。
         */
        post: operations["publish_report_api_projects__project__tasks__task__reports__report_id__publications_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{report_id}/publications/{identity}/file": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Publication File
         * @description 以附件下载历史HTML，避免在应用域执行离线脚本。
         */
        get: operations["publication_file_report_api_projects__project__tasks__task__reports__report_id__publications__identity__file_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{report_id}/publications/{identity}/view": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Publication View
         * @description 历史阅读保留任务鉴权，CSP沙箱隔离应用域且内容永远取固定HTML。
         */
        get: operations["publication_view_report_api_projects__project__tasks__task__reports__report_id__publications__identity__view_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{report_id}/snapshots": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Create Snapshot
         * @description 异步收集完整数据；202只是操作已受理。
         */
        post: operations["create_snapshot_report_api_projects__project__tasks__task__reports__report_id__snapshots_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{report_id}/snapshots/{identity}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Read Snapshot
         * @description 只有当前报告实际引用的已提交内容可以读取。
         */
        get: operations["read_snapshot_report_api_projects__project__tasks__task__reports__report_id__snapshots__identity__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{report_id}/snapshots/{identity}/files/{name}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Read File
         * @description 根据成功清单下载字节，不公开裸文件系统路径。
         */
        get: operations["read_file_report_api_projects__project__tasks__task__reports__report_id__snapshots__identity__files__name__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/reports/{report_id}/uploads": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Upload
         * @description 原始请求流有总量限制；内容真实探测，不接收文件系统路径。
         */
        post: operations["upload_report_api_projects__project__tasks__task__reports__report_id__uploads_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/templates": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Listing
         * @description 列出已核验团队的结构模板。
         */
        get: operations["listing_report_api_projects__project__tasks__task__templates_get"];
        put?: never;
        /**
         * Create
         * @description 首次保存只存结构，不复制原任务科学数据。
         */
        post: operations["create_report_api_projects__project__tasks__task__templates_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/templates/{identity}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * Update
         * @description 更新独立模板修订。
         */
        put: operations["update_report_api_projects__project__tasks__task__templates__identity__put"];
        post?: never;
        /**
         * Delete
         * @description 删除后既有报告仍保留自己的文档。
         */
        delete: operations["delete_report_api_projects__project__tasks__task__templates__identity__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/report/api/projects/{project}/tasks/{task}/templates/{identity}/apply": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Apply
         * @description 先核验每个目标作业，再返回需要重新固化的草稿结构。
         */
        post: operations["apply_report_api_projects__project__tasks__task__templates__identity__apply_post"];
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
         * ApplyTemplate
         * @description 目标作业身份还要经过Control核验，模板不授予跨任务访问。
         */
        ApplyTemplate: {
            /** Jobs */
            jobs?: components["schemas"]["Job"][];
        };
        /**
         * Command
         * @description 所有修改都有稳定请求身份，便于安全重试。
         */
        Command: {
            /** Request Id */
            request_id: string;
        };
        /**
         * CreateReport
         * @description 第一次实际编辑时提交初始文档。
         */
        CreateReport: {
            document?: components["schemas"]["Document"];
            /**
             * Name
             * @default 未命名报告
             */
            name: string;
            /** Request Id */
            request_id: string;
        };
        /**
         * DeleteTemplate
         * @description 删除必须基于读到的模板修订。
         */
        DeleteTemplate: {
            /** Expected Revision */
            expected_revision: number;
        };
        /**
         * Document
         * @description 报告可编辑文档，科学内容只通过快照身份引用。
         */
        Document: {
            /** Current Job */
            current_job?: string | null;
            /** Elements */
            elements?: components["schemas"]["Element"][];
            /** Jobs */
            jobs?: components["schemas"]["Job"][];
            /**
             * Schema
             * @default 1
             * @constant
             */
            schema: 1;
            /** Tiles */
            tiles?: components["schemas"]["Tile"][];
        };
        /**
         * Element
         * @description 保存元素的呈现声明与不可变快照引用。
         */
        Element: {
            /** Id */
            id: string;
            /** Jobs */
            jobs?: string[];
            layout?: components["schemas"]["Layout"];
            /** Settings */
            settings?: {
                [key: string]: unknown;
            };
            /** Snapshots */
            snapshots?: {
                [key: string]: string;
            };
            /** Sources */
            sources?: components["schemas"]["SourceRef"][];
            /** Type */
            type: string;
            /**
             * Version
             * @default 1
             */
            version: number;
        };
        /**
         * EvidenceRequest
         * @description 只能请求当前报告实际引用的证据。
         */
        EvidenceRequest: {
            /** Snapshots */
            snapshots: string[];
        };
        /**
         * ExportCommand
         * @description 只允许已有导出格式，发布版选择同样受报告权限控制。
         */
        ExportCommand: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * Format
             * @enum {string}
             */
            format: "html" | "pdf" | "zip" | "docx" | "pptx";
            /** Publication */
            publication?: string | null;
            /** Request Id */
            request_id: string;
        };
        /**
         * FixedCommand
         * @description 固定调用意图和草稿修订，不能悄悄导出另一个版本。
         */
        FixedCommand: {
            /** Expected Revision */
            expected_revision: number;
            /** Request Id */
            request_id: string;
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /**
         * Job
         * @description 报告内加载的作业身份与稳定呈现配置。
         */
        Job: {
            /**
             * Color
             * @default #1677ff
             */
            color: string;
            /** Compilation Id */
            compilation_id?: string | null;
            /** Created At */
            created_at?: string | null;
            /**
             * Display Name
             * @default
             */
            display_name: string;
            /** Key */
            key: string;
            /** Revision */
            revision: number;
            /** Run Id */
            run_id?: string | null;
            /**
             * Status
             * @default
             */
            status: string;
            /** Version Id */
            version_id: string;
            /**
             * Version Name
             * @default
             */
            version_name: string;
        };
        /**
         * Layout
         * @description 十二列整数网格布局。
         */
        Layout: {
            /**
             * H
             * @default 8
             */
            h: number;
            /**
             * W
             * @default 6
             */
            w: number;
            /**
             * X
             * @default 0
             */
            x: number;
            /**
             * Y
             * @default 0
             */
            y: number;
        };
        /**
         * Preview
         * @description 预览使用逻辑来源，而不是任意URL或服务器路径。
         */
        Preview: {
            job: components["schemas"]["Job"];
            source: components["schemas"]["SourceRef"];
        };
        /**
         * RenameReport
         * @description 带修订的名称修改。
         */
        RenameReport: {
            /** Expected Revision */
            expected_revision: number;
            /** Name */
            name: string;
            /** Request Id */
            request_id: string;
        };
        /**
         * ReportListItem
         * @description 列表显示已加载作业的检索投影。
         */
        ReportListItem: {
            /** Created At */
            created_at: string;
            /** Created By */
            created_by: string;
            /** Deleted At */
            deleted_at: string | null;
            /** Id */
            id: string;
            /** Jobs */
            jobs: {
                [key: string]: string | null;
            }[];
            /** Name */
            name: string;
            /** Project Id */
            project_id: string;
            /** Revision */
            revision: number;
            /** Task Id */
            task_id: string;
            /** Updated At */
            updated_at: string;
            /** Updated By */
            updated_by: string;
        };
        /**
         * ReportPage
         * @description 每页20份的查询结果。
         */
        ReportPage: {
            /** Items */
            items: components["schemas"]["ReportListItem"][];
            /** Page */
            page: number;
            /** Page Size */
            page_size: number;
            /** Total */
            total: number;
        };
        /**
         * ReportRecord
         * @description 详情与保存响应的完整类型契约。
         */
        ReportRecord: {
            /** Capabilities */
            capabilities?: {
                [key: string]: boolean;
            };
            /** Created At */
            created_at: string;
            /** Created By */
            created_by: string;
            /** Deleted At */
            deleted_at: string | null;
            document: components["schemas"]["Document"];
            /** Id */
            id: string;
            /** Name */
            name: string;
            /** Project Id */
            project_id: string;
            /** Revision */
            revision: number;
            /** Task Id */
            task_id: string;
            /** Updated At */
            updated_at: string;
            /** Updated By */
            updated_by: string;
        };
        /**
         * RevisionCommand
         * @description 基于已读取修订的修改意图。
         */
        RevisionCommand: {
            /** Expected Revision */
            expected_revision: number;
            /** Request Id */
            request_id: string;
        };
        /**
         * SaveDraft
         * @description 保存布局、设置与快照引用。
         */
        SaveDraft: {
            document: components["schemas"]["Document"];
            /** Expected Revision */
            expected_revision: number;
            /** Name */
            name?: string | null;
            /** Request Id */
            request_id: string;
        };
        /**
         * SaveTemplate
         * @description 从报告固定修订提取结构，禁止客户端直接提交快照或模板正文。
         */
        SaveTemplate: {
            /** Expected Revision */
            expected_revision?: number | null;
            /** Name */
            name: string;
            /** Report Id */
            report_id: string;
            /** Report Revision */
            report_revision: number;
        };
        /**
         * SnapshotRequest
         * @description 服务端白名单确定生产器，客户端不能提交脚本或任意URL。
         */
        SnapshotRequest: {
            job: components["schemas"]["Job"];
            /**
             * Kind
             * @enum {string}
             */
            kind: "job-info" | "steps" | "environment" | "key-metrics" | "workflow-canvas" | "parameters" | "yaml" | "metric-curve" | "image" | "table" | "visualization" | "scene3d" | "video";
            /** Request Id */
            request_id: string;
            /** Sources */
            sources?: components["schemas"]["SourceRef"][];
        };
        /**
         * SourceRef
         * @description 跨作业可复用的逻辑选择条件，不把上游文件ID当来源身份。
         */
        SourceRef: {
            /**
             * Attempt
             * @default latest
             */
            attempt: number | "latest";
            /** Call Path */
            call_path?: string | null;
            /** Case */
            case?: string | null;
            /** Export Id */
            export_id?: string | null;
            /** Key */
            key?: string | null;
            /**
             * Kind
             * @enum {string}
             */
            kind: "run" | "compilation" | "environment" | "metric" | "monitor-image" | "artifact" | "visualization" | "geometry" | "upload";
            /** Path */
            path?: string | null;
            /** Revision */
            revision?: number | null;
            /** Step */
            step?: number | null;
            /** Step Id */
            step_id?: string | null;
            /** Visualization Id */
            visualization_id?: string | null;
        };
        /**
         * SuggestionRequest
         * @description 文本与数值分段，数值片段必须携带证据身份。
         */
        SuggestionRequest: {
            /** Blocks */
            blocks: {
                [key: string]: unknown;
            }[];
            /** Digest */
            digest: string;
            /** Snapshots */
            snapshots: string[];
        };
        /**
         * Tile
         * @description 导入左侧的素材条件；实际文件身份只在快照来源中保存。
         */
        Tile: {
            /** Id */
            id: string;
            /** Jobs */
            jobs?: string[];
            /**
             * Label
             * @default
             */
            label: string;
            source: components["schemas"]["SourceRef"];
            /** Sources */
            sources?: components["schemas"]["SourceRef"][];
            /** Type */
            type: string;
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
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    health_report_api_health_get: {
        parameters: {
            query?: never;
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
        };
    };
    task_context_report_api_projects__project__tasks__task__context_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project: string;
                task: string;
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
    jobs_report_api_projects__project__tasks__task__jobs_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project: string;
                task: string;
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
    catalog_report_api_projects__project__tasks__task__jobs__run__catalog_get: {
        parameters: {
            query: {
                version_id: string;
                source?: "overview" | "metrics" | "images" | "artifacts" | "visualizations";
                refresh?: boolean;
            };
            header?: never;
            path: {
                run: string;
                project: string;
                task: string;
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
    preview_report_api_projects__project__tasks__task__preview_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Preview"];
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
    list_reports_report_api_projects__project__tasks__task__reports_get: {
        parameters: {
            query?: {
                q?: string;
                version?: string[];
                updater?: string | null;
                deleted?: boolean;
                sort?: string;
                direction?: string;
                page?: number;
            };
            header?: never;
            path: {
                project: string;
                task: string;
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
                    "application/json": components["schemas"]["ReportPage"];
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
    create_report_report_api_projects__project__tasks__task__reports_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CreateReport"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReportRecord"];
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
    read_report_report_api_projects__project__tasks__task__reports__identity__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identity: string;
                project: string;
                task: string;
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
                    "application/json": components["schemas"]["ReportRecord"];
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
    delete_report_report_api_projects__project__tasks__task__reports__identity__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identity: string;
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RevisionCommand"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReportRecord"];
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
    rename_report_report_api_projects__project__tasks__task__reports__identity__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identity: string;
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RenameReport"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReportRecord"];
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
    save_draft_report_api_projects__project__tasks__task__reports__identity__draft_put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identity: string;
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SaveDraft"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReportRecord"];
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
    duplicate_report_report_api_projects__project__tasks__task__reports__identity__duplicate_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identity: string;
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Command"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReportRecord"];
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
    restore_report_report_api_projects__project__tasks__task__reports__identity__restore_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identity: string;
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RevisionCommand"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReportRecord"];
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
    evidence_report_api_projects__project__tasks__task__reports__report_id__drafting_evidence_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["EvidenceRequest"];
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
    validate_report_api_projects__project__tasks__task__reports__report_id__drafting_validate_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SuggestionRequest"];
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
    create_export_report_api_projects__project__tasks__task__reports__report_id__exports_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ExportCommand"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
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
    export_status_report_api_projects__project__tasks__task__reports__report_id__exports__identity__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
                identity: string;
                project: string;
                task: string;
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
    export_file_report_api_projects__project__tasks__task__reports__report_id__exports__identity__file_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
                identity: string;
                project: string;
                task: string;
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
    mcp_report_api_projects__project__tasks__task__reports__report_id__mcp_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
                project: string;
                task: string;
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
    operation_report_api_projects__project__tasks__task__reports__report_id__operations__identity__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
                identity: string;
                project: string;
                task: string;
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
    cancel_report_api_projects__project__tasks__task__reports__report_id__operations__identity__cancel_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
                identity: string;
                project: string;
                task: string;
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
    resume_report_api_projects__project__tasks__task__reports__report_id__operations__identity__resume_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
                identity: string;
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            202: {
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
    publications_report_api_projects__project__tasks__task__reports__report_id__publications_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
                project: string;
                task: string;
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
    publish_report_api_projects__project__tasks__task__reports__report_id__publications_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["FixedCommand"];
            };
        };
        responses: {
            /** @description Successful Response */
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
    publication_file_report_api_projects__project__tasks__task__reports__report_id__publications__identity__file_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
                identity: string;
                project: string;
                task: string;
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
    publication_view_report_api_projects__project__tasks__task__reports__report_id__publications__identity__view_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
                identity: string;
                project: string;
                task: string;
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
    create_snapshot_report_api_projects__project__tasks__task__reports__report_id__snapshots_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SnapshotRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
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
    read_snapshot_report_api_projects__project__tasks__task__reports__report_id__snapshots__identity__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
                identity: string;
                project: string;
                task: string;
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
    read_file_report_api_projects__project__tasks__task__reports__report_id__snapshots__identity__files__name__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                report_id: string;
                identity: string;
                name: string;
                project: string;
                task: string;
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
    upload_report_api_projects__project__tasks__task__reports__report_id__uploads_post: {
        parameters: {
            query: {
                kind: "image" | "video";
            };
            header?: never;
            path: {
                report_id: string;
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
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
    listing_report_api_projects__project__tasks__task__templates_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project: string;
                task: string;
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
    create_report_api_projects__project__tasks__task__templates_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SaveTemplate"];
            };
        };
        responses: {
            /** @description Successful Response */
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
    update_report_api_projects__project__tasks__task__templates__identity__put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identity: string;
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SaveTemplate"];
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
    delete_report_api_projects__project__tasks__task__templates__identity__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identity: string;
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DeleteTemplate"];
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
    apply_report_api_projects__project__tasks__task__templates__identity__apply_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                identity: string;
                project: string;
                task: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ApplyTemplate"];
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
}
