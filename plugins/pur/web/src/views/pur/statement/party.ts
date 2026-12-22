import type { Party } from "@plugins/pur/web/src/api/pur";
export const fields = [
  ["name", "名称"],
  ["tax_no", "税号"],
  ["address", "地址"],
  ["contact", "联系人"],
  ["phone", "电话"],
  ["bank", "开户行"],
  ["account_name", "户名"],
  ["account_no", "账号"],
] as const;
export function emptyParty(name: string): Party {
  return {
    name,
    tax_no: "",
    address: "",
    contact: "",
    phone: "",
    bank: "",
    account_name: "",
    account_no: "",
  };
}

export async function readBuyerTemplate(bytes: ArrayBuffer): Promise<Party> {
  return readTemplate(bytes, "J");
}
export async function readTemplate(
  bytes: ArrayBuffer,
  col: "J" | "D",
): Promise<Party> {
  const read = await openTemplate(bytes);
  const party = read(col);
  if (!party) throw Error("未在首张工作表找到抬头，请使用客户提供的对账模板");
  return party;
}

export async function openTemplate(bytes: ArrayBuffer) {
  const X = await import("xlsx");
  const book = X.read(bytes, { sheetRows: 11, sheets: 0 });
  const sheet = book.Sheets[book.SheetNames[0]];
  const cell = (key: string) =>
    String(sheet?.[key]?.w ?? sheet?.[key]?.v ?? "").trim();
  if (!cell("B2").includes("供货商") || !cell("H2").includes("购货商"))
    throw Error("未识别客户对账模板，请检查首张工作表");
  return (col: "J" | "D"): Party | undefined => {
    if (!cell(col + "2")) return undefined;
    const result = emptyParty("");
    fields.forEach(([key, label], i) => {
      const addr = col + (i + 2);
      if (
        sheet[addr]?.t === "n" &&
        (!Number.isSafeInteger(sheet[addr].v) ||
          String(sheet[addr].v).length > 15)
      )
        throw Error(label + "可能丢失精度，请在 Excel 中以文本格式填写原始值");
      result[key] = cell(addr);
      if (result[key].length > 256) throw Error(label + "超过 256 个字符");
    });
    return result;
  };
}

export function overlayParty(base: Party, imported?: Party): Party {
  const result = { ...base };
  if (imported)
    for (const [key] of fields) if (imported[key]) result[key] = imported[key];
  return result;
}
