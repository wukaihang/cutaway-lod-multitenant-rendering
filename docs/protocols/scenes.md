# DELEGATE-ENG-003 场景表与编号映射（docs/protocols/scenes.md）

> 配置：`configs/scenes/{fields,datasets,identifiers,scenes}.json` · 校验：`src/data/scenes.py` · Schema：`manifests/schemas/scene.schema.json`。
> 实际可解析配置路径：`configs/scenes/scenes.json`（`load_scene_config()` 与 JSON Schema 双重校验）。

## 1 编号定义（唯一无冲突）

| 类别 | 编号 | 含义 | 绑定/冻结状态 | 性能标定状态 |
|---|---|---|---|---|
| 交互轨迹 | A1 | 平滑环绕/平移，连续低角速度交互 | 参数待先导冻结 | — |
| | A2 | 缩放与剖切，状态变化与结构专项 | 参数待冻结 | — |
| | A3 | 快速旋转、视角跳变与传递函数切换 | 参数待冻结 | — |
| 任务类 | T1 | 小型双字段任务 → D5 | 已绑定 D5 | 未标定 |
| | T2 | 中型有标签任务 → D4 | 已绑定 D4 | 未标定 |
| | T3 | 大型多属性任务 → D6 正式 NetCDF 大块 | 已绑定 D6 | 未标定 |
| | T4 | 超大规模单振幅任务 → D7 原裁剪 | 已绑定 D7-original | 未标定 |
| | T5 | 多对象/多视图组合 → 正式测区组合，至少 D4+L2 合法实例 | 已绑定规则（非单一资产） | 未标定 |
| 视图布局 | L0 | 单视图（一面板） | 面板集合待冻结 | — |
| | L1 | 一主两副（三面板） | 待冻结 | — |
| | L2 | 同一体三方位（三面板） | 待冻结 | — |

**独立状态**：场景的 `binding_status=bound` 表示绑定关系已固定、可进入正式配置；`calibration_status=uncalibrated` 表示性能/容量尚未由 E4-1 实测。两者互不推导：不能因绑定冻结就声称性能已标定，也不能因未标定而回退到预留/臆造绑定。D7 扩展裁剪不得绑定 T4，也不得进入任何正式场景。

## 2 最小场景集

| scene_id | asset | fields | A | T | L | 质量档 | binding_status | calibration_status |
|---|---|---|---|---|---|---|---|---|
| S-D5-A1-T1-L0 | D5 | vp, zone_id | A1 | T1 | L0 | P0/P1/P2 | bound | uncalibrated |
| S-D4-A1-T2-L0 | D4 | labels, attribute__seismic_amplitude | A1 | T2 | L0 | P0/P1/P2 | bound | uncalibrated |
| S-D6-A2-T3-L1 | D6 | strat, lithok, onz_lk | A2 | T3 | L1 | P0/P1 | bound | uncalibrated |
| S-D7-A1-T4-L0 | D7-original | near_angle_stack_amplitude | A1 | T4 | L0 | P0/P1/P2 | bound | uncalibrated |
| S-D7-A3-T4-L2 | D7-original | near_angle_stack_amplitude | A3 | T4 | L2 | P0/P1 | bound | uncalibrated |
| S-D4-A1-T5-L2 | D4 | labels, attribute__seismic_amplitude | A1 | T5 | L2 | P0/P1/P2 | bound | uncalibrated |

`validate_scenes()` 与 `scene.schema.json` 一致校验：

- 编号合法、`scene_id` 不重复、质量档非空、字段非空；
- `T1=D5`、`T2=D4`、`T3=D6`、`T4=D7-original`；`T5` 只能使用正式测区 `D4/D5/D6/D7-original`，且布局须为多视图 `L1/L2`（`D4+L2` 为合法实例）；
- 资产必须 `admitted=True`，拒绝 `D1–D3`、`D6-preview`、`D6-pilot-npz`、`D7-shared-chunks`、`D7-extended`；
- 字段必须已登记且为体字段（continuous/categorical）；D6 的 `x/y/z` 坐标、D5 的 `metadata` 等不得作为正式体字段；
- `binding_status` 必须为 `bound`；`calibration_status` 允许 `uncalibrated/calibrated`，两者独立。

**正反例判定**（Python 与 JSON Schema 同判）：

- 正例：`T2 + D4 + L0`；`T5 + D4 + L2`（以及 `T5 + D4 + L1 + calibrated`）。
- 反例：`T2 + D5`、`T5 + D4 + L0`、`T5 + D7-extended + L2`、`T4 + D7-extended`、`T5 + D1 + L2`、`D6 + x/z` 坐标字段、`D5 + metadata`、`binding_status=unbound`、缺少 `calibration_status`。

## 3 字段与资产映射要点

- 连续量：`vp`、`attribute__seismic_amplitude`、`attribute__model_uncertainty`。
- 类别量：`labels`、`zone_id`、`strat`、`lithok`、`onz_lk`。
- D5：`vp` 连续（m/s）；`zone_id` uint8 类别（36 类，含空值/water），禁止按连续量插值；合法类别不代表稀有薄层已保真。
- D6 正式大块（压缩 NetCDF4，原生 `xyz` → 加载转 `zyx`，间距 100/100/0.5 m，fill=0/-127/-127）与 `D6-preview`、D6 小样 NPZ 分离，后者不得进入正式场景或用于规模/显存主张。
- 按 A4，扩展 3072/3072 键，原裁剪只核自身 1728 键，忽略外环 1344 键。扩展清单和成品未验收，维持 `FAIL_CLOSED`。
