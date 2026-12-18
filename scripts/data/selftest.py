"""DELEGATE-ENG-003 离线功能自检：仅 CPU 小型合成样本，不读原始数据、不产生实验数值。

运行（仓库根）：python3 -B -m scripts.data.selftest
无 numpy 时仍可用嵌套列表验证连续/类别代理的最小行为；有 numpy 时同时验证 ndarray 路径。
"""
import json
import sys


def _check(name, fn):
    try:
        fn()
        print("PASS  " + name)
        return True
    except Exception as exc:  # noqa: BLE001 - 自检需要报告任意失败
        print("FAIL  %s : %s: %s" % (name, type(exc).__name__, exc))
        return False


def _shape(obj):
    if hasattr(obj, "shape"):
        return tuple(int(v) for v in obj.shape)
    shape = []
    cur = obj
    while isinstance(cur, (list, tuple)):
        shape.append(len(cur))
        if len(cur) == 0:
            break
        cur = cur[0]
    return tuple(shape)


def _at(obj, idx):
    if hasattr(obj, "shape"):
        return obj[idx]
    cur = obj
    for i in idx:
        cur = cur[i]
    return cur


def test_chunks():
    from src.data import (D7_ORIGINAL_CROP, D7_EXTENDED_CROP, D7_MISSING_KEY,
                          chunk_key_range, expected_chunk_keys,
                          validate_chunk_inventory, validate_d7_original,
                          validate_d7_extended)
    orig = expected_chunk_keys(D7_ORIGINAL_CROP)
    ext = expected_chunk_keys(D7_EXTENDED_CROP)
    assert len(orig) == 1728, len(orig)
    assert len(ext) == 3072, len(ext)
    assert "12-22-0" in ext
    rng = chunk_key_range(D7_EXTENDED_CROP)
    assert rng["x"] == range(4, 20)
    assert rng["y"] == range(8, 24)
    assert rng["z"] == range(0, 12)
    # 缺 12-22-0：扩展裁剪必须 fail closed，且不得按相邻块推填补齐
    present = set(ext) - {D7_MISSING_KEY}
    rep = validate_d7_extended(present)
    assert rep.status == "FAIL_CLOSED" and rep.missing == ("12-22-0",), rep.to_dict()
    assert any("不得按相邻块推填" in r for r in rep.reasons)
    # 即使键集齐全，无专属 manifest/NPY 也维持 fail closed（缺成品）
    rep_ok = validate_d7_extended(ext)
    assert rep_ok.status == "FAIL_CLOSED" and rep_ok.missing == (), rep_ok.to_dict()
    assert any("无专属 manifest" in r for r in rep_ok.reasons)
    # D7 原裁剪按自身 1728 键集核验：共享目录 3071 块中的 1343 外环块不得污染判定
    rep_orig_all = validate_d7_original(present)
    assert rep_orig_all.status == "PASS" and rep_orig_all.complete, rep_orig_all.to_dict()
    assert rep_orig_all.coverage == 1.0 and rep_orig_all.missing == ()
    assert len(rep_orig_all.ignored_extra) == 1343, len(rep_orig_all.ignored_extra)
    assert rep_orig_all.reasons == ()
    a4 = validate_d7_original(ext)
    assert a4.status == "PASS" and a4.present_count == 1728 and len(a4.ignored_extra) == 1344
    # 原裁剪自身缺键仍必须失败
    missing_orig = sorted(orig)[0]
    rep_orig_miss = validate_d7_original(present - {missing_orig})
    assert rep_orig_miss.status == "FAIL_CLOSED" and missing_orig in rep_orig_miss.missing
    # 通用库存校验保留预期外键登记，不静默吞掉
    rep_extra = validate_chunk_inventory(orig, set(orig) | {"99-99-99"})
    assert rep_extra.extra == ("99-99-99",)


def test_hash():
    from src.data import sha256_bytes, hash_matches
    h = sha256_bytes(b"abc")
    assert h == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", h
    assert hash_matches(h, h)
    assert hash_matches(h[:8] + "…" + h[-8:], h)
    assert not hash_matches(h[:8] + "…00000000", h)


