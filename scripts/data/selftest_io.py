"""ENG-003 真实文件加载路径验证：合成 NPZ / NetCDF4 / Blosc 样本，隔离于正式输入。

运行（仓库根，带 numpy/netCDF4/blosc/jsonschema 的解释器）：
  python3 -B -m scripts.data.selftest_io

夹具只在 tempfile 临时目录写入，读取路径经 dataclasses.replace 指向夹具；
不读原始测区、不写共享源目录、不操作 GPU、不产生实验数值。
"""

import os
import tempfile


def _check(name, fn):
    try:
        fn()
        print("PASS  " + name)
        return True
    except Exception as exc:  # noqa: BLE001 - 自检需要报告任意失败
        print("FAIL  %s : %s: %s" % (name, type(exc).__name__, exc))
        return False


def _npz_fixture(tmp):
    import numpy as np
    path = os.path.join(tmp, "synthetic.npz")
    np.savez(
        path,
        labels=np.array([[[0, 1, 2, 3], [1, 2, 3, 4], [2, 3, 4, 5]]], dtype=np.int32),
        attribute__seismic_amplitude=np.arange(12, dtype=np.float32).reshape(1, 3, 4),
        spacing=np.array([1.0, 1.0, 1.0], dtype=np.float64),
        metadata_utf8=np.array("synthetic", dtype="U64"),
    )
    return path


def test_npz_load(tmp):
    from dataclasses import replace
    from src.data import get_dataset, open_volume
    spec = replace(get_dataset("D4"), source_path=_npz_fixture(tmp))
    view = open_volume(spec).load()
    assert view.loaded
    assert view.arrays["labels"].shape == (1, 3, 4)
    assert int(view.arrays["labels"][0, 0, 2]) == 2
    assert float(view.arrays["attribute__seismic_amplitude"][0, 0, 3]) == 3.0
    assert view.meta["labels"]["kind"] == "categorical"
    assert view.meta["attribute__seismic_amplitude"]["kind"] == "continuous"
    assert "synthetic" in view.meta["metadata_utf8"]
    view2 = open_volume(spec, field_names=["labels"]).load()
    assert set(view2.arrays) == {"labels"}


def _netcdf_fixture(tmp, *, dimensions=("x", "y", "z"), dtype="i2", bad_fill=False,
                    x_step=100, axis_tag="X", units="m"):
    import netCDF4
    import numpy as np
    path = os.path.join(tmp, "synthetic.nc4")
    with netCDF4.Dataset(path, "w", format="NETCDF4") as ds:
        for axis, length, typ, step in (("x", 3, "i4", x_step), ("y", 3, "i4", 100),
                                       ("z", 2, "f4", -0.5)):
            ds.createDimension(axis, length)
            coord = ds.createVariable(axis, typ, (axis,))
            coord[:] = np.arange(length) * step
            coord.units = units
            coord.axis = axis_tag if axis == "x" else axis.upper()
        for name, fill in (("strat", 0), ("lithok", -127), ("onz_lk", -127)):
            var = ds.createVariable(name, dtype, dimensions, fill_value=1 if bad_fill == name else fill)
            values = np.arange(var.size).reshape(var.shape) + 1
            values.flat[0] = fill
            var[:] = values
    return path


