"""场景编号与配置：A1–A3 / T1–T5 / L0–L2 唯一无冲突。

任务类绑定按顶层设计 §4.3 固定：
T1=D5、T2=D4、T3=D6 正式大块、T4=D7 原裁剪、T5=多对象/多视图组合。
场景“可绑定”（binding_status）与“性能已标定”（calibration_status）是两个独立状态；
当前全部场景均 bound 且 uncalibrated，性能数值须待 E4-1 实测，不在此处假定。
"""
import json
from dataclasses import dataclass, field
from typing import Dict, Iterable, Optional, Tuple

from .catalog import DATASET_CATALOG, get_dataset
from .errors import DataSpecError
from .fields import FieldKind, field_spec, is_volume_field


@dataclass(frozen=True)
class Identifier:
    code: str
    label: str
    description: str
    frozen: bool
    params: Tuple[str, ...] = ()

    def to_dict(self):
        return {
            "code": self.code, "label": self.label,
            "description": self.description, "frozen": self.frozen,
            "params": list(self.params),
        }


# 交互轨迹：参数须由 ENG-005 在先导后冻结；此处只定义语义，不编造相机矩阵。
TRAJECTORIES: Dict[str, Identifier] = {
    "A1": Identifier("A1", "平滑环绕/平移", "连续低角速度交互；用于连续交互反馈", False,
                     ("camera_path", "input_timing", "clipping", "transfer_function_id")),
    "A2": Identifier("A2", "缩放与剖切", "距离与剖切变化；用于状态变化与结构专项", False,
                     ("camera_path", "clip_planes", "transfer_function_id")),
    "A3": Identifier("A3", "快速旋转与视角跳变", "高角速度+传递函数切换；用于卡顿/过期专项", False,
                     ("camera_path", "view_jumps", "transfer_function_id")),
}

# 任务类：绑定已按顶层设计 §4.3 固定；frozen 表示绑定编号冻结，不等于性能已标定。
TASK_CLASSES: Dict[str, Identifier] = {
    "T1": Identifier("T1", "小型双字段任务", "D5 小体，跨类型验证；T1 绑定 D5；性能待标定", True),
    "T2": Identifier("T2", "中型有标签任务", "D4 正式体，中型有标签；T2 绑定 D4；性能待标定", True),
    "T3": Identifier("T3", "大型多属性任务", "D6 正式 NetCDF 大块，T3 压力；性能待标定", True),
    "T4": Identifier("T4", "超大规模单振幅任务", "D7 原裁剪，T4 基准；扩展裁剪 fail closed", True),
    "T5": Identifier("T5", "多对象/多视图组合", "正式测区多对象或多视图组合；至少提供 D4+L2 合法实例；性能待标定", True),
}

LAYOUTS: Dict[str, Identifier] = {
    "L0": Identifier("L0", "单视图", "一面板；面板集合冻结后校验一致性", False),
    "L1": Identifier("L1", "一主两副", "三面板；需冻结需更新面板集合", False),
    "L2": Identifier("L2", "同一体三方位", "三面板；需冻结需更新面板集合", False),
}

# 任务类 -> 单资产绑定（T1–T4）；T5 为多对象/多视图，不绑定单一资产。
TASK_ASSET_BINDING: Dict[str, Optional[str]] = {
    "T1": "D5",
    "T2": "D4",
    "T3": "D6",
    "T4": "D7-original",
    "T5": None,
}

# 任务类允许的正式测区集合；D1–D3、D6-preview、D6-pilot-npz、D7-shared-chunks、
# D7-extended 均不在此集合内，防止先导/预览/未准入资产进入正式场景。
TASK_ALLOWED_ASSETS: Dict[str, Tuple[str, ...]] = {
    "T1": ("D5",),
    "T2": ("D4",),
    "T3": ("D6",),
    "T4": ("D7-original",),
    "T5": ("D4", "D5", "D6", "D7-original"),
}

# 多视图布局：T5 至少须为多视图（L1/L2）；D4+L2 是最小合法实例。
MULTI_VIEW_LAYOUTS: Tuple[str, ...] = ("L1", "L2")

SCENE_BINDING_STATUSES: Tuple[str, ...] = ("bound",)
SCENE_CALIBRATION_STATUSES: Tuple[str, ...] = ("uncalibrated", "calibrated")

# 场景配置的必填键；与 manifests/schemas/scene.schema.json 保持一致。
SCENE_REQUIRED_KEYS: Tuple[str, ...] = (
    "scene_id", "asset_id", "fields", "trajectory", "task_class", "layout",
    "quality_tiers", "binding_status", "calibration_status",
)
SCENE_OPTIONAL_KEYS: Tuple[str, ...] = ("notes",)


