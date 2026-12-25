"""仅适配随包的两份 BIFF8 原表，不接收外部文件。

Excel 97-2003 的图像、调色板、字体和样式由原表管理。这里替换 Workbook
流里的业务单元格及其索引，不解析或生成图片，不经 OOXML 转换。
"""
from collections import defaultdict
from decimal import Decimal
from struct import pack, pack_into, unpack_from, iter_unpack


def u16(data, offset=0):
    return unpack_from("<H", data, offset)[0]


def u32(data, offset=0):
    return unpack_from("<I", data, offset)[0]


def record(code, body=b""):
    return pack("<HH", code, len(body)) + body


def records(data, position=0):
    while position < len(data):
        code, size = unpack_from("<HH", data, position)
        yield code, data[position + 4:position + size + 4]
        position += size + 4
        if code == 0x000A:  # EOF
            break


class TemplateFile:
    """原表为 512 字节扇区的 CFB v3，Workbook 使用常规 FAT，目录位于首个目录扇区。"""

    def __init__(self, template):
        self.data = bytearray(template)
        if template[:8] != bytes.fromhex("d0cf11e0a1b11ae1") or u16(template, 30) != 9:
            raise ValueError("出货模板必须保留原始 Excel 97-2003 格式")
        self.tables = list(unpack_from(f"<{u32(template, 44)}I", template, 76))
        self.fat = []
        for index in self.tables:
            self.fat.extend(unpack_from("<128I", template, (index + 1) * 512))
        directory = (u32(template, 48) + 1) * 512
        self.entry = next(pos for pos in range(directory, directory + 512, 128)
                          if template[pos:pos + 18] == "Workbook\0".encode("utf-16le"))
        self.chain = []
        index = u32(template, self.entry + 116)
        while index != 0xFFFFFFFE:
            self.chain.append(index)
            if len(self.chain) > len(self.fat):
                raise ValueError("出货模板扇区链损坏")
            index = self.fat[index]
        self.workbook = b"".join(template[(n + 1) * 512:(n + 2) * 512] for n in self.chain)
        self.workbook = self.workbook[:u32(template, self.entry + 120)]

    def save(self, stream):
        # 只扩展 Workbook 链。其余流及目录项沿用原文件，清零闲置尾部，防止残留样例值。
        size = len(stream)
        required = (size + 511) // 512
        while len(self.chain) < required:
            sector = len(self.data) // 512 - 1
            self.data.extend(bytes(512))
            if sector == len(self.fat):
                if len(self.tables) >= 109:
                    raise ValueError("导出内容超出样表文件容量")
                pack_into("<I", self.data, 76 + len(self.tables) * 4, sector)
                self.tables.append(sector)
                self.fat.extend([0xFFFFFFFD] + [0xFFFFFFFF] * 127)
                pack_into("<I", self.data, 44, len(self.tables))
            else:
                self.chain.append(sector)
        for index, sector in enumerate(self.chain):
            self.fat[sector] = (self.chain[index + 1] if index + 1 < required else
                                0xFFFFFFFE if index < required else 0xFFFFFFFF)
            start = (sector + 1) * 512
            self.data[start:start + 512] = stream[index * 512:(index + 1) * 512].ljust(512, b"\0")
        for index, sector in enumerate(self.tables):
            pack_into("<128I", self.data, (sector + 1) * 512, *self.fat[index * 128:(index + 1) * 128])
        pack_into("<Q", self.data, self.entry + 120, size)
        return bytes(self.data)


# BIFF8 全局表和工作表记录。源文件的共享文本均位于第一个 SST 块。
SST, CONTINUE, EXTSST, BOUNDSHEET, NAME = 0xFC, 0x3C, 0xFF, 0x85, 0x18
INDEX, DIMENSIONS, ROW, DBCELL, MERGES, DRAWING = 0x20B, 0x200, 0x208, 0xD7, 0xE5, 0xEC
LABELSST, BLANK, MULBLANK, NUMBER, RK, MULRK, FORMULA = 0xFD, 0x201, 0xBE, 0x203, 0x27E, 0xBD, 6


def template_strings(block):
    pos = 8
    result = []
    for _ in range(u32(block, 4)):
        start = pos
        length, flags = unpack_from("<HB", block, pos)
        pos += 3
        runs = u16(block, pos) if flags & 8 else 0
        pos += 2 if flags & 8 else 0
        if flags & 4:
            raise ValueError("原表不支持带拼音扩展的共享字符串")
        end = pos + length * (2 if flags & 1 else 1)
        text = block[pos:end].decode("utf-16le" if flags & 1 else "latin1")
        pos = end + 4 * runs
        result.append((text, block[start:pos], block[end:pos]))
    if pos != len(block):
        raise ValueError("原表共享字符串跨记录")
    return result


