import { spawnSync } from "node:child_process";
import { copyFile, mkdir, mkdtemp, readFile, rename, rm, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";

const { values } = parseArgs({
  options: {
    "harness-root": { type: "string" },
    "dsh-version": { type: "string" },
    "web-url": { type: "string", default: "http://127.0.0.1:8848/" },
    "api-url": { type: "string", default: "http://127.0.0.1:8000/" },
    output: { type: "string", default: "dist" }
  }
});

const targetVersion = values["dsh-version"];
if (!values["harness-root"] || !/^\d+\.\d+\.\d+(?:-[\dA-Za-z.-]+)?$/.test(targetVersion ?? "")) {
  throw new Error("请提供 --harness-root <已构建的 Harness 仓库> 和 --dsh-version <目标 DSH 版本>");
}

function serviceUrl(value) {
  const url = new URL(value);
  if (!["http:", "https:"].includes(url.protocol) || url.username || url.password || url.search || url.hash) {
    throw new Error("ERP 地址须使用 HTTP 或 HTTPS，并且不含凭据、查询参数或片段");
  }
  return url.href;
}

const readJson = async path => JSON.parse(await readFile(path, "utf8"));
const writeJson = (path, data) => writeFile(path, JSON.stringify(data, null, 2) + "\n");
const harnessRoot = resolve(values["harness-root"]);
const panelSource = join(harnessRoot, "packages/client/ui-erp-web");
const toolSource = join(harnessRoot, "packages/integration/tool-erp");
const local = import.meta.dirname;
const rootManifest = await readJson(join(local, "package.json"));
const panelManifest = await readJson(join(panelSource, "package.json"));
const output = resolve(values.output);
const webUrl = serviceUrl(values["web-url"]);
const apiUrl = serviceUrl(values["api-url"]);
const artifact = join(output, `dsh-erp-${rootManifest.version}-dsh-${targetVersion}.tgz`);

// Bundle only the standalone libraries. The installed DSH owns its shared runtime.
const requireHarness = createRequire(join(harnessRoot, "package.json"));
const requireTsdown = createRequire(requireHarness.resolve("tsdown"));
const { rolldown } = await import(pathToFileURL(requireTsdown.resolve("rolldown")).href);
await mkdir(output, { recursive: true });
const stage = await mkdtemp(join(output, ".dsh-erp-"));
const packageRoot = join(stage, "package");
try {
  const panel = join(packageRoot, "panel");
  await mkdir(panel, { recursive: true });
  await writeJson(join(packageRoot, "package.json"), {
    name: "dsh-erp",
    version: rootManifest.version,
    description: "ERP 管理端与管理智能体",
    license: "MIT",
    type: "module",
    engines: { dsh: targetVersion },
    dsh: rootManifest.dsh
  });
  await writeJson(join(panel, "package.json"), {
    name: panelManifest.name,
    version: panelManifest.version,
    type: "module",
    exports: { ".": "./index.js", "./client": "./client.js" },
    dsh: panelManifest.dsh
  });
  const client = await readFile(join(panelSource, "lib/client.js"), "utf8");
  await Promise.all([
    copyFile(join(panelSource, "lib/index.js"), join(panel, "index.js")),
    writeFile(join(panel, "client.js"), client.replace(/\n\/\/\# sourceMappingURL=[^\r\n]+\r?\n?$/, "\n")),
    copyFile(join(local, "navigation-guidance.mjs"), join(packageRoot, "navigation-guidance.mjs")),
    copyFile(join(harnessRoot, "LICENSE"), join(packageRoot, "LICENSE")),
    copyFile(join(toolSource, "node_modules/diff/LICENSE"), join(packageRoot, "LICENSE.diff")),
    copyFile(join(toolSource, "node_modules/zod/LICENSE"), join(packageRoot, "LICENSE.zod"))
  ]);
  const bundle = await rolldown({
    input: join(toolSource, "lib/index.js"),
    platform: "node",
    external: [/^@deepseek-ai\//, /^node:/]
  });
  try {
    await bundle.write({ file: join(packageRoot, "erp-tool.mjs"), format: "esm", codeSplitting: false });
  } finally {
    await bundle.close();
  }
  await writeFile(join(packageRoot, "cordis.patch.yml"), [
    "- insert:",
    "    - id: erp-web-panel",
    "      name: './panel/index.js'",
    "      config:",
    `        url: ${JSON.stringify(webUrl)}`,
    "        openOnStartup: false",
    "    - id: erp-api",
    "      name: './erp-tool.mjs'",
    "      config:",
    `        baseUrl: ${JSON.stringify(apiUrl)}`,
    "    - id: erp-navigation-guidance",
    "      name: './navigation-guidance.mjs'",
    ""
  ].join("\n"));
  const archive = join(stage, "plugin.tgz");
  const packed = spawnSync("tar", ["-czf", archive, "-C", stage, "package"], { stdio: "inherit" });
  if (packed.error) throw packed.error;
  if (packed.status !== 0) throw new Error("生成 DSH 插件压缩包失败");
  await rename(archive, artifact);
  console.log(artifact);
} finally {
  if (dirname(stage) === output && stage.startsWith(join(output, ".dsh-erp-"))) {
    await rm(stage, { recursive: true, force: true });
  }
}