@dataclass(frozen=True)
class Scene:
    scene_id: str
    asset_id: str
    fields: Tuple[str, ...]
    trajectory: str
    task_class: str
    layout: str
    quality_tiers: Tuple[str, ...]
    binding_status: str = "bound"
    calibration_status: str = "uncalibrated"
    notes: str = ""

    def to_dict(self):
        return {
            "scene_id": self.scene_id,
            "asset_id": self.asset_id,
            "fields": list(self.fields),
            "trajectory": self.trajectory,
            "task_class": self.task_class,
            "layout": self.layout,
            "quality_tiers": list(self.quality_tiers),
            "binding_status": self.binding_status,
            "calibration_status": self.calibration_status,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Scene":
        if not isinstance(data, dict):
            raise DataSpecError("场景配置必须是 JSON 对象")
        missing = [key for key in SCENE_REQUIRED_KEYS if key not in data]
        if missing:
            raise DataSpecError("场景缺必填键: %r" % missing)
        allowed = set(SCENE_REQUIRED_KEYS) | set(SCENE_OPTIONAL_KEYS)
        unknown = sorted(set(data) - allowed)
        if unknown:
            raise DataSpecError("场景含未知键: %r" % unknown)
        for key in ("scene_id", "asset_id", "trajectory", "task_class",
                    "layout", "binding_status", "calibration_status", "notes"):
            if key in data and not isinstance(data[key], str):
                raise DataSpecError("场景键 %s 必须为字符串" % key)
        if not data["scene_id"].strip():
            raise DataSpecError("scene_id 必须为非空字符串")
        for key in ("fields", "quality_tiers"):
            value = data[key]
            if not isinstance(value, (list, tuple)) or \
                    any(not isinstance(item, str) for item in value):
                raise DataSpecError("场景键 %s 必须为字符串数组" % key)
        return cls(
            scene_id=data["scene_id"],
            asset_id=data["asset_id"],
            fields=tuple(data["fields"]),
            trajectory=data["trajectory"],
            task_class=data["task_class"],
            layout=data["layout"],
            quality_tiers=tuple(data["quality_tiers"]),
            binding_status=data["binding_status"],
            calibration_status=data["calibration_status"],
            notes=data.get("notes", ""),
        )


def load_scene_config(path: str) -> Tuple[Scene, ...]:
    """解析场景 JSON 配置并执行与 schema 对齐的 Python 校验。"""
    with open(path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict) or not isinstance(payload.get("scenes"), list):
        raise DataSpecError("场景配置顶层必须含 scenes 数组: %s" % path)
    scenes = tuple(Scene.from_dict(entry) for entry in payload["scenes"])
    validate_scenes(scenes)
    return scenes


def _identifier_sets() -> Dict[str, Dict[str, Identifier]]:
    return {"A": TRAJECTORIES, "T": TASK_CLASSES, "L": LAYOUTS}


def validate_identifiers() -> None:
    expected = {"A": {"A1", "A2", "A3"},
                "T": {"T1", "T2", "T3", "T4", "T5"},
                "L": {"L0", "L1", "L2"}}
    for prefix, sets in _identifier_sets().items():
        if set(sets.keys()) != expected[prefix]:
            raise DataSpecError("%s 编号集合不符: %r" % (prefix, sorted(sets.keys())))
        for code, ident in sets.items():
            if not code.startswith(prefix):
                raise DataSpecError("编号前缀错误: %s" % code)
            if ident.code != code:
                raise DataSpecError("Identifier.code 与键不一致: %s" % code)
    # 任务类绑定固定：T1=D5、T2=D4、T3=D6 正式大块、T4=D7 原裁剪；
    # T5 为多对象/多视图，不绑定单一资产，但允许集合必须是已准入正式测区。
    fixed = {"T1": "D5", "T2": "D4", "T3": "D6", "T4": "D7-original"}
    for code, asset in fixed.items():
        if TASK_ASSET_BINDING.get(code) != asset:
            raise DataSpecError("任务类 %s 绑定应为 %s，实际 %s" %
                                (code, asset, TASK_ASSET_BINDING.get(code)))
        if TASK_ALLOWED_ASSETS.get(code) != (asset,):
            raise DataSpecError("任务类 %s 允许资产集合不符" % code)
    if TASK_ASSET_BINDING.get("T5") is not None:
        raise DataSpecError("T5 为多对象/多视图，不应绑定单一资产")
    if "D4" not in TASK_ALLOWED_ASSETS.get("T5", ()):
        raise DataSpecError("T5 允许集合必须包含 D4")
    for code, ident in TASK_CLASSES.items():
        allowed = TASK_ALLOWED_ASSETS.get(code)
        if not allowed:
            raise DataSpecError("任务类缺允许资产集合: %s" % code)
        if not ident.frozen:
            raise DataSpecError("任务类绑定编号未冻结: %s" % code)
        for asset in allowed:
            if asset not in DATASET_CATALOG:
                raise DataSpecError("任务类 %s 引用未知资产: %s" % (code, asset))
            if not get_dataset(asset).admitted:
                raise DataSpecError("任务类 %s 引用未准入资产: %s" % (code, asset))


def validate_scenes(scenes: Iterable[Scene]) -> None:
    validate_identifiers()
    seen_ids = set()
    for scene in scenes:
        if not isinstance(scene.scene_id, str) or not scene.scene_id.strip():
            raise DataSpecError("scene_id 必须为非空字符串")
        if scene.scene_id in seen_ids:
            raise DataSpecError("scene_id 重复: %s" % scene.scene_id)
        seen_ids.add(scene.scene_id)
        if scene.trajectory not in TRAJECTORIES:
            raise DataSpecError("未登记轨迹: %s" % scene.trajectory)
        if scene.layout not in LAYOUTS:
            raise DataSpecError("未登记布局: %s" % scene.layout)
        if scene.task_class not in TASK_CLASSES:
            raise DataSpecError("未登记任务类: %s" % scene.task_class)
        if scene.binding_status not in SCENE_BINDING_STATUSES:
            raise DataSpecError("场景未处于可绑定状态: %s (%s)" %
                                (scene.scene_id, scene.binding_status))
        if scene.calibration_status not in SCENE_CALIBRATION_STATUSES:
            raise DataSpecError("场景标定状态非法: %s (%s)" %
                                (scene.scene_id, scene.calibration_status))
        allowed = TASK_ALLOWED_ASSETS.get(scene.task_class, ())
        if scene.asset_id not in allowed:
            raise DataSpecError("任务类 %s 不允许资产 %s（允许 %r）" %
                                (scene.task_class, scene.asset_id, list(allowed)))
        bound = TASK_ASSET_BINDING.get(scene.task_class)
        if bound is not None and scene.asset_id != bound:
            raise DataSpecError("任务类 %s 绑定应为 %s，实际 %s" %
                                (scene.task_class, bound, scene.asset_id))
        if scene.task_class == "T5" and scene.layout not in MULTI_VIEW_LAYOUTS:
            raise DataSpecError("T5 必须为多对象或多视图组合，布局需为 %r，实际 %s" %
                                (list(MULTI_VIEW_LAYOUTS), scene.layout))
        if scene.asset_id == "D7-extended":
            raise DataSpecError("D7 扩展裁剪缺块/缺成品，禁止进入正式场景")
        spec = get_dataset(scene.asset_id)
        if not spec.admitted:
            raise DataSpecError("场景引用了未准入资产: %s" % scene.asset_id)
        if spec.storage == "symlink_dir":
            raise DataSpecError("场景引用了非成品目录资产: %s" % scene.asset_id)
        if not scene.fields:
            raise DataSpecError("场景缺体字段: %s" % scene.scene_id)
        for name in scene.fields:
            if name not in spec.fields:
                raise DataSpecError("场景 %s 引用资产未登记字段 %s" %
                                    (scene.scene_id, name))
            fs = field_spec(scene.asset_id, name)
            if not is_volume_field(fs):
                raise DataSpecError(
                    "场景 %s 的字段 %s 为 %s，坐标/元数据/掩码不得作为正式体字段" %
                    (scene.scene_id, name, fs.kind.value))
        if not scene.quality_tiers:
            raise DataSpecError("场景缺质量档: %s" % scene.scene_id)


# 最小无冲突场景集（仅冻结可验证的绑定；不产生实验数值）。
# binding_status=bound 与 calibration_status=uncalibrated 独立记录：
# 绑定已确定不等于性能已标定，后者须由 E4-1 实测。
DEFAULT_SCENES: Tuple[Scene, ...] = (
    Scene("S-D5-A1-T1-L0", "D5", ("vp", "zone_id"), "A1", "T1", "L0", ("P0", "P1", "P2"),
          notes="T1=D5；vp 连续、zone_id 类别，禁止按连续量插值"),
    Scene("S-D4-A1-T2-L0", "D4", ("labels", "attribute__seismic_amplitude"),
          "A1", "T2", "L0", ("P0", "P1", "P2"),
          notes="T2=D4 正式体，有标签；性能待 E4-1 标定"),
    Scene("S-D6-A2-T3-L1", "D6", ("strat", "lithok", "onz_lk"),
          "A2", "T3", "L1", ("P0", "P1"),
          notes="T3=D6 正式 NetCDF 大块；x/y/z 坐标不得作为体字段"),
    Scene("S-D7-A1-T4-L0", "D7-original", ("near_angle_stack_amplitude",),
          "A1", "T4", "L0", ("P0", "P1", "P2"),
          notes="T4=D7 原裁剪；仅振幅，无解释标签"),
    Scene("S-D7-A3-T4-L2", "D7-original", ("near_angle_stack_amplitude",),
          "A3", "T4", "L2", ("P0", "P1"),
          notes="T4=D7 原裁剪；多视图"),
    Scene("S-D4-A1-T5-L2", "D4", ("labels", "attribute__seismic_amplitude"),
          "A1", "T5", "L2", ("P0", "P1", "P2"),
          notes="T5 多视图合法实例：D4 + L2（同一体三方位）；性能待标定"),
)
