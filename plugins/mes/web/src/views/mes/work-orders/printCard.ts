import QRCode from "qrcode";
import { getMesWorkOrder } from "@plugins/mes/web/src/api/mes";
import { renderCardPage, renderCardDocument } from "./cardTemplate";

async function loadCard(id: string) {
  const { data } = await getMesWorkOrder(id);
  // 扫码报工仍按完整工单号查询，保留四个模块的二维码静区。
  const qr = await QRCode.toDataURL(data.work_order_no, {
    width: 512,
    margin: 4,
    errorCorrectionLevel: "M",
  });
  const brand = __PRODUCT_BRANDING__;
  return {
    page: renderCardPage(data, qr, brand.company_name || brand.title),
    number: data.work_order_no,
  };
}

export async function buildWorkOrderCard(id: string) {
  const card = await loadCard(id);
  return {
    html: renderCardDocument(card.number, [card.page]),
    filename: `${card.number.replace(/[\\/:*?"<>|]/g, "_")}-工单卡.html`,
  };
}

export async function openWorkOrderCard(id: string, download = false) {
  const { html, filename } = await buildWorkOrderCard(id);
  if (download) {
    const url = URL.createObjectURL(
      new Blob([html], { type: "text/html;charset=utf-8" }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } else {
    printDocument(html);
  }
}

export async function printProjectCards(
  projectNo: string,
  orders: { id: string; work_order_no: string }[],
  progress: (count: number) => void,
) {
  if (!orders.length) return;
  const pages: string[] = [];
  for (let i = 0; i < orders.length; i += 4) {
    const batch = await Promise.all(orders.slice(i, i + 4).map(async order => {
      try {
        return (await loadCard(order.id)).page;
      } catch {
        throw new Error(`工单 ${order.work_order_no} 加载失败，本批未打印，请重试`);
      }
    }));
    pages.push(...batch);
    progress(pages.length);
  }
  printDocument(renderCardDocument(projectNo, pages));
}

function printDocument(html: string) {
  const frame = document.createElement("iframe");
  frame.style.cssText = "position:fixed;width:0;height:0;border:0;";
  frame.setAttribute("sandbox", "allow-same-origin allow-modals");
  frame.onload = () => {
    frame.contentWindow?.addEventListener(
      "afterprint",
      () => frame.remove(),
      { once: true },
    );
    frame.contentWindow?.focus();
    frame.contentWindow?.print();
  };
  frame.srcdoc = html;
  document.body.append(frame);
}
