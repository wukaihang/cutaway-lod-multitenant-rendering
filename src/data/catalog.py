"""测区目录：逐行对应 manifests/audit/dataset_audit.tsv，审计结果优先。

本模块只登记审计事实，不读取原始数据。admitted=False 的资产禁止进入正式/规模使用。
"""
from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

from .errors import DataSpecError


@dataclass(frozen=True)
class HashInfo:
    algorithm: str = "sha256"
    recorded: Optional[str] = None
    status: str = "unverified"
    note: str = ""


@dataclass(frozen=True)
class DatasetSpec:
    asset_id: str
    dataset_id: str
    design_role: str
    admitted: bool
    storage: str
    source_path: str
    upstream_shape_xyz: str
    shape_zyx: Optional[Tuple[int, int, int]]
    fields: Tuple[str, ...]
    crop_xyz: str
    spacing: str
    size_bytes: Optional[int]
    hash: HashInfo
    coverage: str
    notes: str = ""
    forbidden_use: Tuple[str, ...] = ()
    axis_order: str = "zyx"

    def to_dict(self):
        return {
            "asset_id": self.asset_id,
            "dataset_id": self.dataset_id,
            "design_role": self.design_role,
            "admitted": self.admitted,
            "storage": self.storage,
            "source_path": self.source_path,
            "upstream_shape_xyz": self.upstream_shape_xyz,
            "shape_zyx": list(self.shape_zyx) if self.shape_zyx else None,
            "fields": list(self.fields),
            "crop_xyz": self.crop_xyz,
            "spacing": self.spacing,
            "axis_order": self.axis_order,
            "size_bytes": self.size_bytes,
            "hash": {
                "algorithm": self.hash.algorithm,
                "recorded": self.hash.recorded,
                "status": self.hash.status,
                "note": self.hash.note,
            },
            "coverage": self.coverage,
            "notes": self.notes,
            "forbidden_use": list(self.forbidden_use),
        }


_ROOT = "/nvme_data/wukaihang/multi-gpu-geological-rendering/datasets"
_OK = "OK recomputed 2026-12-17"

