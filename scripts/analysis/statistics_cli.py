"""DELEGATE-ENG-008 可运行的离线统计 CLI。

运行（仓库根）：
  python3 -B -m scripts.analysis.statistics_cli \
      --input runs.jsonl \
      --config configs/statistics/preregistration.json \
      --fields configs/statistics/fields.json

输入 JSONL 记录类型：run / event / terminal / request / feedback / metric。
event 与 terminal 直接取自 src.protocol.Event / TerminalRecord 的 to_dict()。
CLI 只计算统计量，不采集、不生成、不填补性能数值。
"""
import argparse
import json
import sys

from src.analysis import analyze, load_bundle, load_json


def build_parser():
    parser = argparse.ArgumentParser(
        description="DELEGATE-ENG-008 离线统计与实验有效性检查")
    parser.add_argument("--input", required=True, help="JSONL 运行包路径")
    parser.add_argument("--config", default="configs/statistics/preregistration.json",
                        help="预注册配置")
    parser.add_argument("--fields", default="configs/statistics/fields.json",
                        help="字段依赖清单")
    parser.add_argument("--output", default=None, help="报告输出路径；缺省写 stdout")
    parser.add_argument("--strict-fields", action="store_true",
                        help="字段依赖不满足时以退出码 2 结束")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    records = load_bundle(args.input)
    config = load_json(args.config)
    fields_cfg = load_json(args.fields)
    report = analyze(records, config, fields_cfg)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    else:
        sys.stdout.write(text + "\n")
    if args.strict_fields and not report["field_validation"]["ok"]:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