def test_fields():
    from src.data import (FieldKind, FieldSpec, DataSpecError, field_spec,
                          is_volume_field, validate_field_spec,
                          validate_all_field_specs)
    zone = field_spec("D5", "zone_id")
    assert zone.kind == FieldKind.CATEGORICAL and zone.dtype == "uint8"
    assert zone.category_count == 36 and not zone.interpolation_allowed
    vp = field_spec("D5", "vp")
    assert vp.kind == FieldKind.CONTINUOUS and vp.interpolation_allowed
    assert is_volume_field(vp) and is_volume_field(zone)
    assert not is_volume_field(field_spec("D5", "metadata"))
    validate_all_field_specs()
    bad = FieldSpec("x", FieldKind.CATEGORICAL, "int32",
                    categories=(0, 1), interpolation_allowed=True)
    try:
        validate_field_spec(bad)
    except DataSpecError:
        return
    raise AssertionError("类别字段插值未被拒绝")


def test_d6_axis_spacing_fill_mask():
    from src.data import (FieldKind, DataSpecError, Scene, get_dataset,
                          field_spec, validate_scenes)
    d6 = get_dataset("D6")
    assert d6.admitted and d6.storage == "netcdf4"
    assert d6.axis_order == "xyz" and d6.shape_zyx == (256, 2048, 2048)
    assert "spacing_m_xyz=(100,100,0.5)" in d6.spacing
    assert "spacing_m_zyx=(0.5,100,100)" in d6.spacing
    for name, fill in (("strat", 0), ("lithok", -127), ("onz_lk", -127)):
        fs = field_spec("D6", name)
        assert fs.kind == FieldKind.CATEGORICAL and fs.fill_value == fill
        assert fs.interpolation_allowed is False
    for coord in ("x", "y", "z"):
        assert field_spec("D6", coord).kind == FieldKind.SPATIAL_COORD
    assert not get_dataset("D6-preview").admitted
    assert not get_dataset("D6-pilot-npz").admitted
    # 坐标不得作为 D6 正式体字段
    for bad_field in ("x", "z"):
        bad = Scene("S-BAD-D6-%s" % bad_field, "D6", (bad_field,),
                    "A2", "T3", "L1", ("P0",))
        try:
            validate_scenes((bad,))
        except DataSpecError:
            pass
        else:
            raise AssertionError("D6 坐标字段 %s 未被拒绝" % bad_field)
    # 先导小样/预览不得作为 T3 正式体
    for bad_asset in ("D6-pilot-npz", "D6-preview"):
        bad = Scene("S-BAD-T3-%s" % bad_asset, bad_asset, ("strat",),
                    "A2", "T3", "L1", ("P0",))
        try:
            validate_scenes((bad,))
        except DataSpecError:
            pass
        else:
            raise AssertionError("非正式 D6 资产 %s 未被拒绝" % bad_asset)


def test_proxy_continuous():
    from src.data import FieldSpec, FieldKind, field_spec, plan_proxy, build_proxy, verify_proxy
    arr = [[[0.0, 1.0, 2.0], [3.0, 4.0, 5.0]],
           [[6.0, 7.0, 8.0], [9.0, 10.0, 11.0]]]
    fs = field_spec("D7-original", "near_angle_stack_amplitude")
    spec = plan_proxy((2, 2, 3), (2, 2, 2), fs, "P-C", "D7-original")
    assert spec.proxy_shape_zyx == (1, 1, 2)
    px = build_proxy(arr, spec)
    assert _shape(px) == (1, 1, 2)
    # x[0:2] 块 8 个值 (0,1,3,4,6,7,9,10) 均值 5.0；x[2:3] 块 4 个值均值 6.5
    assert abs(float(_at(px, (0, 0, 0))) - 5.0) < 1e-6, px
    assert abs(float(_at(px, (0, 0, 1))) - 6.5) < 1e-6, px
    assert spec.source_slab((0, 0, 1)) == (slice(0, 2), slice(0, 2), slice(2, 3))
    rep = verify_proxy(arr, px, spec)
    assert rep["continuous_mean_only"] and rep["fill_excluded"]
    # 空值不参与连续量有效均值；全空块输出 fill
    fill_spec = FieldSpec("amp", FieldKind.CONTINUOUS, "float32", fill_value=-999.0,
                          interpolation_allowed=True)
    spec2 = plan_proxy((2, 2, 2), (2, 2, 2), fill_spec, "P-CF", "D7-original")
    arr2 = [[[1.0, -999.0], [2.0, 3.0]],
            [[-999.0, 4.0], [5.0, -999.0]]]
    px2 = build_proxy(arr2, spec2)
    assert abs(float(_at(px2, (0, 0, 0))) - 3.0) < 1e-6, px2  # (1+2+3+4+5)/5
    assert verify_proxy(arr2, px2, spec2)["fill_excluded"]
    all_fill = [[[-999.0, -999.0], [-999.0, -999.0]],
                [[-999.0, -999.0], [-999.0, -999.0]]]
    px3 = build_proxy(all_fill, spec2)
    assert float(_at(px3, (0, 0, 0))) == -999.0


