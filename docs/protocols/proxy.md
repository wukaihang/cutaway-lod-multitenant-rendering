# DELEGATE-ENG-003 代理规范（docs/protocols/proxy.md）

> 实现：`src/data/proxy.py` · 公开接口见 `docs/protocols/data.md` · 仅 CPU 合成样本自检，不含实验数值。

按 [A1 验收](../顶层设计待办.md) 执行。以下是目标规范，独立 mask、非有限值与全空块的实现一致性尚待 A1-R 回归。

## 1 基本原则

1. 代理按字段类型分流：**连续量用块均值**，**类别量用块内众数（忽略 fill）**。类别量禁止插值，禁止产生源数据中不存在的新类别值；空值（fill）不参与有效聚合，全空块输出 fill。
2. 每个代理体素可追溯：代理索引 `(i,j,k)` 对应源半开区间 `[i*fz:(i+1)*fz, j*fy:(j+1)*fy, k*fx:(k+1)*fx)`，由 `ProxySpec.source_slab()` 给出；`ProxySpec` 记录 `source_shape_zyx / proxy_shape_zyx / downsample_zyx / aggregation / fill_value`。
3. **类别合法 ≠ 稀有薄层保真**：众数聚合只保证不创造新类别、不按连续量插值；少数类别/稀有薄层仍可能在降采样中消失。少数类别与空值须单列误差：提供 `category_report()`（分类别源/代理计数）供后续计算类别一致率与少数类别保留率，本任务不产生实验数值，也不把类别合法当作结构保真结论。

## 2 规则表

| 字段类型 | 聚合 | fill 处理 | 并列决胜 | 合法性校验 |
|---|---|---|---|---|
| continuous | `block_mean`（float64 累加后转 float32） | 排除 fill；全空块取 fill | 不适用 | 形状、dtype、聚合方式；逐块核对 fill 未参与有效均值 |
| categorical | `mode_ignore_fill` | 排除 fill；全空块取 fill | 取最小的类别值，结果确定 | 代理类别 ⊆ 源类别 ∪ {fill}；非全空块的代理值必须出现在对应源块，且不得伪造 fill |

## 3 接口

```python
spec = plan_proxy(shape_zyx, factors_zyx, field_spec, proxy_id, source_asset_id,
                  origin_zyx=(0,0,0))       # 纯规划，不读数据
proxy = build_proxy(array, spec)             # 仅合成/显式指定数组
report = verify_proxy(array, proxy, spec)    # 类别/空值合法性硬校验，违规则抛 DataSpecError
counts = category_report(source, proxy, spec)
```

`build_proxy` / `verify_proxy` 有 numpy 时返回/接受 ndarray；本机无 numpy 时可用嵌套列表完成最小合成自检，不联网安装依赖。若缺少其他可选依赖，抛 `MissingDependencyError`。

## 4 冻结清单（后续由 ENG-005 在先导后填值）

P0 关闭端侧代理；P1–P3 为递增代理精度。每个档位须冻结：各轴代理尺寸、体素间距、降采样倍数、聚合与边界规则、生成时间、字节数、SHA-256、来源 asset_id 与字段。当前只有规则与接口，**无冻结数值**。

## 5 D5 / D6 / D7 特别约束

- D5 `zone_id`（uint8，36 类）按类别量处理；不得对分区编号做均值/线性插值。`vp` 为连续量。合法类别不等于稀有薄层已经保真，少数分区保留率须单独报告。
- D6 三字段 `strat/lithok/onz_lk` 为 int16 类别量，fill 分别为 0 / -127 / -127；正式数据为压缩 NetCDF4（原生轴序 xyz，加载转 zyx，间距 100/100/0.5 m），加载期解码 fill/mask。`x/y/z` 坐标不是体字段，不生成代理。
- D7 原裁剪仅振幅，无解释标签；代理只用于振幅结构与可见梯度，不得据此声称地层解释准确率。D7 扩展键集已补齐，成品和清单未验收，维持 `FAIL_CLOSED`，不生成代理。

生成与校验共同排除独立掩码、字段 fill 和非有限值。类别并列众数取最小值，计数只含有效类别。全空块写登记的 fill；缺少 fill 时，连续块写 NaN，类别块报错。纯 Python 嵌套列表支持 fill 和非有限值，独立掩码由 NumPy MaskedArray 表示。合成 NaN 仅用于验证。