def unicode_text(value, runs=b""):
    data = value.encode("utf-16le")
    header = pack("<HB", len(data) // 2, 9 if runs else 1)
    return header + (pack("<H", len(runs) // 4) if runs else b"") + data + runs


class StringPool:
    """复用原表未改动的富文本。写入文本只生成 LABELSST，不解释为公式。"""

    def __init__(self):
        self.values = {}
        self.count = 0

    def index(self, value):
        self.count += 1
        return self.values.setdefault(value, len(self.values))

    def serialize(self, start):
        # 每条 BIFF8 记录最多 8224 字节。优先在字符串之间分块，长工单号列表可续写。
        output = bytearray()
        chunk = bytearray(pack("<II", self.count, len(self.values)))
        anchors = []
        step = max(8, (len(self.values) + 127) // 128)

        def flush():
            output.extend(record(CONTINUE if output else SST, chunk))
            chunk.clear()

        for index, raw in enumerate(self.values):
            if len(chunk) + len(raw) > 8224:
                flush()
            if index % step == 0:
                relative = 4 + len(chunk)
                anchors.append(pack("<IHH", start + len(output) + relative, relative, 0))
            while len(raw) > 8224:
                # 长文本为普通双字节字符串，续记录的首字节标记 Unicode。
                chunk.extend(raw[:8223])
                raw = b"\x01" + raw[8223:]
                flush()
            chunk.extend(raw)
        flush()
        return bytes(output) + record(EXTSST, pack("<H", step) + b"".join(anchors))


def row_blocks(rows, first_position):
    """每 32 行索引一次，重算 Excel 直接跳转到行块时所需的字节位置。"""
    blocks = bytearray()
    addresses = []
    for index in range(0, len(rows), 32):
        part = rows[index:index + 32]
        heads = b"".join(head for head, _ in part)
        cells = b"".join(body for _, body in part)
        addresses.append(first_position + len(blocks) + len(heads) + len(cells))
        offsets = [len(heads) - len(part[0][0]), *(len(body) for _, body in part[:-1])]
        blocks.extend(heads + cells + record(DBCELL, pack("<I", len(heads) + len(cells))
                                            + pack(f"<{len(offsets)}H", *offsets)))
    return bytes(blocks), pack(f"<{len(addresses)}I", *addresses)


def source_cells(code, body):
    """拆开原表压缩的数字/空白记录，保留每个单元格原有的 XF 样式号。"""
    if code in (MULBLANK, MULRK):
        row, first = unpack_from("<HH", body)
        width = 2 if code == MULBLANK else 6
        for col in range(first, u16(body, len(body) - 2) + 1):
            start = 4 + (col - first) * width
            yield (BLANK if code == MULBLANK else RK), pack("<HH", row, col) + body[start:start + width]
    elif code in (LABELSST, BLANK, NUMBER, RK, FORMULA):
        yield code, body
    else:
        raise ValueError(f"无法识别样表行记录 {code:#x}")


def value_record(code, body, row, value, pool, strings, extra):
    address = pack("<H", row - 1) + body[2:6]
    if code == FORMULA:
        # 保留客户表内的数量×单价、合计公式，同时更新不重算时使用的缓存值。
        result = bytearray(address + pack("<d", float(value or 0)) + body[14:])
        if result[22] == 0x44:  # 两个 ptgRef
            for position in (23, 28):
                pack_into("<H", result, position, row - 1)
        elif result[22] == 0x25:  # ptgArea: SUM 范围终行
            pack_into("<H", result, 25, u16(body, 25) + extra)
        return record(FORMULA, result)
    if value is None or value == "":
        return record(BLANK, address)
    if isinstance(value, (int, float, Decimal)):
        return record(NUMBER, address + pack("<d", float(value)))
    if isinstance(value, bytes):
        entry = value
    else:
        # 只有 A1 的公司抬头是带字体分段的可变字段。号码位于最后一段。
        runs = strings[0][2] if row == 1 else b""
        entry = unicode_text(value, runs)
    return record(LABELSST, address + pack("<I", pool.index(entry)))


def fill_rows(source, values, strings, pool, first, extra):
    headers = {}
    cells = defaultdict(list)
    for code, body in source:
        if code == ROW:
            headers[u16(body) + 1] = body
        elif code != DBCELL:
            for cell_code, data in source_cells(code, body):
                cells[u16(data) + 1].append((cell_code, data))
    output = []
    for row in range(1, len(headers) + extra + 1):
        # 明细区只复用原表两种行样式，合计及以下行按实际增减量反向映射。
        original = min(row, first + 1) if row < first + 2 + extra else row - extra
        header = pack("<H", row - 1) + headers[original][2:]
        contents = bytearray()
        for code, data in cells[original]:
            col = u16(data, 2)
            address = f"{chr(65 + col)}{row}"
            if address in values:
                value = values[address]
            elif code == LABELSST:
                value = strings[u32(data, 6)][1]
            else:
                contents.extend(record(code, pack("<H", row - 1) + data[2:]))
                continue
            contents.extend(value_record(code, data, row, value, pool, strings, extra))
        output.append((record(ROW, header), bytes(contents)))
    return output


def sheet_footer(source, first, extra, carton_ranges):
    output = bytearray()
    for code, data in source:
        if code == MERGES:
            regions = []
            for top, bottom, left, right in iter_unpack("<HHHH", data[2:]):
                if carton_ranges is not None and top == first - 1 and left in (0, 1):
                    continue
                shift = extra if top >= first + 1 else 0
                regions.append(pack("<HHHH", top + shift, bottom + shift, left, right))
            for start, end in carton_ranges or ():
                if end > start:
                    regions.extend(pack("<HHHH", start - 1, end - 1, col, col) for col in (0, 1))
            data = pack("<H", len(regions)) + b"".join(regions)
        elif code == DRAWING and extra:
            # 页脚随合计行上下平移，保持图形内容、横向位置和尺寸。
            anchor = data.find(bytes.fromhex("10f012000000"))
            if anchor >= 0 and u16(data, anchor + 12) >= first + 1:
                data = bytearray(data)
                for field in (anchor + 12, anchor + 20):
                    pack_into("<H", data, field, u16(data, field) + extra)
        output.extend(record(code, data))
    return bytes(output)


def fill_template(template, first, count, fields, carton_ranges=None):
    """按实际明细数增减原表两行明细，联动更新合计和页脚。"""
    file = TemplateFile(template)
    stream = file.workbook
    globals_ = list(records(stream))
    starts = [u32(body) for code, body in globals_ if code == BOUNDSHEET]
    strings = template_strings(next(body for code, body in globals_ if code == SST))
    values = fields(strings[0][0])
    sheet = list(records(stream, starts[0]))
    begin = next(i for i, (code, _) in enumerate(sheet) if code == ROW)
    end = max(i for i, (code, _) in enumerate(sheet) if code == DBCELL) + 1
    extra = count - 2
    pool = StringPool()
    rows = fill_rows(sheet[begin:end], values, strings, pool, first, extra)

    # 其他工作表、OfficeArt 图片数据以及全局 FONT/XF/PALETTE 记录均逐字节复用。
    header = bytearray()
    bounds = []
    for code, body in globals_:
        if code == BOUNDSHEET:
            bounds.append(len(header) + 4)
        if code == NAME and body.endswith(pack("<HHHH", 0, len(rows) - extra - 1, 0, 8 if first == 13 else 6)):
            body = body[:-6] + pack("<H", len(rows) - 1) + body[-4:]
        if code == SST:
            header.extend(pool.serialize(len(header)))
        elif code != EXTSST:
            header.extend(record(code, body))
    preamble = bytearray()
    for code, body in sheet[:begin]:
        if code == INDEX:
            pointer = len(preamble) + 4
            body = body[:8] + pack("<I", len(rows)) + body[12:16] + bytes(4 * ((len(rows) + 31) // 32))
        if code == DIMENSIONS:
            body = body[:4] + pack("<I", len(rows)) + body[8:]
        preamble.extend(record(code, body))
    data, positions = row_blocks(rows, len(header) + len(preamble))
    preamble[pointer + 16:pointer + 16 + len(positions)] = positions
    footer = sheet_footer(sheet[end:], first, extra, carton_ranges)
    following = starts[1] if len(starts) > 1 else len(stream)
    next_start = len(header) + len(preamble) + len(data) + len(footer)
    pack_into("<I", header, bounds[0], len(header))
    for pos, original in zip(bounds[1:], starts[1:]):
        pack_into("<I", header, pos, next_start + original - following)
    return file.save(header + preamble + data + footer + stream[following:])