def test_proxy_categorical():
    from src.data import (FieldKind, FieldSpec, DataSpecError,
                          plan_proxy, build_proxy, verify_proxy, category_report)
    fs = FieldSpec("lithok", FieldKind.CATEGORICAL, "int16",
                   fill_value=-127, categories=(0, 1, 2))
    spec = plan_proxy((2, 2, 2), (2, 2, 2), fs, "P-K", "D6")
    arr = [[[0, 1], [1, 2]], [[0, 0], [2, 2]]]
    px = build_proxy(arr, spec)
    assert _shape(px) == (1, 1, 1) and int(_at(px, (0, 0, 0))) == 0, px  # 0 与 2 并列，取小者
    assert verify_proxy(arr, px, spec)["no_new_category"]
    # fill 被忽略；类别量不插值，不产生新值
    arr2 = [[[-127, -127], [1, 1]], [[2, 2], [2, 1]]]
    px2 = build_proxy(arr2, spec)
    assert int(_at(px2, (0, 0, 0))) == 1, px2
    rep = verify_proxy(arr2, px2, spec)
    assert rep["no_new_category"] and rep["all_values_from_source_blocks"]
    assert set(category_report(arr2, px2, spec)["proxy_counts"].keys()) <= {0, 1, 2}
    # 全空块输出 fill，且不把 fill 当有效类别参与众数
    all_fill = [[[-127, -127], [-127, -127]], [[-127, -127], [-127, -127]]]
    px3 = build_proxy(all_fill, spec)
    assert int(_at(px3, (0, 0, 0))) == -127, px3
    assert verify_proxy(all_fill, px3, spec)["no_new_category"]
    # 少数类别可被众数聚合丢失：合法类别不等于稀有薄层已保真
    rare = [[[2, 0], [0, 0]], [[0, 0], [0, 0]]]
    px_rare = build_proxy(rare, spec)
    assert int(_at(px_rare, (0, 0, 0))) == 0
    counts = category_report(rare, px_rare, spec)
    assert counts["source_counts"][2] == 1 and 2 not in counts["proxy_counts"]
    # 跨类别插值被禁止：代理值必须来自源块
    forged = [[[9]]]
    try:
        verify_proxy(arr2, forged, spec)
    except DataSpecError:
        pass
    else:
        raise AssertionError("类别代理新值未被拒绝")
    # 非全空块伪造 fill 也不允许
    forged_fill = [[[-127]]]
    try:
        verify_proxy(arr2, forged_fill, spec)
    except DataSpecError:
        return
    raise AssertionError("非全空块伪造 fill 未被拒绝")


