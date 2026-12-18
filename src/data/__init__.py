"""DELEGATE-ENG-003 数据层公开接口。

从仓库根执行 Python：from src.data import ...
审计结果优先；本包默认不读取原始体数据，不写共享源目录。
"""
from .errors import (DataSpecError, BlockedDatasetError, IntegrityError,
                     MissingDependencyError)
from .catalog import (DATASET_CATALOG, DatasetSpec, HashInfo, get_dataset,
                      admitted_datasets, validate_catalog)
from .fields import (FieldKind, FieldSpec, FIELD_SPECS, field_spec, is_volume_field,
                     validate_field_spec, validate_all_field_specs)
from .hashutil import sha256_file, sha256_bytes, hash_matches
from .chunks import (CHUNK_XYZ, D7_ORIGINAL_CROP, D7_EXTENDED_CROP, D7_MISSING_KEY,
                     SHARED_SOURCE_DIR, SHARED_SOURCE_SYMLINK, ChunkReport,
                     chunk_key_range, expected_chunk_keys, validate_chunk_inventory,
                     validate_d7_original, validate_d7_extended,
                     assert_no_write_to_shared_source)
from .proxy import (ProxySpec, plan_proxy, build_proxy, verify_proxy, category_report)
from .scenes import (Identifier, TRAJECTORIES, TASK_CLASSES, LAYOUTS,
                     TASK_ASSET_BINDING, TASK_ALLOWED_ASSETS, MULTI_VIEW_LAYOUTS,
                     Scene, DEFAULT_SCENES, load_scene_config,
                     validate_identifiers, validate_scenes)
from .loading import (VolumeView, open_volume, resolve_source_path)

__all__ = [
    "DataSpecError", "BlockedDatasetError", "IntegrityError", "MissingDependencyError",
    "DATASET_CATALOG", "DatasetSpec", "HashInfo", "get_dataset", "admitted_datasets",
    "validate_catalog",
    "FieldKind", "FieldSpec", "FIELD_SPECS", "field_spec", "is_volume_field",
    "validate_field_spec", "validate_all_field_specs",
    "sha256_file", "sha256_bytes", "hash_matches",
    "CHUNK_XYZ", "D7_ORIGINAL_CROP", "D7_EXTENDED_CROP", "D7_MISSING_KEY",
    "SHARED_SOURCE_DIR", "SHARED_SOURCE_SYMLINK", "ChunkReport", "chunk_key_range",
    "expected_chunk_keys", "validate_chunk_inventory", "validate_d7_original",
    "validate_d7_extended", "assert_no_write_to_shared_source",
    "ProxySpec", "plan_proxy", "build_proxy", "verify_proxy", "category_report",
    "Identifier", "TRAJECTORIES", "TASK_CLASSES", "LAYOUTS", "TASK_ASSET_BINDING",
    "TASK_ALLOWED_ASSETS", "MULTI_VIEW_LAYOUTS",
    "Scene", "DEFAULT_SCENES", "load_scene_config",
    "validate_identifiers", "validate_scenes",
    "VolumeView", "open_volume", "resolve_source_path",
]
