"""DELEGATE-ENG-003 数据层异常。"""


class DataSpecError(ValueError):
    """数据规范或口径错误。"""


class BlockedDatasetError(DataSpecError):
    """数据集被审计判定为阻断，禁止进入正式/规模使用。"""


class IntegrityError(DataSpecError):
    """哈希、分块网格或完整性校验不通过。"""


class MissingDependencyError(ImportError):
    """可选的本地依赖（numpy/netCDF4/blosc）不可用。"""