def test_scenes():
    from src.data import (DEFAULT_SCENES, DataSpecError, validate_identifiers,
                          validate_scenes, Scene, TASK_ASSET_BINDING,
                          TASK_ALLOWED_ASSETS)
    validate_identifiers()
    validate_scenes(DEFAULT_SCENES)
    assert TASK_ASSET_BINDING["T1"] == "D5"
    assert TASK_ASSET_BINDING["T2"] == "D4"
    assert TASK_ASSET_BINDING["T3"] == "D6"
    assert TASK_ASSET_BINDING["T4"] == "D7-original"
    assert TASK_ASSET_BINDING["T5"] is None
    assert TASK_ALLOWED_ASSETS["T5"] == ("D4", "D5", "D6", "D7-original")
    by_id = {s.scene_id: s for s in DEFAULT_SCENES}
    assert "S-D4-A1-T2-L0" in by_id and by_id["S-D4-A1-T2-L0"].asset_id == "D4"
    assert "S-D4-A1-T5-L2" in by_id and by_id["S-D4-A1-T5-L2"].layout == "L2"
    # 可绑定与性能已标定是两个独立状态
    assert all(s.binding_status == "bound" for s in DEFAULT_SCENES)
    assert all(s.calibration_status == "uncalibrated" for s in DEFAULT_SCENES)
    calibrated = Scene("S-D4-A1-T2-L0-CAL", "D4", ("labels",), "A1", "T2", "L0",
                       ("P0",), binding_status="bound", calibration_status="calibrated")
    validate_scenes((calibrated,))
    bad_cases = [
        Scene("S-BAD-T2-D5", "D5", ("vp",), "A1", "T2", "L0", ("P0",)),
        Scene("S-BAD-T5-L0", "D4", ("labels",), "A1", "T5", "L0", ("P0",)),
        Scene("S-BAD-T5-D7E", "D7-extended", ("near_angle_stack_amplitude",),
              "A1", "T5", "L2", ("P0",)),
        Scene("S-BAD-T4-D7E", "D7-extended", ("near_angle_stack_amplitude",),
              "A1", "T4", "L0", ("P0",)),
        Scene("S-BAD-T5-D1", "D1", ("labels",), "A1", "T5", "L2", ("P0",)),
        Scene("S-BAD-T1-D4", "D4", ("labels",), "A1", "T1", "L0", ("P0",)),
        Scene("S-BAD-D5-META", "D5", ("metadata",), "A1", "T1", "L0", ("P0",)),
    ]
    for bad in bad_cases:
        try:
            validate_scenes((bad,))
        except DataSpecError:
            continue
        raise AssertionError("非法场景未被拒绝: %s" % bad.scene_id)
    dup = Scene("S-D5-A1-T1-L0", "D5", ("vp",), "A1", "T1", "L0", ("P0",))
    try:
        validate_scenes((DEFAULT_SCENES[0], dup))
    except DataSpecError:
        pass
    else:
        raise AssertionError("重复 scene_id 未被拒绝")
    # D7 扩展裁剪缺成品，不能进入任何正式场景
    for task in ("T4", "T5"):
        blocked = Scene("S-BAD-D7E-%s" % task, "D7-extended",
                        ("near_angle_stack_amplitude",), "A1", task,
                        "L2" if task == "T5" else "L0", ("P0",))
        try:
            validate_scenes((blocked,))
        except DataSpecError:
            pass
        else:
            raise AssertionError("D7 扩展裁剪场景未被拒绝: %s" % task)


