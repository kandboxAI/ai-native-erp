import type { Plugin } from "vite";

const imageTypes: Record<string, string> = {
  png: "image/png",
  webp: "image/webp",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  ico: "image/x-icon"
};

// PDF 等独立文件没有 HTML 图标声明，浏览器会请求站点根目录的 ICO。
export async function toFavicon(source: Uint8Array) {
  const { createCanvas, loadImage } = await import("@napi-rs/canvas");
  const image = await loadImage(Buffer.from(source));
  const size = 64;
  const canvas = createCanvas(size, size);
  const scale = size / Math.max(image.width, image.height);
  const w = image.width * scale;
  const h = image.height * scale;
  canvas.getContext("2d").drawImage(image, (size - w) / 2, (size - h) / 2, w, h);
  const png = canvas.toBuffer("image/png");
  // ICONDIR + 一个 ICONDIRENTRY，内嵌 32 位 PNG。
  const header = Buffer.alloc(22);
  header.writeUInt16LE(1, 2);
  header.writeUInt16LE(1, 4);
  header[6] = header[7] = size;
  header.writeUInt16LE(1, 10);
  header.writeUInt16LE(32, 12);
  header.writeUInt32LE(png.length, 14);
  header.writeUInt32LE(header.length, 18);
  return Buffer.concat([header, png]);
}

export async function brandingAssets(
  profileAssets: ReadonlyMap<string, Uint8Array>,
  favicon: string
): Promise<Plugin> {
  const assets = new Map(profileAssets);
  const icon = assets.get(favicon.replace(/^\//, ""));
  if (icon) {
    assets.set(
      "favicon.ico",
      /\.ico$/i.test(favicon) ? icon : await toFavicon(icon)
    );
  }
  return {
    name: "branding-assets",
    configureServer(server) {
      if (!assets.size) return;
      const base = server.config.base;
      server.middlewares.use((request, response, next) => {
        if (request.method !== "GET" && request.method !== "HEAD") return next();
        const url = request.url?.split("?", 1)[0];
        if (!url?.startsWith(base) && url !== "/favicon.ico") return next();
        const path = url === "/favicon.ico" ? "favicon.ico" : url.slice(base.length);
        const image = assets.get(path);
        if (!image) return next();
        response.setHeader("Content-Type", imageTypes[path.split(".").at(-1)!.toLowerCase()]);
        response.setHeader("Content-Length", image.byteLength);
        response.setHeader("Cache-Control", "no-cache");
        response.end(request.method === "HEAD" ? undefined : image);
      });
    },
    generateBundle() {
      for (const [fileName, source] of assets) {
        this.emitFile({ type: "asset", fileName, source });
      }
    }
  };
}
