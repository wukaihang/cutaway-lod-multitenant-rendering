"""代理生成 CLI 演示：默认用合成数组，不读原始数据。

运行（仓库根）：
  python -m scripts.data.make_proxy --demo
  python -m scripts.data.make_proxy --source-file <NPZ路径> --asset D4 --field labels --axis-factors 4,4,4 --out <允许路径内.json>
显式 --source-file 才会读取真实文件；本任务不执行该分支。
"""
import argparse
import json
import sys


def _demo():
    from src.data import field_spec, plan_proxy, build_proxy, verify_proxy
    arr = [[[float(z * 16 + y * 4 + x) for x in range(4)] for y in range(4)]
           for z in range(2)]
    spec = plan_proxy((2, 4, 4), (2, 2, 2),
                      field_spec("D7-original", "near_angle_stack_amplitude"),
                      "DEMO-P1", "D7-original")
    proxy = build_proxy(arr, spec)
    result = {
        "proxy_spec": spec.to_dict(),
        "source_shape": [2, 4, 4],
        "proxy_shape": [len(proxy), len(proxy[0]), len(proxy[0][0])]
        if not hasattr(proxy, "shape") else list(proxy.shape),
        "verification": verify_proxy(arr, proxy, spec),
        "note": "合成样本功能演示，不产生实验数值",
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--source-file")
    parser.add_argument("--asset")
    parser.add_argument("--field")
    parser.add_argument("--axis-factors", default="4,4,4")
    parser.add_argument("--out")
    args = parser.parse_args()
    if args.demo or not args.source_file:
        _demo()
        return 0
    # 真实文件分支仅按调用方显式路径执行；本任务不触发，且禁止写共享源目录。
    from src.data import (assert_no_write_to_shared_source, build_proxy,
                          field_spec, plan_proxy, verify_proxy, open_volume)
    assert_no_write_to_shared_source(args.source_file)
    if args.out:
        assert_no_write_to_shared_source(args.out)
    factors = tuple(int(v) for v in args.axis_factors.split(","))
    fs = field_spec(args.asset, args.field)
    view = open_volume(args.asset, field_names=[args.field]).load()
    arr = view.arrays[args.field]
    spec = plan_proxy(tuple(arr.shape), factors, fs,
                      "P-%s-%s" % (args.asset, args.field), args.asset)
    proxy = build_proxy(arr, spec)
    payload = {"proxy_spec": spec.to_dict(), "verification": verify_proxy(arr, proxy, spec)}
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        print("written " + args.out)
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