def test_proxy_invalid_samples():
    from src.data import FieldSpec, FieldKind, DataSpecError, plan_proxy, build_proxy, verify_proxy
    from dataclasses import replace
    import math
    import src.data.proxy as module
    from unittest.mock import patch
    numpy = module.np
    for backend in ([None, numpy] if numpy is not None else [None]):
        with patch.object(module, "np", backend):
            for kind in (FieldKind.CATEGORICAL, FieldKind.CONTINUOUS):
                fs = FieldSpec("test", kind, "float32", fill_value=0,
                               categories=(1, 2) if kind == FieldKind.CATEGORICAL else ())
                spec = plan_proxy((1, 1, 6), (1, 1, 6), fs, "test", "synthetic")
                values = [[[0, 2, float("nan"), float("inf"), -float("inf"), 0]]]
                if backend is not None:
                    values = backend.ma.array(values, mask=[[[True, False, False, False, False, False]]])
                    values.data[0, 0, 0] = 1
                px = build_proxy(values, spec)
                assert _at(px, (0, 0, 0)) == 2
                verify_proxy(values, px, spec)
                try:
                    verify_proxy(values, [[[1]]], spec)
                except DataSpecError:
                    pass
                else:
                    raise AssertionError("伪造代理值 1 通过")
                empty = [[[float("nan")] * 6]]
                px = build_proxy(empty, spec)
                assert _at(px, (0, 0, 0)) == 0
                verify_proxy(empty, px, spec)

                no_fill = replace(spec, fill_value=None)
                if kind == FieldKind.CONTINUOUS:
                    empty_px = build_proxy(empty, no_fill)
                    assert math.isnan(_at(empty_px, (0, 0, 0)))
                    verify_proxy(empty, empty_px, no_fill)
                else:
                    try:
                        build_proxy(empty, no_fill)
                    except DataSpecError:
                        pass
                    else:
                        raise AssertionError("全空类别块缺 fill 时生成了类别")


