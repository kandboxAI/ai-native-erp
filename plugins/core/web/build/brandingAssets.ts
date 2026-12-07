import type { Plugin } from "vite";

const imageTypes: Record<string, string> = {
  png: "image/png",
  webp: "image/webp",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  ico: "image/x-icon"
};

export function brandingAssets(assets: ReadonlyMap<string, Uint8Array>): Plugin {
  return {
    name: "branding-assets",
    configureServer(server) {
      if (!assets.size) return;
      const base = server.config.base;
      server.middlewares.use((request, response, next) => {
        if (request.method !== "GET" && request.method !== "HEAD") return next();
        const url = request.url?.split("?", 1)[0];
        if (!url?.startsWith(base)) return next();
        const path = url.slice(base.length);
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
