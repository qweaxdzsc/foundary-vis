"""三维来源登记与固定文件身份门面。"""
from .application import list_data_assets, register_uploaded_asset, resolve_data_asset_file
from .repository import get_artifact
from .externalSources import fingerprint as source_fingerprint, resolve_external, dependency_snapshot
from .serverFiles import list_server_files, locate_server_file, server_file_binding, list_examples, example_binding
from .serverFiles import default_file_roots, normalize_file_roots

from .jobResults import job_results, job_results_summary, job_result_bindings
from .formats import session_limits

from .access import AccessContexts, AccessDenied, access_enabled, authorize_context, active_access_context, remember_context_sources
from .repository import get_access_context as stored_access_context