def test_scene_config_and_schema():
    import jsonschema
    from src.data import (Scene, DataSpecError, load_scene_config,
                          validate_scenes)
    config_path = "configs/scenes/scenes.json"
    with open(config_path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    with open("manifests/schemas/scene.schema.json", "r", encoding="utf-8") as handle:
        schema = json.load(handle)
    validator = jsonschema.Draft7Validator(schema)
    # 实际配置必须同时通过 Python 与 JSON schema
    scenes = load_scene_config(config_path)
    assert len(scenes) == len(payload["scenes"])
    for entry in payload["scenes"]:
        errors = list(validator.iter_errors(entry))
        assert not errors, (entry.get("scene_id"), [e.message for e in errors])
    by_task = {s.task_class: s for s in scenes}
    assert by_task["T2"].asset_id == "D4" and by_task["T2"].layout == "L0"
    assert by_task["T5"].asset_id == "D4" and by_task["T5"].layout == "L2"

    def _both_accept(entry):
        schema_ok = validator.is_valid(entry)
        try:
            validate_scenes((Scene.from_dict(entry),))
            py_ok = True
        except Exception:  # noqa: BLE001 - 需要与 schema 判定逐例比对
            py_ok = False
        return schema_ok, py_ok

    base = {
        "scene_id": "S-TEST", "asset_id": "D4",
        "fields": ["labels"], "trajectory": "A1", "task_class": "T2",
        "layout": "L0", "quality_tiers": ["P0"],
        "binding_status": "bound", "calibration_status": "uncalibrated",
    }
    positives = [
        dict(base, scene_id="S-T2-POS", task_class="T2", asset_id="D4"),
        dict(base, scene_id="S-T5-POS", task_class="T5", asset_id="D4", layout="L2"),
        dict(base, scene_id="S-T5-POS-CAL", task_class="T5", asset_id="D4",
             layout="L1", calibration_status="calibrated"),
    ]
    negatives = [
        dict(base, scene_id=""),
        dict(base, scene_id="   "),
        dict(base, scene_id="\t\n"),
        dict(base, scene_id="\u3000"),
        dict(base, scene_id="S-T2-NEG-D5", task_class="T2", asset_id="D5"),
        dict(base, scene_id="S-T2-NEG-D7E", task_class="T2", asset_id="D7-extended"),
        dict(base, scene_id="S-T5-NEG-L0", task_class="T5", asset_id="D4", layout="L0"),
        dict(base, scene_id="S-T5-NEG-D7E", task_class="T5", asset_id="D7-extended", layout="L2"),
        dict(base, scene_id="S-T5-NEG-D1", task_class="T5", asset_id="D1", layout="L2"),
        dict(base, scene_id="S-T2-NEG-META", task_class="T2", asset_id="D4",
             fields=["metadata"]),
        dict(base, scene_id="S-T2-NEG-UNBOUND", task_class="T2",
             binding_status="unbound"),
        dict(base, scene_id="S-T2-NEG-MISSING", task_class="T2"),
    ]
    negatives[-1].pop("calibration_status")
    for entry in positives:
        schema_ok, py_ok = _both_accept(entry)
        assert schema_ok and py_ok, ("正例判定不一致", entry, schema_ok, py_ok)
    for entry in negatives:
        schema_ok, py_ok = _both_accept(entry)
        assert not schema_ok and not py_ok, ("反例判定不一致", entry, schema_ok, py_ok)


def test_model_schemas():
    import jsonschema
    from src.data import (DATASET_CATALOG, FIELD_SPECS, FieldKind,
                          plan_proxy, field_spec)
    def _load(name):
        with open("manifests/schemas/%s.schema.json" % name, "r", encoding="utf-8") as handle:
            return json.load(handle)
    ds_validator = jsonschema.Draft7Validator(_load("dataset"))
    f_validator = jsonschema.Draft7Validator(_load("field"))
    p_validator = jsonschema.Draft7Validator(_load("proxy"))
    for spec in DATASET_CATALOG.values():
        ds_validator.validate(spec.to_dict())
    for specs in FIELD_SPECS.values():
        for spec in specs:
            f_validator.validate(spec.to_dict())
    spec = plan_proxy((2, 2, 2), (2, 2, 2),
                      field_spec("D7-original", "near_angle_stack_amplitude"),
                      "P-SCHEMA", "D7-original")
    p_validator.validate(spec.to_dict())
    spec_cat = plan_proxy((2, 2, 2), (2, 2, 2),
                          field_spec("D6", "strat"), "P-SCHEMA-K", "D6")
    p_validator.validate(spec_cat.to_dict())


def test_catalog_and_paths():
    from src.data import (DATASET_CATALOG, SHARED_SOURCE_DIR, BlockedDatasetError,
                          DataSpecError, get_dataset, validate_catalog,
                          open_volume, field_spec,
                          assert_no_write_to_shared_source)
    validate_catalog()
    assert set(DATASET_CATALOG) == {
        "D1", "D2", "D3", "D4", "D5", "D6", "D6-preview", "D6-pilot-npz",
        "D7-original", "D7-shared-chunks", "D7-extended"}
    assert {k for k, v in DATASET_CATALOG.items() if v.admitted} == {
        "D4", "D5", "D6", "D7-original"}
    assert get_dataset("D7-original").axis_order == "zyx"
    try:
        open_volume("D7-extended")
    except BlockedDatasetError:
        pass
    else:
        raise AssertionError("D7 扩展裁剪未 fail closed")
    try:
        field_spec("D7-extended", "near_angle_stack_amplitude")
    except DataSpecError:
        pass
    else:
        raise AssertionError("D7 扩展裁剪不应登记可用字段")
    try:
        assert_no_write_to_shared_source(SHARED_SOURCE_DIR + "/12-22-0.blosc")
    except PermissionError:
        pass
    else:
        raise AssertionError("共享源目录写入未被拒绝")


def main():
    print("DELEGATE-ENG-003 offline selftest (synthetic CPU only)")
    tests = [
        ("chunk grid / D7 original own keys / extended fail-closed", test_chunks),
        ("sha256 + truncated audit hash", test_hash),
        ("continuous vs categorical fields (D5)", test_fields),
        ("proxy mask / fill / nonfinite", test_proxy_invalid_samples),
        ("D6 axis order / spacing / fill mask / no coords as volume", test_d6_axis_spacing_fill_mask),
        ("continuous proxy mean + fill exclusion + traceability", test_proxy_continuous),
        ("categorical proxy mode + fill ignored + no new category", test_proxy_categorical),
        ("scene identifiers / T1-T5 bindings / T5 D4+L2 / illegal combos", test_scenes),
        ("scene JSON config + schema + Python consistency", test_scene_config_and_schema),
        ("dataset/field/proxy schemas match Python models", test_model_schemas),
        ("catalog admission / shared-source write guard", test_catalog_and_paths),
    ]
    failed = [name for name, fn in tests if not _check(name, fn)]
    if failed:
        print("SELFTEST FAIL: %d item(s)" % len(failed))
        return 1
    print("SELFTEST PASS: %d/%d" % (len(tests), len(tests)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
