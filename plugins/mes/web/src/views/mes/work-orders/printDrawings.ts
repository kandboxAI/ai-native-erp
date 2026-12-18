export async function printDrawings(
  orders: { number: string; url: string }[],
  progress: (count: number) => void,
) {
  if (!orders.length) return;
  const { PDFDocument } = await import("pdf-lib");
  const merged = await PDFDocument.create();
  for (const [index, order] of orders.entries()) {
    try {
      const response = await fetch(order.url, { signal: AbortSignal.timeout(60000) });
      if (!response.ok) throw new Error("图纸下载失败");
      const source = await PDFDocument.load(await response.arrayBuffer());
      if (!source.getPageCount()) throw new Error("空白文档");
      const pages = await merged.copyPages(source, source.getPageIndices());
      for (const page of pages) merged.addPage(page);
      progress(index + 1);
    } catch {
      throw new Error(`工单 ${order.number} 的 PDF 加载失败，本批未打印，请检查文件或重新打开打印窗口`);
    }
  }
  const bytes = await merged.save();
  const url = URL.createObjectURL(new Blob([new Uint8Array(bytes)], { type: "application/pdf" }));
  const frame = document.createElement("iframe");
  frame.style.cssText = "position:fixed;left:-100vw;top:0;width:100vw;height:100vh;border:0;";
  const cleanup = () => {
    frame.remove();
    URL.revokeObjectURL(url);
  };
  await new Promise<void>((resolve, reject) => {
    const failed = () => {
      cleanup();
      reject(new Error("无法打开打印窗口，请检查浏览器的 PDF 预览设置"));
    };
    const timer = window.setTimeout(failed, 60000);
    frame.onerror = () => {
      clearTimeout(timer);
      failed();
    };
    frame.onload = () => {
      clearTimeout(timer);
      try {
        const viewer = frame.contentWindow;
        if (!viewer) return failed();
        viewer.addEventListener("afterprint", cleanup, { once: true });
        viewer.focus();
        viewer.print();
        window.setTimeout(cleanup, 600000);
        resolve();
      } catch {
        failed();
      }
    };
    frame.src = url;
    document.body.append(frame);
  });
}
