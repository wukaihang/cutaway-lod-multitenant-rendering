"""数据读入：惰性、默认不读原始数据；对 BLOCKED 数据集拒绝打开。

支持 npz / netcdf4 / npy_chunks(仅原裁剪) / symlink_dir(拒绝)。
只读绝对路径来自目录登记；本模块不写任何文件，不操作 GPU。
"""
import os
from dataclasses import dataclass, field
from typing import Dict, Iterable, Optional, Tuple

from .catalog import DatasetSpec, get_dataset
from .chunks import D7_ORIGINAL_CROP, expected_chunk_keys, validate_d7_original
from .errors import BlockedDatasetError, DataSpecError, MissingDependencyError
from .fields import field_spec


@dataclass
class VolumeView:
    """惰性体数据视图；调用 load() 才真正读取。"""
    spec: DatasetSpec
    field_names: Tuple[str, ...]
    arrays: Dict = field(default_factory=dict)
    meta: Dict = field(default_factory=dict)
    loaded: bool = False

    def load(self):
        storage = self.spec.storage
        if storage == "npz":
            self._load_npz()
        elif storage == "netcdf4":
            self._load_netcdf4()
        elif storage == "npy":
            self._load_npy()
        elif storage == "npy_chunks":
            self._load_npy_chunks()
        elif storage == "symlink_dir":
            raise BlockedDatasetError("symlink_dir 不是体数据成品，拒绝打开: %s" % self.spec.asset_id)
        else:
            raise DataSpecError("未知 storage: %s" % storage)
        self.loaded = True
        return self

    def _require_numpy(self):
        try:
            import numpy as np
        except ImportError:
            raise MissingDependencyError("读入需要本机 numpy；禁止联网安装")
        return np

    def _load_npz(self):
        np = self._require_numpy()
        with np.load(self.spec.source_path, allow_pickle=False) as data:
            names = self.field_names or tuple(k for k in data.files if k in self.spec.fields)
            for name in names:
                if name not in self.spec.fields:
                    raise DataSpecError("未登记字段: %s/%s" % (self.spec.asset_id, name))
                self.arrays[name] = data[name]
                fs = field_spec(self.spec.asset_id, name)
                self.meta[name] = {"kind": fs.kind.value, "dtype": fs.dtype,
                                   "fill_value": fs.fill_value}
            for key in ("metadata_utf8", "metadata"):
                if key in data.files:
                    self.meta[key] = str(data[key])

    def _load_netcdf4(self):
        try:
            import netCDF4
        except ImportError:
            raise MissingDependencyError("读入 NetCDF4 需要本机 netCDF4；禁止联网安装")
        np = self._require_numpy()
        dataset = netCDF4.Dataset(self.spec.source_path, "r")
        try:
            if self.spec.axis_order != "xyz":
                raise DataSpecError("D6 NetCDF 登记原生轴序须为 xyz")
            coordinates = {}
            axis_steps = {}
            for axis, length, spacing in zip("xyz", reversed(self.spec.shape_zyx), (100, 100, 0.5)):
                var = dataset.variables.get(axis)
                fs = field_spec(self.spec.asset_id, axis)
                if var is None or var.dimensions != (axis,) or var.shape != (length,) or var.dtype != fs.dtype:
                    raise DataSpecError("NetCDF 坐标 %s 的维名、长度或类型错误" % axis)
                if getattr(var, "axis", axis.upper()) != axis.upper():
                    raise DataSpecError("NetCDF 坐标 %s axis 标记错误" % axis)
                units = getattr(var, "units", "m").strip().lower()
                if units not in {"m", "meter", "meters", "metre", "metres"}:
                    raise DataSpecError("NetCDF 坐标 %s 的单位与登记米制不符" % axis)
                coords = var[:]
                if np.ma.is_masked(coords) or not np.isfinite(coords).all():
                    raise DataSpecError("NetCDF 坐标 %s 含无效值" % axis)
                steps = np.diff(np.asarray(coords, dtype=np.float64))
                if steps.size and not (np.all(steps == spacing) or np.all(steps == -spacing)):
                    raise DataSpecError("NetCDF 坐标 %s 的间距或单调方向错误" % axis)
                coordinates[axis] = coords
                axis_steps[axis] = float(steps[0]) if steps.size else None

            for name in self.field_names or self.spec.fields:
                if name not in self.spec.fields or name not in dataset.variables:
                    raise DataSpecError("NetCDF 缺少已登记的字段或字段未知: %s" % name)
                var = dataset.variables[name]
                fs = field_spec(self.spec.asset_id, name)
                if name in coordinates:
                    self.arrays[name] = coordinates[name]
                    self.meta[name] = {"kind": fs.kind.value, "dtype": fs.dtype,
                                       "axis": name, "step_m": axis_steps[name]}
                    continue
                if var.dimensions != tuple("xyz") or var.shape[::-1] != self.spec.shape_zyx:
                    raise DataSpecError("NetCDF 体字段 %s 须为登记形状的 (x,y,z) 三维变量" % name)
                if var.dtype != fs.dtype or getattr(var, "_FillValue", None) != fs.fill_value:
                    raise DataSpecError("NetCDF 体字段 %s 的类型或 _FillValue 与登记不符" % name)
                arr = var[:]
                if arr.dtype != fs.dtype:
                    raise DataSpecError("NetCDF 体字段 %s 解码类型与登记不符" % name)
                self.arrays[name] = arr.transpose(2, 1, 0)
                self.meta[name] = {"kind": fs.kind.value, "dtype": fs.dtype,
                                   "fill_value": fs.fill_value, "netcdf_fill": fs.fill_value,
                                   "axis_order_native": "xyz", "axis_order": "zyx",
                                   "step_m_zyx": tuple(axis_steps[a] for a in "zyx"),
                                   "mask_rule": "valid = (value != fill_value)",
                                   "mask_value": fs.fill_value}
        finally:
            dataset.close()

    def _load_npy(self):
        np = self._require_numpy()
        arr = np.load(self.spec.source_path, mmap_mode="r", allow_pickle=False)
        names = self.field_names or tuple(self.spec.fields)
        for name in names:
            if name not in self.spec.fields:
                raise DataSpecError("未登记字段: %s/%s" % (self.spec.asset_id, name))
            self.arrays[name] = arr
            fs = field_spec(self.spec.asset_id, name)
            self.meta[name] = {"kind": fs.kind.value, "dtype": fs.dtype,
                               "shape_zyx": list(arr.shape)}

    def _load_npy_chunks(self):
        """D7 原裁剪：按半开键集组装 zyx 振幅；缺块直接拒绝（fail closed）。"""
        np = self._require_numpy()
        try:
            import blosc
        except ImportError:
            raise MissingDependencyError("解码 Blosc 需要本机 blosc；禁止联网安装")
        # D7-extended 无论走哪条路径都拒绝。
        if self.spec.asset_id == "D7-extended" or self.spec.storage == "symlink_dir":
            raise BlockedDatasetError("D7 扩展裁剪 fail closed，拒绝读入")
        crop = D7_ORIGINAL_CROP
        keys = expected_chunk_keys(crop)
        base = os.path.dirname(self.spec.source_path)
        chunk_root = os.path.join(base, "source_chunks")
        present = set()
        for name in os.listdir(chunk_root):
            if name.endswith(".blosc"):
                present.add(name[:-6])
        report = validate_d7_original(present)
        if not report.complete:
            raise BlockedDatasetError("D7 原裁剪缺块，拒绝组装: %r" % list(report.missing[:10]))
        (x0, x1), (y0, y1), (z0, z1) = crop
        vol = np.empty((z1 - z0, y1 - y0, x1 - x0), dtype="<f4")
        c = 128
        for key in sorted(keys):
            xk, yk, zk = (int(v) for v in key.split("-"))
            raw = open(os.path.join(chunk_root, key + ".blosc"), "rb").read()
            block = np.frombuffer(blosc.decompress(raw), dtype="<f4").reshape(c, c, c)  # x,y,z
            xs = slice(max(xk * c, x0) - x0, min((xk + 1) * c, x1) - x0)
            ys = slice(max(yk * c, y0) - y0, min((yk + 1) * c, y1) - y0)
            zs = slice(max(zk * c, z0) - z0, min((zk + 1) * c, z1) - z0)
            sx = slice(xs.start + x0 - xk * c, xs.stop + x0 - xk * c)
            sy = slice(ys.start + y0 - yk * c, ys.stop + y0 - yk * c)
            sz = slice(zs.start + z0 - zk * c, zs.stop + z0 - zk * c)
            vol[zs, ys, xs] = block[sx, sy, sz].transpose(2, 1, 0)
        self.arrays["near_angle_stack_amplitude"] = vol
        self.meta["near_angle_stack_amplitude"] = {
            "kind": "continuous", "dtype": "<f4", "shape_zyx": list(vol.shape),
            "note": "无解释标签，仅振幅结构/梯度评价",
        }


def open_volume(asset_id_or_spec, field_names: Optional[Iterable[str]] = None) -> VolumeView:
    """返回惰性 VolumeView；只读，不写原始数据。"""
    if isinstance(asset_id_or_spec, DatasetSpec):
        spec = asset_id_or_spec
    else:
        spec = get_dataset(asset_id_or_spec)
    if not spec.admitted:
        raise BlockedDatasetError(
            "资产 %s 未准入，拒绝打开（forbidden_use=%r）" %
            (spec.asset_id, list(spec.forbidden_use)))
    return VolumeView(spec, tuple(field_names) if field_names else ())


def resolve_source_path(spec: DatasetSpec, root: Optional[str] = None) -> str:
    """只返回目录登记的记录路径，不解析、不创建、不写。"""
    return spec.source_path


__all__ = ["VolumeView", "open_volume", "resolve_source_path"]
