"""PNG 无损交付：仅用标准库（zlib/struct）编码与解码校验，无第三方依赖。

主表为 PNG 无损，可靠有序传输；H.264/HEVC 等仅列扩展表，本模块不涉及。
"""
import struct
import zlib

_PNG_SIG = b"\x89PNG\r\n\x1a\n"


def _chunk(tag: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + tag + data +
            struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff))


def _byte_value(value, where: str) -> int:
    try:
        as_int = int(value)
    except (TypeError, ValueError):
        raise ValueError("%s 不是整数像素值: %r" % (where, value))
    if as_int != value or not 0 <= as_int <= 255:
        raise ValueError("%s 超出 8-bit 像素范围: %r" % (where, value))
    return as_int


def encode_png_rgb(rows, width: int, height: int) -> bytes:
    """把 RGB 行序列编码为 8-bit RGB PNG（color type 2，无隔行）。

    rows: 可迭代的高度行，每行含 width 个 (r,g,b) 三元组；整数范围 0..255。
    """
    if not isinstance(width, int) or not isinstance(height, int) \
            or isinstance(width, bool) or isinstance(height, bool):
        raise ValueError("PNG 尺寸必须为整数: %r x %r" % (width, height))
    if width <= 0 or height <= 0:
        raise ValueError("PNG 尺寸必须为正: %sx%s" % (width, height))
    raw = bytearray()
    count = 0
    for row in rows:
        if count >= height:
            raise ValueError("行数超过 height %d" % height)
        pixels = list(row)
        if len(pixels) != width:
            raise ValueError("第 %d 行宽度 %d != %d" % (count, len(pixels), width))
        raw.append(0)  # filter type 0 (None)
        for px in pixels:
            try:
                r, g, b = px
            except (TypeError, ValueError):
                raise ValueError("第 %d 行像素必须为 RGB 三元组: %r" % (count, px))
            raw.extend((_byte_value(r, "R"), _byte_value(g, "G"),
                        _byte_value(b, "B")))
        count += 1
    if count != height:
        raise ValueError("行数 %d != height %d" % (count, height))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    compressed = zlib.compress(bytes(raw), 9)
    return (b"".join([
        _PNG_SIG,
        _chunk(b"IHDR", ihdr),
        _chunk(b"IDAT", compressed),
        _chunk(b"IEND", b""),
    ]))


def _iter_chunks(data: bytes):
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("PNG 数据必须为 bytes")
    if not bytes(data).startswith(_PNG_SIG):
        raise ValueError("非 PNG 签名")
    pos = len(_PNG_SIG)
    size = len(data)
    while pos < size:
        if pos + 12 > size:
            raise ValueError("PNG 块头被截断")
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        tag = bytes(data[pos + 4:pos + 8])
        end = pos + 8 + length
        if end + 4 > size:
            raise ValueError("PNG 块数据被截断: %r" % tag)
        body = bytes(data[pos + 8:end])
        crc = struct.unpack(">I", data[end:end + 4])[0]
        if (zlib.crc32(tag + body) & 0xffffffff) != crc:
            raise ValueError("PNG 块 CRC 校验失败: %r" % tag)
        yield tag, body
        pos = end + 4
        if tag == b"IEND":
            if pos != size:
                raise ValueError("PNG IEND 后有尾随字节")
            return
    raise ValueError("PNG 缺少 IEND")


def _parse_header(data: bytes) -> dict:
    chunks = list(_iter_chunks(data))
    if not chunks or chunks[0][0] != b"IHDR" or len(chunks[0][1]) != 13:
        raise ValueError("PNG 缺少合法 IHDR")
    width, height, depth, color, comp, filt, interlace = struct.unpack(
        ">IIBBBBB", chunks[0][1])
    if width <= 0 or height <= 0:
        raise ValueError("PNG 尺寸非法: %sx%s" % (width, height))
    return {
        "width": width, "height": height, "bit_depth": depth,
        "color_type": color, "compression": comp, "filter": filt,
        "interlace": interlace, "chunks": [tag for tag, _ in chunks],
    }


def png_info(data: bytes) -> dict:
    """从 PNG 字节读取 IHDR 与块序，供离线功能校验；不依赖 PIL。"""
    info = _parse_header(data)
    info.pop("chunks", None)
    return info


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def decode_png_rgb(data: bytes):
    """严格解码本层编码的 8-bit RGB 非隔行 PNG，返回 (width, height, rows)。

    校验所有块 CRC、IHDR 约束、IDAT 解压长度与扫描线滤波器；支持 PNG 五种
    标准滤波器，但对非 8-bit RGB/非隔行输入拒绝。
    """
    chunks = list(_iter_chunks(data))
    tags = [tag for tag, _ in chunks]
    if tags.count(b"IHDR") != 1 or tags[0] != b"IHDR":
        raise ValueError("PNG IHDR 缺失或重复")
    if tags.count(b"IEND") != 1 or tags[-1] != b"IEND":
        raise ValueError("PNG IEND 缺失或重复")
    idat = [body for tag, body in chunks if tag == b"IDAT"]
    if not idat or any(tag not in (b"IHDR", b"IDAT", b"IEND", b"tEXt", b"pHYs")
                       for tag in tags):
        raise ValueError("PNG 块序或未知关键块不合法: %r" % tags)
    header = _parse_header(data)
    if header["bit_depth"] != 8 or header["color_type"] != 2:
        raise ValueError("仅支持 8-bit RGB (color_type=2)")
    if header["compression"] != 0 or header["filter"] != 0 \
            or header["interlace"] != 0:
        raise ValueError("不支持压缩/滤波/隔行方式: %r" % header)
    width, height = header["width"], header["height"]
    try:
        raw = zlib.decompress(b"".join(idat))
    except zlib.error as exc:
        raise ValueError("PNG IDAT 解压失败: %s" % exc)
    bpp = 3
    stride = width * bpp
    if len(raw) != height * (stride + 1):
        raise ValueError("PNG 解压长度 %d != 期望 %d" %
                         (len(raw), height * (stride + 1)))
    rows = []
    previous = bytearray(stride)
    pos = 0
    for _ in range(height):
        filter_type = raw[pos]
        pos += 1
        line = bytearray(raw[pos:pos + stride])
        pos += stride
        if filter_type == 0:
            pass
        elif filter_type == 1:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + left) & 0xFF
        elif filter_type == 2:
            for i in range(stride):
                line[i] = (line[i] + previous[i]) & 0xFF
        elif filter_type == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + previous[i]) // 2)) & 0xFF
        elif filter_type == 4:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                up = previous[i]
                up_left = previous[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + _paeth(left, up, up_left)) & 0xFF
        else:
            raise ValueError("未知 PNG 扫描线滤波器: %d" % filter_type)
        rows.append([(line[i], line[i + 1], line[i + 2])
                     for i in range(0, stride, bpp)])
        previous = line
    return width, height, rows