DATASET_CATALOG: Dict[str, DatasetSpec] = {
    "D1": DatasetSpec(
        "D1", "f3-adasemseg-facies-z255-y512-x401-v1",
        "pilot protocol/encoding/cost only; not in formal main table", False,
        "npz", _ROOT + "/processed/f3/f3-adasemseg-facies-z255-y512-x401-v1.npz",
        "401x701x255", (255, 512, 401),
        ("labels", "attribute__seismic_amplitude", "spacing", "metadata_utf8"),
        "z[0:255] y[94:606] x[0:401]", "sample_index; spacing=(1,1,1)", 193959427,
        HashInfo("sha256", "03159c92ef3f8638874b2837e5ce292c2bdbd61aef84db093a93d0f1f42d2dab", _OK),
        "full within crop", "AdaSemSeg F3，class 0..5；CC BY 4.0 processed",
        ("formal main table",),
    ),
    "D2": DatasetSpec(
        "D2", "penobscot-facies-z806-y320-x320-v1",
        "pilot cross-survey protocol check; not in formal main table", False,
        "npz", _ROOT + "/processed/penobscot/penobscot-facies-z806-y320-x320-v1.npz",
        "460x471x870", (806, 320, 320),
        ("labels", "attribute__seismic_amplitude", "spacing", "metadata_utf8"),
        "z[64:870] y[80:400] x[70:390]", "sample_index; spacing=(1,1,1)", 101191096,
        HashInfo("sha256", "dcebddbf9c0aba5201855342ecc22f9e43ce57a85770270f115144d4256d6595", _OK),
        "full within crop", "Penobscot，七类 1..7", ("formal main table",),
    ),
    "D3": DatasetSpec(
        "D3", "parihaka-facies-z512-y384-x384-v1",
        "pilot proxy/trajectory/link debug; not in formal main table", False,
        "npz", _ROOT + "/processed/parihaka/parihaka-facies-z512-y384-x384-v1.npz",
        "590x782x1006", (512, 384, 384),
        ("labels", "attribute__seismic_amplitude", "spacing", "metadata_utf8"),
        "z[384:896] y[384:768] x[0:384]", "sample_index; spacing=(1,1,1)", 100492801,
        HashInfo("sha256", "78e5d951031182101e30b51bc7cdcc30c0a1f3d9322ae1b8264c81c4ed60d4b3", _OK),
        "full within crop", "D4 严格子体，array_equal 已核",
        ("formal main table", "D4 规模/显存主张"),
    ),
    "D4": DatasetSpec(
        "D4", "parihaka-facies-full-z1006-y782-x590-v1",
        "formal survey D4; T2 medium labeled task; structure fidelity and state changes", True,
        "npz", _ROOT + "/processed/parihaka/parihaka-facies-full-z1006-y782-x590-v1.npz",
        "590x782x1006", (1006, 782, 590),
        ("labels", "attribute__seismic_amplitude", "spacing", "metadata_utf8"),
        "z[0:1006] y[0:782] x[0:590]", "sample_index; spacing=(1,1,1)", 616156064,
        HashInfo("sha256", "174370c164fde76c89d5a2b5586c436dccc76c9feae6e167654c30401ac905d7", _OK),
        "full volume", "正式测区；T2 绑定 D4；训练/测试分组须与 D3 一致",
    ),
    "D5": DatasetSpec(
        "D5", "usgs-sfcvm-v21-1-detailed-250m-v1",
        "formal survey D5; cross-type validation after freeze; T1 small task", True,
        "npz", _ROOT + "/processed/sfcvm/usgs-sfcvm-v21-1-detailed-250m-v1.npz",
        "4 vertex blocks; detailed domain", (187, 1141, 541),
        ("vp", "zone_id", "metadata"),
        "full detailed domain",
        "spacing_m_xyz=(250,250,250); origin_crs_xy=(99286.2,149980.5); outside=0",
        577166819,
        HashInfo("sha256", "1ad92c3749d7a36e6125671336a58849ab7236aad61c2ca6e432c32291ac677d", _OK),
        "full domain", "双字段确认：vp 连续、zone_id uint8 类别 36 类；462MB=vp 单字段口径",
        ("在未冻结前参与第三章调参",),
    ),
    "D6": DatasetSpec(
        "D6", "geotop-v01r6s1-x144-2191-y200-2247-z0-255",
        "formal survey D6 large multi-attribute block; T3 pressure", True,
        "netcdf4", _ROOT + "/raw/geotop-large/geotop-v01r6s1-x144-2191-y200-2247-z0-255.nc4",
        "2048x2048x256 xyz subset", (256, 2048, 2048),
        ("strat", "lithok", "onz_lk", "x", "y", "z"),
        "x[144:2191] y[200:2247] z[0:255] inclusive",
        "spacing_m_xyz=(100,100,0.5); spacing_m_zyx=(0.5,100,100); EPSG 7415; "
        "fill: strat=0, lithok=-127, onz_lk=-127; valid_cells=235066366", 316033088,
        HashInfo("sha256", "01e59e8fc81d8daa098f011bc3833e8585b8b5e204019ecb33378418266eb89c", _OK),
        "full large block", "正式大块仅压缩 NetCDF4，原生轴序 xyz 加载时转 zyx 并解码 fill；"
        "x/y/z 为坐标不是体字段；与 D6-preview、D6-pilot-npz 分离",
        ("用 NetCDF 文件大小推算驻留显存",),
        axis_order="xyz",
    ),
    "D6-preview": DatasetSpec(
        "D6-preview", "geotop-v01r6s1-x1428-1939-y902-1413-z0-191",
        "overlapping preview subregion of D6; multi-attribute diagnostic; not formal volume", False,
        "netcdf4", _ROOT + "/raw/geotop/geotop-v01r6s1-x1428-1939-y902-1413-z0-191.nc4",
        "512x512x192 xyz subset", (192, 512, 512),
        ("strat", "lithok", "onz_lk", "x", "y", "z"),
        "x[1428:1939] y[902:1413] z[0:191] inclusive",
        "100m x 100m x 0.5m", 31536977,
        HashInfo("sha256", "609dddebce1674e94cbb6864a20cde0d6d410cbc102a97f6ecdf0a05fef98607", _OK),
        "full preview", "完全包含于 D6-large；仅诊断，不是正式 D6 体",
        ("formal main table",),
        axis_order="xyz",
    ),
    "D6-pilot-npz": DatasetSpec(
        "D6-pilot-npz", "geotop-v01r6s1-z128-y160-x160-v1",
        "converted pilot sample only; not D6 formal scale", False,
        "npz", _ROOT + "/processed/geotop/geotop-v01r6s1-z128-y160-x160-v1.npz",
        "160x160x128 xyz crop", (128, 160, 160),
        ("labels", "attribute__model_uncertainty", "spacing", "metadata_utf8"),
        "subcrop of D6-preview", "spacing_zyx_m=(0.5,100,100)", 4137772,
        HashInfo("sha256", "c5c6372919936c079b478b393c35d8db13e359f515ab08532afcacc62314fa02", _OK),
        "full pilot", "仅先导小样，4MB；与正式 NetCDF 大块分离",
        ("formal main table", "D6 规模/显存/驻留主张"),
    ),
    "D7-original": DatasetSpec(
        "D7-original", "poseidon-near-z1501-y1536-x1536-v1",
        "formal survey D7 original crop; T4 baseline; main table", True,
        "npy", _ROOT + "/processed/poseidon/poseidon-near-z1501-y1536-x1536-v1/amplitude.npy",
        "3437x5053x1501 xyz source", (1501, 1536, 1536),
        ("near_angle_stack_amplitude",),
        "z[0:1501] y[1024:2560] x[640:2176]", "sample_index", 14165213312,
        HashInfo("sha256", "f6882cd6c3d90a911d97dbc41ed1ae630ce65878be788f65403c5913df6652af", _OK),
        "chunks 1728/1728; NPY hash OK", "原裁剪通过；无解释标签，仅振幅结构/梯度评价",
    ),
    "D7-shared-chunks": DatasetSpec(
        "D7-shared-chunks", "shared source_chunks of both Poseidon crops",
        "shared Blosc chunk cache; not a separate volume", False,
        "chunk_cache", _ROOT + "/processed/poseidon/poseidon-near-z1501-y1536-x1536-v1/source_chunks",
        "source chunks 128x128x128 xyz", None,
        (), "union of both crops", "Blosc; key=x-y-z.blosc", 15988610940,
        HashInfo("sha256", None, "初核：1728 OK、1343 无逐块哈希、3071 已解码；A4 补回键已有哈希，尚待独立解码"),
        "A4 快照：3072/3072", "A4 快照字节数为初核总量加补回的 1072 B；共享缓存目录禁止写入；不是独立体数据",
        ("write/modify", "formal main table"),
    ),
    "D7-extended": DatasetSpec(
        "D7-extended", "poseidon-near-z1501-y2048-x2048-v1",
        "E3-5 scale comparison candidate; NOT admitted", False,
        "symlink_dir", "/home/wukaihang/geo-data/poseidon/poseidon-near-z1501-y2048-x2048-v1",
        "3437x5053x1501 xyz source", None,
        ("near_angle_stack_amplitude",),
        "z[0:1501] y[1024:3072] x[512:2560]", "sample_index", 0,
        HashInfo("sha256", None, "NO manifest; 1728 shared hashes OK; 1343 hashless"),
        "A4 快照：3072/3072",
        "A4 已补回 12-22-0.blosc；无 manifest.json/amplitude.npy/日志；fail closed",
        ("E3-5", "T4 extended-crop pressure condition", "formal main table"),
    ),
}


def get_dataset(asset_id: str) -> DatasetSpec:
    if asset_id not in DATASET_CATALOG:
        raise DataSpecError("未知 asset_id: %r" % asset_id)
    return DATASET_CATALOG[asset_id]


def admitted_datasets() -> Tuple[DatasetSpec, ...]:
    return tuple(s for s in DATASET_CATALOG.values() if s.admitted)


def validate_catalog() -> None:
    ids = list(DATASET_CATALOG.keys())
    if len(ids) != len(set(ids)):
        raise DataSpecError("目录 asset_id 重复")
    for asset_id, spec in DATASET_CATALOG.items():
        if not spec.dataset_id:
            raise DataSpecError("asset %s 缺 dataset_id" % asset_id)
        forbidden = set(spec.forbidden_use)
        if spec.admitted and ("formal main table" in forbidden):
            raise DataSpecError("admitted 资产不得同时禁止正式主表: %s" % asset_id)
