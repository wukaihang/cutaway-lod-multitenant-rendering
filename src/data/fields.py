"""字段类型分类：连续量与类别量严格分离。

事实来源：docs/audit/asset_inventory.md 与 manifests/audit/dataset_audit.tsv。
类别字段一律禁止插值；proxy 只能用保持合法类别的聚合。
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Optional, Tuple

from .errors import DataSpecError


class FieldKind(str, Enum):
    CONTINUOUS = "continuous"
    CATEGORICAL = "categorical"
    SPATIAL_COORD = "spatial_coord"
    METADATA = "metadata"
    MASK = "mask"


VOLUME_FIELD_KINDS = (FieldKind.CONTINUOUS, FieldKind.CATEGORICAL)


@dataclass(frozen=True)
class FieldSpec:
    name: str
    kind: FieldKind
    dtype: str
    fill_value: Optional[object] = None
    categories: Tuple[int, ...] = ()
    category_count: Optional[int] = None
    categories_unverified: bool = False
    units: str = ""
    interpolation_allowed: bool = False
    note: str = ""

    def to_dict(self):
        return {
            "name": self.name,
            "kind": self.kind.value,
            "dtype": self.dtype,
            "fill_value": self.fill_value,
            "categories": list(self.categories),
            "category_count": self.category_count,
            "categories_unverified": self.categories_unverified,
            "units": self.units,
            "interpolation_allowed": self.interpolation_allowed,
            "note": self.note,
        }


def _c(*args, **kwargs):
    return FieldSpec(*args, **kwargs)


# 每个 asset 的字段清单。未列出的字段不得假定存在。
FIELD_SPECS: Dict[str, Tuple[FieldSpec, ...]] = {
    "D1": (
        _c("labels", FieldKind.CATEGORICAL, "int32", categories=(0, 1, 2, 3, 4, 5),
           note="AdaSemSeg F3 类别 0..5"),
        _c("attribute__seismic_amplitude", FieldKind.CONTINUOUS, "float32",
           interpolation_allowed=True, note="地震振幅连续量"),
        _c("spacing", FieldKind.SPATIAL_COORD, "float64"),
        _c("metadata_utf8", FieldKind.METADATA, "str"),
    ),
    "D2": (
        _c("labels", FieldKind.CATEGORICAL, "int32", categories=(1, 2, 3, 4, 5, 6, 7),
           note="Penobscot 类别 1..7，裁剪内无 0"),
        _c("attribute__seismic_amplitude", FieldKind.CONTINUOUS, "float32",
           interpolation_allowed=True),
        _c("spacing", FieldKind.SPATIAL_COORD, "float64"),
        _c("metadata_utf8", FieldKind.METADATA, "str"),
    ),
    "D3": (
        _c("labels", FieldKind.CATEGORICAL, "int32", categories=(0, 1, 2, 3, 4, 5),
           note="与 D4 同源逐元素一致"),
        _c("attribute__seismic_amplitude", FieldKind.CONTINUOUS, "float32",
           interpolation_allowed=True),
        _c("spacing", FieldKind.SPATIAL_COORD, "float64"),
        _c("metadata_utf8", FieldKind.METADATA, "str"),
    ),
    "D4": (
        _c("labels", FieldKind.CATEGORICAL, "int32", categories=(0, 1, 2, 3, 4, 5),
           note="正式测区，结构保真参考"),
        _c("attribute__seismic_amplitude", FieldKind.CONTINUOUS, "float32",
           interpolation_allowed=True),
        _c("spacing", FieldKind.SPATIAL_COORD, "float64"),
        _c("metadata_utf8", FieldKind.METADATA, "str"),
    ),
    "D5": (
        _c("vp", FieldKind.CONTINUOUS, "float32", units="m/s",
           interpolation_allowed=True, note="纵波速度，连续量"),
        _c("zone_id", FieldKind.CATEGORICAL, "uint8", category_count=36,
           categories_unverified=True,
           note="36 类地质分区（含空值/water）；类别量，禁止按连续量插值；"
                "合法类别不等于稀有薄层已保真"),
        _c("metadata", FieldKind.METADATA, "U2083",
           note="元数据，不是体字段"),
    ),
    "D6": (
        _c("strat", FieldKind.CATEGORICAL, "int16", fill_value=0,
           categories_unverified=True,
           note="正式 NetCDF4 地层类别，fill=0（掩码：value != 0）；"
                "有效单元 235066366；具体类别集合待冻结"),
        _c("lithok", FieldKind.CATEGORICAL, "int16", fill_value=-127,
           categories_unverified=True,
           note="正式 NetCDF4 岩性类别，fill=-127（掩码：value != -127）；"
                "有效单元 235066366；类别集合待冻结"),
        _c("onz_lk", FieldKind.CATEGORICAL, "int16", fill_value=-127,
           categories_unverified=True,
           note="正式 NetCDF4 类别字段，fill=-127（掩码：value != -127）；"
                "有效单元 235066366；类别集合待冻结"),
        _c("x", FieldKind.SPATIAL_COORD, "int32",
           note="坐标轴（x 间距 100m），不是体数据字段"),
        _c("y", FieldKind.SPATIAL_COORD, "int32",
           note="坐标轴（y 间距 100m），不是体数据字段"),
        _c("z", FieldKind.SPATIAL_COORD, "float32",
           note="坐标轴（z 间距 0.5m），不是体数据字段"),
    ),
    "D6-preview": (
        _c("strat", FieldKind.CATEGORICAL, "int16", fill_value=0, categories_unverified=True),
        _c("lithok", FieldKind.CATEGORICAL, "int16", fill_value=-127, categories_unverified=True),
        _c("onz_lk", FieldKind.CATEGORICAL, "int16", fill_value=-127, categories_unverified=True),
        _c("x", FieldKind.SPATIAL_COORD, "int32"),
        _c("y", FieldKind.SPATIAL_COORD, "int32"),
        _c("z", FieldKind.SPATIAL_COORD, "float32"),
    ),
    "D6-pilot-npz": (
        _c("labels", FieldKind.CATEGORICAL, "int32", categories=tuple(range(0, 9)),
           note="先导小样类别 0..8，禁止用于 D6 规模/显存主张"),
        _c("attribute__model_uncertainty", FieldKind.CONTINUOUS, "float32",
           interpolation_allowed=True, note="0..100 连续量"),
        _c("spacing", FieldKind.SPATIAL_COORD, "float64"),
        _c("metadata_utf8", FieldKind.METADATA, "str"),
    ),
    "D7-original": (
        _c("near_angle_stack_amplitude", FieldKind.CONTINUOUS, "float32",
           interpolation_allowed=True,
           note="单振幅，无解释标签；只做振幅结构/梯度评价"),
    ),
    # D7-extended A4 键齐但未生成成品，fail closed，不登记可用字段。
    "D7-extended": (),
    # 共享分块缓存不是体数据，不提供字段。
    "D7-shared-chunks": (),
}


def is_volume_field(spec: FieldSpec) -> bool:
    """仅连续/类别字段可作体字段；坐标、元数据与掩码不是正式体。"""
    return spec.kind in VOLUME_FIELD_KINDS


def field_spec(asset_id: str, field_name: str) -> FieldSpec:
    specs = FIELD_SPECS.get(asset_id)
    if specs is None:
        raise DataSpecError("未知 asset_id: %r" % asset_id)
    for spec in specs:
        if spec.name == field_name:
            return spec
    raise DataSpecError("asset %s 未登记字段 %r" % (asset_id, field_name))


def validate_field_spec(spec: FieldSpec) -> None:
    if spec.kind == FieldKind.CATEGORICAL and spec.interpolation_allowed:
        raise DataSpecError(
            "类别字段不得插值: %s (kind=%s)" % (spec.name, spec.kind.value))
    if spec.kind == FieldKind.CATEGORICAL:
        if not spec.categories and spec.category_count is None and \
                not spec.categories_unverified:
            raise DataSpecError(
                "类别字段必须登记 categories / category_count，或显式标记待核验: %s" % spec.name)
        if spec.categories and spec.category_count is not None and \
                len(set(spec.categories)) != spec.category_count:
            raise DataSpecError(
                "类别数不符: %s 期望 %d，实际 %d" %
                (spec.name, spec.category_count, len(set(spec.categories))))
    if spec.kind == FieldKind.CONTINUOUS and not spec.interpolation_allowed:
        # 连续量可以禁止插值（如未生成数据集），此处仅提示不做强约束。
        pass


def validate_all_field_specs() -> None:
    for specs in FIELD_SPECS.values():
        for spec in specs:
            validate_field_spec(spec)
