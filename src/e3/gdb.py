"""Read the pinned USGS archives without loading any GPU libraries."""
import ctypes as ct
import hashlib
from pathlib import Path
import tempfile
import zipfile
from contextlib import contextmanager

import numpy as np
import pyogrio
from rasterio.crs import CRS

from .environment import BASE, WORK, ROOT

DATA = WORK / "inputs"
OUT = BASE / "e3-0"
MICHIGAN = DATA / "usgs-michigan-basin"
PRW = DATA / "usgs-prw-basin"


def check_files(folder):
    expected = (ROOT/"configs/e3/sources.md5").read_text().splitlines()
    result = {}
    for row in expected:
        checksum, name = row.split("  ", 1)
        if Path(name).parent.name != folder.name:
            continue
        with (DATA / name).open("rb") as f:
            if hashlib.file_digest(f, "md5").hexdigest() != checksum:
                raise ValueError(f"Hash mismatch: {name}")
        result[name] = checksum
    if len(result) != 5:
        raise ValueError("Incomplete source list")
    return result


@contextmanager
def layers(folder):
    archive, = folder.glob("*.gdb.zip")
    BASE.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BASE) as tmp:
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
        datasets, read = raster_reader()
        yield datasets(Path(tmp) / archive.stem), read


# The Pyogrio wheel includes GDAL with raster support for OpenFileGDB.
# Use its C API because Pyogrio's Python API only exposes vector data.
def raster_reader():
    libdir = Path(pyogrio.__file__).resolve().parents[1] / 'pyogrio.libs'
    gdal = ct.CDLL(str(next(libdir.glob('libgdal*.so*'))))
    ptr, char, integer = ct.c_void_p, ct.c_char_p, ct.c_int
    def function(name, result, *args):
        f = getattr(gdal, 'GDAL' + name)
        f.restype, f.argtypes = result, args
        return f

    op = function('Open', ptr, char, integer)
    close = function('Close', None, ptr)
    metadata = function('GetMetadata', ct.POINTER(char), ptr, char)
    geo = function('GetGeoTransform', integer, ptr, ptr)
    projection = function('GetProjectionRef', char, ptr)
    width = function('GetRasterXSize', integer, ptr)
    height = function('GetRasterYSize', integer, ptr)
    band = function('GetRasterBand', ptr, ptr, integer)
    mask_band = function('GetMaskBand', ptr, ptr)
    io = function('RasterIO', integer, ptr, *([integer] * 5), ptr, *([integer] * 5))

    def datasets(path):
        root = op(str(path).encode(), 0)
        if not root:
            raise OSError(path)
        try:
            a = metadata(root, b'SUBDATASETS')
            result = {}
            j = 0
            while a and a[j]:
                if b'_NAME=' in a[j]:
                    uri = a[j].split(b'=', 1)[1]
                    result[uri.rsplit(b':', 1)[1].decode()] = uri
                j += 1
            return result
        finally:
            close(root)

    def raster(uri):
        ds = op(uri, 0)
        if not ds:
            raise OSError(uri)
        try:
            wkt = projection(ds).decode()
            if wkt.startswith("COMPD_CS"):
                wkt = wkt[wkt.index("PROJCS"):wkt.index(",VERT_CS")]
            if CRS.from_wkt(wkt).to_epsg() != 5070:
                raise ValueError(f'Unexpected CRS for {uri}')
            w, h = width(ds), height(ds)
            transform = (ct.c_double * 6)()
            if geo(ds, transform) != 0:
                raise ValueError(uri)
            z = np.empty((h, w), np.float32)
            valid = np.empty((h, w), np.uint8)
            data_band = band(ds, 1)
            for src, dst, dtype in ((data_band, z, 6), (mask_band(data_band), valid, 1)):
                if io(src, 0, 0, 0, w, h, dst.ctypes.data, w, h, dtype, 0, 0) != 0:
                    raise OSError(uri)
            z[valid == 0] = np.nan
            return z, list(transform)
        finally:
            close(ds)
    return datasets, raster


def sample(z, transform, xy):
    x, dx, rx, y, ry, dy = transform
    if rx or ry:
        raise ValueError('Grid axes should be aligned with map axes')
    # GDAL origin is the corner of the first pixel. Vertices are pixel centers.
    col = (xy[:, 0] - x) / dx - 0.5
    row = (xy[:, 1] - y) / dy - 0.5
    ok = (col >= 0) & (col < z.shape[1] - 1) & (row >= 0) & (row < z.shape[0] - 1)
    i = np.where(ok, row, 0).astype(int)
    j = np.where(ok, col, 0).astype(int)
    u, v = col - j, row - i
    a, b, d, e = z[i, j], z[i, j+1], z[i+1, j+1], z[i+1, j]
    ok &= np.isfinite(a) & np.isfinite(b) & np.isfinite(d) & np.isfinite(e)
    # Piecewise linear interpolation along the NW-SE diagonal.
    values = np.where(u > v, (1-u)*a + (u-v)*b + v*d, (1-v)*a + (v-u)*e + u*d)
    return np.where(ok, values, np.nan)
