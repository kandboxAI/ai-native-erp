import type { Bill } from "@plugins/pur/web/src/api/pur";
import { fields } from "./party";

// 客户 BIFF8 模板。只替换单元格值和受行数、字节位置影响的记录，保留原 XF、图形、打印设置。
type Bytes = Uint8Array;
type RecordData = { type: number; data: Bytes };
const view = (b: Bytes) => new DataView(b.buffer, b.byteOffset, b.length);
const u16 = (b: Bytes, i = 0) => view(b).getUint16(i, true);
const set16 = (b: Bytes, i: number, n: number) => view(b).setUint16(i, n, true);
const set32 = (b: Bytes, i: number, n: number) => view(b).setUint32(i, n, true);
function join(parts: Bytes[]) {
  const out = new Uint8Array(parts.reduce((n, b) => n + b.length, 0));
  let pos = 0;
  for (const part of parts) {
    out.set(part, pos);
    pos += part.length;
  }
  return out;
}
function record(type: number, data: Bytes) {
  const header = new Uint8Array(4);
  set16(header, 0, type);
  set16(header, 2, data.length);
  return join([header, data]);
}
function records(stream: Bytes) {
  const result: RecordData[] = [];
  for (let i = 0; i + 4 <= stream.length;) {
    const type = u16(stream, i),
      len = u16(stream, i + 2);
    if (!type) break;
    result.push({ type, data: stream.slice(i + 4, i + 4 + len) });
    i += 4 + len;
  }
  return result;
}

// 每个字符串完整放入一个 SST 或 CONTINUE 记录，单元格内容始终按文本写入。
class Strings {
  ids = new Map<string, number>();
  count = 0;
  id(text: string) {
    this.count++;
    if (!this.ids.has(text)) this.ids.set(text, this.ids.size);
    return this.ids.get(text)!;
  }
  bytes() {
    const header = new Uint8Array(8);
    set32(header, 0, this.count);
    set32(header, 4, this.ids.size);
    const output: Bytes[] = [];
    let parts = [header],
      size = 8;
    const flush = () =>
      output.push(record(output.length ? 0x3c : 0xfc, join(parts)));
    for (const text of this.ids.keys()) {
      const data = new Uint8Array(3 + 2 * text.length);
      if (data.length > 8224) throw Error("单元格文字过长，请缩短备注");
      if (size + data.length > 8224) {
        flush();
        parts = [];
        size = 0;
      }
      set16(data, 0, text.length);
      data[2] = 1;
      for (let i = 0; i < text.length; i++)
        set16(data, 3 + 2 * i, text.charCodeAt(i));
      parts.push(data);
      size += data.length;
    }
    flush();
    return join(output);
  }
}

function values(b: Bill, upper: string, last: number) {
  const cells = new Map<number, string | number>();
  const put = (r: number, c: number, value: string | number) =>
    cells.set(r * 16 + c, value);
  const [year, month] = b.end_on.split("-");
  const [y, m, d] = b.statement_on.split("-");
  put(
    0,
    1,
    year +
      ". " +
      Number(month) +
      " 月 份 对 账 单" +
      (b.status === "已作废" ? "（已作废）" : ""),
  );
  fields.forEach(([key], i) => {
    put(i + 1, 3, b.seller_profile?.[key] ?? (i === 0 ? b.supplier : ""));
    put(i + 1, 9, b.buyer_profile?.[key] ?? (i === 0 ? b.buyer : ""));
  });
  put(
    9,
    1,
    "对账日期：   " + y + " 年 " + Number(m) + " 月 " + Number(d) + " 日    ",
  );
  for (let i = 0; i < last - 11; i++) put(i + 11, 1, String(i + 1));
  const numeric = (v: string) =>
    v.replace(/[^0-9]/g, "").length > 15 ? v : Number(v);
  b.lines.forEach((line, i) => {
    const unit = line.unit_snapshot;
    const note = [
      unit && !["件", "piece", "pcs"].includes(unit.toLowerCase())
        ? "单位：" + unit
        : "",
      line.description_snapshot,
    ]
      .filter(Boolean)
      .join("，");
    const row = [
      Date.parse(line.delivery_on + "T00:00:00Z") / 86400000 + 25569,
      line.delivery_no_snapshot || "",
      line.order_no_snapshot,
      line.work_order_no_snapshot,
      line.drawing_snapshot || "",
      numeric(line.quantity),
      numeric(line.unit_price),
      numeric(line.amount),
      note,
    ];
    row.forEach((val, j) => put(i + 11, j + 2, val));
  });
  put(last, 1, "合计金额人民币(大写):" + upper);
  put(
    last + 1,
    1,
    " 制单人：" +
      b.maker.padEnd(18, " ") +
      "供货方确认（签章）：                                    购货商确认（签章）：                   ",
  );
  return cells;
}

// Excel 97–2003 每个行块最多 32 行。重算 INDEX 和 DBCELL，避免扩行后定位到旧地址。
function blocks(rows: Bytes[], cells: Bytes[][]) {
  const output: Bytes[] = [];
  const offsets: number[] = [];
  let length = 0;
  for (let i = 0; i < rows.length; i += 32) {
    const headers = rows.slice(i, i + 32),
      entries = cells.slice(i, i + 32).map(join);
    const db = new Uint8Array(4 + 2 * entries.length);
    const block = join([...headers, ...entries]);
    set32(db, 0, block.length);
    set16(db, 4, (headers.length - 1) * headers[0].length);
    for (let j = 1; j < entries.length; j++)
      set16(db, 4 + 2 * j, entries[j - 1].length);
    offsets.push(length + block.length);
    const index = record(0xd7, db);
    output.push(block, index);
    length += block.length + index.length;
  }
  return { body: join(output), offsets };
}

