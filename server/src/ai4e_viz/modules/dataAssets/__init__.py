"""三维来源登记与固定文件身份门面。"""
from .application import (
    UPLOAD_ROOT_ID,
    list_data_assets,
    register_uploaded_asset,
    register_uploaded_batch,
    resolve_data_asset_file,
)
from .repository import get_artifact
from .externalSources import (
    dependency_snapshot,
    fingerprint as source_fingerprint,
    inspect_composite_references,
    resolve_external,
    verify_dependency_member,
)
from .serverFiles import (
    DATA_SUFFIXES,
    default_file_roots,
    example_binding,
    list_examples,
    list_server_files,
    locate_server_file,
    normalize_file_roots,
    server_file_binding,
    server_path,
    source_binding,
)
from .upload_storage import resolve_task_upload_path
from .jobResults import job_results, job_results_summary, job_result_bindings
from .formats import format_fields, session_limits
from .access import (
    AccessContexts,
    request_grant,
    recheck_grant,
    AccessDenied,
    access_enabled,
    active_access_context,
    authorize_context,
    rebuild_task_bindings,
    remember_context_sources,
    task_visualization_scope,
)
from .repository import get_access_context as stored_access_context
from .dataPreview import preview_data_file
from .formats import MEDIA_SUFFIXES, PREVIEW_DATA_SUFFIXES

from .downloads import file_members, task_uploads
from .jobResults import resolve_job_download
