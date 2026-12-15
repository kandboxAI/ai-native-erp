import QRCode from "qrcode";
import { getMesWorkOrder } from "@plugins/mes/web/src/api/mes";
import { renderWorkOrderCard } from "./cardTemplate";

export async function buildWorkOrderCard(id: string) {
  const { data } = await getMesWorkOrder(id);
  // 扫码报工仍按完整工单号查询，保留四个模块的二维码静区。
  const qr = await QRCode.toDataURL(data.work_order_no, {
    width: 512,
    margin: 4,
    errorCorrectionLevel: "M",
  });
  const brand = __PRODUCT_BRANDING__;
  return {
    html: renderWorkOrderCard(data, qr, brand.company_name || brand.title),
    filename: `${data.work_order_no.replace(/[\\/:*?"<>|]/g, "_")}-工单卡.html`,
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
}