export async function renderStatement(
  template: ArrayBuffer,
  b: Bill,
  upper: string,
) {
  const X = await import("xlsx");
  const raw = new Uint8Array(template);
  const book = X.read(raw, { type: "array" });
  const sheet = book.Sheets[book.SheetNames[0]];
  const stream = X.CFB.find(
    X.CFB.read(raw, { type: "array" }),
    "Workbook",
  ).content;
  const all = records(new Uint8Array(stream));
  const start = all.findIndex((r) => r.type === 0xa) + 1;
  const end = all.findIndex((r, i) => i >= start && r.type === 0xa) + 1;
  const page = all.slice(start, end);
  const rows = page.filter((r) => r.type === 0x208);
  if (rows.length !== 49 || !sheet.B49) throw Error("对账单模板不匹配");
  const last = Math.max(36, b.lines.length) + 11;
  if (last > 65534) throw Error("超过 XLS 行数上限，请拆分对账");
  const content = values(b, upper, last),
    sst = new Strings();
  const source: RecordData[][] = rows.map(() => []);
  for (const { type, data } of page) {
    if (type === 0xbe) {
      for (
        let col = u16(data, 2), pos = 4;
        pos < data.length - 2;
        col++, pos += 2
      ) {
        const cell = join([data.slice(0, 4), data.slice(pos, pos + 2)]);
        set16(cell, 2, col);
        source[u16(data)].push({ type: 0x201, data: cell });
      }
    } else if ([0x201, 0xfd, 0x27e, 6].includes(type))
      source[u16(data)].push({ type, data });
  }
  const headers: Bytes[] = [],
    cells: Bytes[][] = [];
  for (let r = 0; r < last + 2; r++) {
    const from = r >= last ? r - last + 47 : Math.min(r, 46);
    const row = rows[from].data.slice();
    set16(row, 0, r);
    headers.push(record(0x208, row));
    cells.push(
      source[from].map(({ type, data }) => {
        const c = u16(data, 2);
        const base = data.slice(0, 6);
        set16(base, 0, r);
        let value = content.get(r * 16 + c);
        if (type === 6) {
          // J48 原表 SUM(J12:J47) 的区域末行与缓存值。
          if (b.total.replace(".", "").length > 15) value = b.total;
          else {
            const formula = data.slice();
            set16(formula, 0, r);
            set16(formula, 25, last - 1);
            view(formula).setFloat64(6, Number(b.total), true);
            return record(6, formula);
          }
        }
        if (value === undefined && type === 0xfd)
          value = sheet[X.utils.encode_cell({ r: from, c })].v;
        if (value === undefined || value === "") return record(0x201, base);
        if (typeof value === "number") {
          const num = new Uint8Array(8);
          view(num).setFloat64(0, value, true);
          return record(0x203, join([base, num]));
        }
        const ref = new Uint8Array(4);
        set32(ref, 0, sst.id(value));
        return record(0xfd, join([base, ref]));
      }),
    );
  }
  const { body, offsets } = blocks(headers, cells);
  const firstRow = page.findIndex((r) => r.type === 0x208);
  const afterRows = page.map((r) => r.type).lastIndexOf(0xd7) + 1;
  const index = new Uint8Array(16 + 4 * offsets.length);
  set32(index, 8, last + 2);
  const prefix = page.slice(0, firstRow).map(({ type, data }) => {
    if (type === 0x200) set32(data, 4, last + 2);
    if (type === 0x20b) return record(type, index);
    return record(type, data);
  });
  const suffix = join(
    page.slice(afterRows).map(({ type, data }) => {
      if (type === 0xe5)
        for (let i = 2; i < data.length; i += 8) {
          if (u16(data, i) >= 47)
            for (const pos of [i, i + 2])
              set16(data, pos, u16(data, pos) + last - 47);
        }
      return record(type, data);
    }),
  );
  const globals = all
    .slice(0, start)
    .filter((r) => r.type !== 0xff)
    .map(({ type, data }) => {
      if (type === 0xfc) return sst.bytes();
      // _FilterDatabase 名称中的末行同步移动，打印标题保持原值。
      if (type === 0x18 && data[15] === 13) set16(data, 21, last + 1);
      return record(type, data);
    });
  const pos = globals.reduce((sum, x) => sum + x.length, 0);
  const before = prefix.reduce((sum, x) => sum + x.length, 0);
  const tabs = globals.filter((x) => u16(x) === 0x85);
  set32(tabs[0], 4, pos);
  set32(tabs[1], 4, pos + before + body.length + suffix.length);
  const idx = prefix.find((x) => u16(x) === 0x20b)!;
  set32(
    idx,
    16,
    pos +
      prefix
        .slice(
          0,
          prefix.findIndex((x) => u16(x) === 0x55),
        )
        .reduce((n, x) => n + x.length, 0),
  );
  offsets.forEach((off, i) => set32(idx, 20 + 4 * i, pos + before + off));
  const tail = all.slice(end).map((r) => record(r.type, r.data));
  const cfb = X.CFB.utils.cfb_new();
  X.CFB.utils.cfb_add(
    cfb,
    "Workbook",
    join([...globals, ...prefix, body, suffix, ...tail]),
  );
  return new Uint8Array(X.CFB.write(cfb, { type: "array" }));
}
