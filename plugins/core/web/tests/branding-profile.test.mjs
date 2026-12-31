import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { getDesktopBranding, getWebBranding, productBrandingHtml } from "../../../../product-branding.mjs";

test("only the active deployment profile publishes its referenced images", (t) => {
  const root = mkdtempSync(join(tmpdir(), "erp-branding-profile-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const plugin = join(root, "plugins", "mes");
  const profiles = join(root, "branding", "profiles");
  const images = join(profiles, "customer");
  mkdirSync(join(plugin, "miniprogram"), { recursive: true });
  mkdirSync(images, { recursive: true });
  const json = (path, value) => writeFileSync(path, JSON.stringify(value));
  json(join(root, "product-branding.json"), { default: { title: "通用系统" } });
  writeFileSync(join(plugin, "plugin.toml"), 'key = "mes"\nlayer = "L3"\nfrontend_manifest = "frontend.json"\n');
  writeFileSync(join(plugin, "miniprogram", "services.ts"), "");
  json(join(plugin, "frontend.json"), {
    format_version: 1, web_view_roots: ["mes"], miniapp_pages: [],
    miniapp_service_provider: "miniprogram/services.ts", branding: { title: "通用 MES" },
  });
  json(join(profiles, "customer.json"), {
    plugin_key: "mes",
    desktop: { product_name: "客户智能助手", icon: "desktop.png" },
    branding: {
      title: "客户 MES", logo: "/branding/customer/mark.png", favicon: "/branding/customer/mark.png",
      sidebar_logo_style: "wordmark",
      login: { logo: "/branding/customer/logo.webp", background: "/branding/customer/workshop.jpg" },
    },
  });
  for (const name of ["mark.png", "logo.webp", "workshop.jpg", "unused.png", "desktop.png"]) {
    writeFileSync(join(images, name), name);
  }

  const customer = getWebBranding(["mes"], "customer", root);
  const desktop = getDesktopBranding(["mes"], "mes", root, "customer");
  assert.equal(desktop.profile, "customer");
  assert.deepEqual(desktop.desktop, { product_name: "客户智能助手", icon: "desktop.png" });
  assert.equal(getDesktopBranding(["mes"], "other", root, "customer").desktop, undefined);
  assert.equal(getDesktopBranding([], "mes", root, "customer").desktop, undefined);
  json(join(profiles, "other.json"), { plugin_key: "mes", branding: { title: "其他客户" } });
  assert.equal(getDesktopBranding(["mes"], "mes", root, "other").desktop, undefined);
  assert.equal(customer.branding.desktop, undefined);
  assert.equal(customer.branding.title, "客户 MES");
  assert.equal(customer.branding.sidebar_logo_style, "wordmark");
  assert.deepEqual([...customer.assets.keys()], [
    "branding/customer/mark.png", "branding/customer/logo.webp", "branding/customer/workshop.jpg",
  ]);
  const html = productBrandingHtml(customer.branding).transformIndexHtml.handler(
    '<title>Default</title><link rel="icon" href="/favicon.ico" />', { base: "/mes/" },
  );
  assert.match(html, /<title>客户 MES<\/title>/);
  assert.match(html, /href="\/mes\/branding\/customer\/mark\.png"/);

  const core = getWebBranding([], "customer", root);
  assert.equal(core.branding.title, "通用系统");
  assert.equal(core.branding.sidebar_logo_style, "standard");
  assert.equal(core.assets.size, 0);
  for (const invalid of [{ icon: "../other.png" }, { app_id: "override" }, { product_name: "a/b" }]) {
    json(join(profiles, "invalid.json"), { plugin_key: "mes", branding: { title: "客户" }, desktop: invalid });
    assert.throws(() => getDesktopBranding(["mes"], "mes", root, "invalid"), /客户桌面/);
  }
});

test("standalone files use the active profile icon in development and builds", async () => {
  const { brandingAssets } = await import("../build/brandingAssets.ts");
  const { createCanvas } = await import("@napi-rs/canvas");
  const png = createCanvas(16, 16).toBuffer("image/png");
  const assets = new Map([["branding/customer/mark.png", png]]);
  const plugin = await brandingAssets(assets, "/branding/customer/mark.png");
  const output = new Map();
  const emitFile = ({ fileName, source }) => output.set(fileName, source);
  plugin.generateBundle.call({ emitFile });
  const ico = output.get("favicon.ico");
  assert.equal(ico.readUInt16LE(2), 1);
  assert.equal(ico.readUInt32LE(14) + ico.readUInt32LE(18), ico.length);
  assert.equal(ico.toString("ascii", 23, 26), "PNG");
  assert.equal(assets.size, 1);
  let serve;
  plugin.configureServer({
    config: { base: "/mes/" },
    middlewares: { use(handler) { serve = handler; } },
  });
  for (const url of ["/favicon.ico?v=1", "/mes/favicon.ico"]) {
    const headers = {};
    let body;
    serve({ method: "GET", url }, {
      setHeader(key, value) { headers[key] = value; },
      end(value) { body = value; },
    }, () => assert.fail("missing favicon"));
    assert.equal(headers["Content-Type"], "image/x-icon");
    assert.deepEqual(body, ico);
  }
  output.clear();
  const core = await brandingAssets(new Map(), "/favicon.ico");
  core.generateBundle.call({ emitFile });
  assert.equal(output.size, 0);
  const custom = await brandingAssets(new Map([["brand.ico", ico]]), "/brand.ico");
  custom.generateBundle.call({ emitFile });
  assert.equal(output.get("favicon.ico"), ico);
});
