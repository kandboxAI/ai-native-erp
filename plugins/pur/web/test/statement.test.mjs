import assert from "node:assert/strict";
import fs from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { test } from "node:test";
const require = createRequire(
  new URL("../../../core/web/package.json", import.meta.url),
);
const ts = require("typescript"),
  X = require("xlsx"),
  dir = fileURLToPath(new URL("../src/views/pur/statement/", import.meta.url));
const load = (name) => {
  const mod = {};
  new Function(
    "exports",
    "require",
    ts.transpile(fs.readFileSync(dir + name + ".ts", "utf8"), {
      module: 1,
      target: 9,
    }),
  )(mod, (k) => (k === "xlsx" ? X : load(k.slice(2))));
  return mod;
};
const { renderStatement } = load("excel");
const template = fs.readFileSync(dir + "template.xls");
const sheet = (buf) =>
  Object.values(
    X.read(buf, { cellStyles: true, cellNF: true, sheetStubs: true }).Sheets,
  )[0];
const old = sheet(template);
for (const count of [1, 36, 37, 300])
  test("客户对账模板，明细 " + count + " 行", async () => {
    const data = {
      seller_profile: {
        name: "供应商",
        account_no: "0012345678901234567",
        tax_no: "911222",
      },
      buyer_profile: { name: "购货商", phone: "01234" },
      maker: "张三",
      total: (count * 12.5).toFixed(2),
      end_on: "2024-12-31",
      statement_on: "2025-01-08",
      lines: Array.from({ length: count }, (_, i) => ({
        delivery_on: "2024-01-08",
        delivery_no_snapshot: "000" + i,
        order_no_snapshot: "=A1",
        work_order_no_snapshot: "工单" + i,
        drawing_snapshot: "图号" + i,
        quantity: "1",
        unit_snapshot: i ? "kg" : "piece",
        unit_price: "12.50",
        amount: "12.50",
        description_snapshot: "订单" + i,
      })),
    };
    const bytes = await renderStatement(template, data, "大写");
    const out = sheet(bytes),
      last = Math.max(count, 36) + 12;
    assert.equal(out["!autofilter"].ref, "A11:K" + (last + 1));
    assert.match(out["B" + (last + 1)].v, /张三.*供货方确认.*购货商确认/);
    assert.equal(out.D2.v, data.seller_profile.name);
    assert.equal(out.J2.v, data.buyer_profile.name);
    assert.equal(out.E12.f, undefined);
    assert.equal(out["J" + last].f, "SUM(J12:J" + (last - 1) + ")");
    assert.equal(out["J" + last].v, count * 12.5);
    assert.equal(out.D9.v, data.seller_profile.account_no);
    assert.equal(out.D3.v, "911222");
    assert.equal(out.J6.v, "01234");
    assert.equal(out.E12.v, "=A1");
    assert.equal(out.C12.w, "2024/1/8");
    assert.equal(out["F" + (count + 11)].v, "工单" + (count - 1));
    assert.equal(out["!merges"].length, 36);
    if (count <= 36) {
      assert.deepEqual(out["!merges"], old["!merges"]);
      assert.deepEqual(out["!cols"], old["!cols"]);
      assert.deepEqual(out["!rows"], old["!rows"]);
      assert.equal(out.B10.v, "对账日期：   2025 年 1 月 8 日    ");
      assert.equal(out.B1.v, "2024. 12 月 份 对 账 单");
    }
  });

const { readBuyerTemplate, readTemplate } = load("party");
function makeTemplate(type, account) {
  const ws = X.utils.aoa_to_sheet([]);
  X.utils.sheet_add_aoa(
    ws,
    [["供货商", null, "供货甲", null, null, null, "购货商", null, "购货乙"]],
    { origin: "B2" },
  );
  X.utils.sheet_add_aoa(
    ws,
    [
      ["税号乙"],
      ["地址乙"],
      ["联系人乙"],
      ["01000"],
      ["银行乙"],
      ["户名乙"],
      [account],
    ],
    { origin: "J3" },
  );
  const book = X.utils.book_new();
  X.utils.book_append_sheet(book, ws, "模板");
  return X.write(book, { bookType: type, type: "array" });
}
for (const type of ["xls", "xlsx"])
  test(type + " 导入仅使用右侧八项购货商资料，保留账号前导零", async () => {
    const bytes = makeTemplate(type, "00123456789012345678");
    const party = await readBuyerTemplate(bytes);
    assert.deepEqual(Object.values(party), [
      "购货乙",
      "税号乙",
      "地址乙",
      "联系人乙",
      "01000",
      "银行乙",
      "户名乙",
      "00123456789012345678",
    ]);
    assert.equal((await readTemplate(bytes, "D")).name, "供货甲");
  });
test("拒绝空抬头和可能丢失精度的长账号", async () => {
  await assert.rejects(readBuyerTemplate(template), /抬头/);
  await assert.rejects(
    readBuyerTemplate(makeTemplate("xlsx", 1234567890123456)),
    /精度/,
  );
});

test("一份客户模板同时读取双方，空白项不覆盖档案且不修改原数据", async () => {
  const { openTemplate, overlayParty, emptyParty } = load("party");
  const read = await openTemplate(makeTemplate("xls", "001123456789012345"));
  const previous = { ...emptyParty("供货甲"), phone: "0123", bank: "开户行甲" };
  const seller = overlayParty(previous, read("D"));
  const buyer = overlayParty(emptyParty(""), read("J"));
  assert.equal(seller.name, "供货甲");
  assert.equal(seller.phone, "0123");
  assert.equal(seller.bank, "开户行甲");
  assert.equal(buyer.name, "购货乙");
  assert.equal(buyer.account_no, "001123456789012345");
  seller.phone = "111";
  assert.equal(previous.phone, "0123");
});
