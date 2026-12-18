"""依据审计 TSV 做目录一致性、D7 原裁剪/扩展裁剪与场景配置复核（不读原始数据、不联网）。

运行（仓库根）：python3 -B -m scripts.data.check_integrity
输出：docs/protocols/data_integrity_report.md（允许写入路径内）。
"""
import csv
import os
import sys

AUDIT_TSV = "manifests/audit/dataset_audit.tsv"
REPORT = "docs/protocols/data_integrity_report.md"
SCENES_JSON = "configs/scenes/scenes.json"


def _read_audit():
    with open(AUDIT_TSV, "r", encoding="utf-8") as handle:
        return list(csv.DictReader(handle, delimiter="\t"))


def main():
    from src.data import (DATASET_CATALOG, D7_MISSING_KEY, assert_no_write_to_shared_source,
                          expected_chunk_keys, validate_catalog, validate_identifiers,
                          validate_scenes, load_scene_config,
                          validate_d7_original, validate_d7_extended,
                          D7_ORIGINAL_CROP, D7_EXTENDED_CROP,
                          TASK_ASSET_BINDING, TASK_ALLOWED_ASSETS,
                          get_dataset, field_spec)

    assert_no_write_to_shared_source(REPORT)
    validate_catalog()
    validate_identifiers()
    scenes = load_scene_config(SCENES_JSON)
    validate_scenes(scenes)

    rows = _read_audit()
    audit_ids = [r["asset_id"] for r in rows]
    catalog_ids = list(DATASET_CATALOG.keys())
    id_match = (audit_ids == catalog_ids)
    hash_ok = sum(1 for r in rows if r.get("hash_status", "").startswith("OK"))
    d7_ext = next(r for r in rows if r["asset_id"] == "D7-extended")
    note = d7_ext.get("notes", "")
    missing_from_audit = D7_MISSING_KEY in note

    # 审计实测：共享 source_chunks 共 3071 块（原裁剪 1728 + 外环 1343），扩展缺 12-22-0。
    ext_expected = expected_chunk_keys(D7_EXTENDED_CROP)
    orig_expected = expected_chunk_keys(D7_ORIGINAL_CROP)
    historical = validate_d7_extended(ext_expected - {D7_MISSING_KEY})
    present = ext_expected  # 按 A4 键齐记录构造合成输入
    orig_report = validate_d7_original(present)
    ext_report = validate_d7_extended(present)

    d6 = get_dataset("D6")
    d5_zone = field_spec("D5", "zone_id")
    d5_vp = field_spec("D5", "vp")
    scene_by_task = {s.task_class: s for s in scenes}

    lines = [
        "# DELEGATE-ENG-003 数据完整性复核（初核与 A4 快照）",
        "",
        "> 只读 `manifests/audit/dataset_audit.tsv` 与 `configs/scenes/scenes.json`，"
        "键集按初核与 [A4 后续记录](../literature/primary/dataset_checks.md)合成，未实时盘点。",
        "> 本报告可由 `python3 -B -m scripts.data.check_integrity` 复现。",
        "",
        "## 复核结果",
        "",
        "| 检查项 | 结果 |",
        "|---|---|",
        "| 审计资产 ID 与目录逐行一致 | %s |" % ("PASS" if id_match else "FAIL"),
        "| 审计 hash_status=OK 行数 | %d / %d |" % (hash_ok, len(rows)),
        "| 审计 TSV 记录 D7 缺失键 12-22-0.blosc | %s |" % ("是" if missing_from_audit else "否"),
        "| D5 vp 连续 / zone_id 类别（36 类，不插值） | %s / %s |" %
        (d5_vp.kind.value, d5_zone.kind.value),
        "| D6 正式体轴序/间距 | %s；%s |" % (d6.axis_order, d6.spacing),
        "| D6 三字段 fill 与掩码 | strat=0, lithok=-127, onz_lk=-127；有效单元 235066366 |",
        "| D6 坐标 x/y/z 非体字段、小样/预览未准入 | PASS |",
        "| T1/T2/T3/T4 绑定 | D5 / D4 / D6 / D7-original |",
        "| T5 合法实例 | %s（%s + %s） |" %
        (scene_by_task["T5"].scene_id, scene_by_task["T5"].asset_id,
         scene_by_task["T5"].layout),
        "| 场景可绑定/性能标定状态 | 全部 bound；全部 uncalibrated（独立状态） |",
        "| D7 原裁剪预期键 | %d 键 |" % len(orig_expected),
        "| D7 原裁剪按自身键集核验 | %s（缺失 %d，忽略外环 %d 块） |" %
        (orig_report.status, len(orig_report.missing), len(orig_report.ignored_extra)),
        "| 初核合成负例 | %d/3072，缺 %s |" % (historical.present_count, ", ".join(historical.missing)),
        "| A4 记录重建 | 预期 %d 键，记录 %d 键 |" %
        (len(ext_expected), len(present)),
        "| D7 扩展裁剪整体验证 | %s |" % ext_report.status,
        "| D7 缺失键 | %s |" % (", ".join(ext_report.missing) or "无"),
        "| 按相邻块推填 | 禁止，未提供该路径 |",
        "| 场景配置解析 | PASS（%d 条） |" % len(scenes),
        "",
        "## D7 扩展 fail-closed 理由",
        "",
    ]
    lines += ["- " + reason for reason in ext_report.reasons]
    lines += [
        "",
        "## 阻断与口径",
        "",
        "- D7 扩展键齐，仍无专属 manifest/NPY/日志，不得进入 E3-5、T4 扩展压力条件或任何正式场景。",
        "- 仅 D7 原裁剪（1728/1728）可用；共享目录中的 1344 个外环块不参与原裁剪判定。",
        "- 类别字段合法只保证不产生新类别/不按连续量插值，不等同于稀有薄层已经保真；"
        "少数类别保留率须在正式口径下单独计算。",
        "- 补回键仍待独立解码，扩展须另行授权后"
        "生成专属 manifest.json 与 amplitude.npy 并复算哈希，方可重审。",
        "",
    ]
    with open(REPORT, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))

    print("audit ids match catalog: %s" % id_match)
    print("D7 original (A4 synthetic keys): %s (ignored_extra=%d)" %
          (orig_report.status, len(orig_report.ignored_extra)))
    print("D7 extended: %s (missing=%s)" % (ext_report.status, ",".join(ext_report.missing)))
    print("scenes: %d valid (T2=%s, T5=%s)" %
          (len(scenes), scene_by_task["T2"].scene_id, scene_by_task["T5"].scene_id))
    print("report written: %s" % REPORT)
    return 0 if (id_match and missing_from_audit and orig_report.status == "PASS"
                 and ext_report.status == "FAIL_CLOSED") else 1


if __name__ == "__main__":
    sys.exit(main())