def test_netcdf_load(tmp):
    import numpy as np
    from dataclasses import replace
    from src.data import DataSpecError, get_dataset, open_volume
    spec = replace(get_dataset("D6"), source_path=_netcdf_fixture(tmp), shape_zyx=(2, 3, 3))
    view = open_volume(spec).load()
    for name, fill in (("strat", 0), ("lithok", -127), ("onz_lk", -127)):
        arr = view.arrays[name]
        assert arr.shape == (2, 3, 3) and np.ma.getmaskarray(arr).sum() == 1
        assert np.ma.is_masked(arr[0, 0, 0])
        assert view.meta[name]["netcdf_fill"] == fill
        assert view.meta[name]["step_m_zyx"] == (-0.5, 100, 100)
        for z, y, x in np.ndindex(arr.shape):
            if (z, y, x) != (0, 0, 0):
                assert arr[z, y, x] == 6*x + 2*y + z + 1
    assert view.arrays["z"].tolist() == [0, -0.5]
    assert view.meta["z"]["axis"] == "z"

    for changes in ({"dimensions": ("y", "x", "z")}, {"dimensions": ("x", "y")},
                    {"dtype": "i4"}, {"bad_fill": "strat"}, {"bad_fill": "lithok"},
                    {"bad_fill": "onz_lk"}, {"x_step": 80}, {"axis_tag": "Y"},
                    {"units": "km"}):
        _netcdf_fixture(tmp, **changes)
        try:
            open_volume(spec, [changes.get("bad_fill", "strat")]).load()
        except DataSpecError:
            continue
        raise AssertionError("错误 NetCDF 元数据未被拒绝: %r" % changes)


def _blosc_fixture(tmp):
    import blosc
    import numpy as np
    base = os.path.join(tmp, "d7fake")
    chunk_root = os.path.join(base, "source_chunks")
    os.makedirs(chunk_root)
    c = 128
    block = np.arange(c * c * c, dtype="<f4").reshape(c, c, c)
    raw = blosc.compress(block.tobytes(), typesize=4)
    with open(os.path.join(chunk_root, "0-0-0.blosc"), "wb") as handle:
        handle.write(raw)
    return base, block


def test_blosc_chunks_load(tmp):
    """在 4x4x4 合成裁剪上走真实 Blosc 解码 -> xyz->zyx 转置 -> 缺块 fail closed。

    用 unittest.mock 同时替换 chunks 与 loading 模块的裁剪常量；
    解码与转置逻辑不变，仅把裁剪缩小以避开 14 GB 全量装配。
    """
    from dataclasses import replace
    from unittest.mock import patch
    import src.data.chunks as chunks
    import src.data.loading as loading
    from src.data import BlockedDatasetError, get_dataset, open_volume
    base, block = _blosc_fixture(tmp)
    dummy_npy = os.path.join(base, "amplitude.npy")  # 不创建：_load_npy_chunks 不打开它
    spec = replace(get_dataset("D7-original"), storage="npy_chunks", source_path=dummy_npy)
    small_crop = ((0, 4), (0, 4), (0, 4))
    with patch.object(chunks, "D7_ORIGINAL_CROP", small_crop), \
            patch.object(loading, "D7_ORIGINAL_CROP", small_crop):
        view = open_volume(spec).load()
        vol = view.arrays["near_angle_stack_amplitude"]
        assert vol.shape == (4, 4, 4)
        for z in range(4):
            for y in range(4):
                for x in range(4):
                    assert float(vol[z, y, x]) == float(block[x, y, z])
        assert view.meta["near_angle_stack_amplitude"]["kind"] == "continuous"
        os.remove(os.path.join(base, "source_chunks", "0-0-0.blosc"))
        try:
            open_volume(spec).load()
        except BlockedDatasetError:
            pass
        else:
            raise AssertionError("原裁剪缺块未 fail closed")


def main():
    with tempfile.TemporaryDirectory(prefix="eng003-io-") as tmp:
        tests = [
            ("real NPZ load (labels/amplitude/spacing/metadata)",
             lambda: test_npz_load(tmp)),
            ("real NetCDF4 load (xyz->zyx, fill mask metadata)",
             lambda: test_netcdf_load(tmp)),
            ("real Blosc chunk decode + transpose + fail-closed",
             lambda: test_blosc_chunks_load(tmp)),
        ]
        failed = [name for name, fn in tests if not _check(name, fn)]
    if failed:
        print("IO SELFTEST FAIL: %d item(s)" % len(failed))
        return 1
    print("IO SELFTEST PASS: %d/%d" % (len(tests), len(tests)))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
