import { readFileSync, realpathSync } from "node:fs";
import { isAbsolute, join, relative, sep } from "node:path";
import { readPluginFrontends, repositoryRoot } from "./plugin-frontends.mjs";
import { brandAssetFields, validateBranding } from "./branding-schema.mjs";

function mergeBranding(...layers) {
  return layers.reduce((result, layer) => ({
    ...result, ...layer, login: { ...result.login, ...layer?.login },
  }), {});
}

function validateProfile(profile, name, frontends) {
  if (!profile || typeof profile !== "object" || Array.isArray(profile) ||
    !["branding,plugin_key", "branding,desktop,plugin_key"].includes(Object.keys(profile).sort().join(",")) ||
    typeof profile.plugin_key !== "string" || !Object.hasOwn(frontends, profile.plugin_key))
    throw new Error(`客户展示方案无效：${name}`);
  validateBranding(profile.branding, name);
  if (Object.hasOwn(profile, "desktop")) {
    const desktop = profile.desktop;
    if (!desktop || typeof desktop !== "object" || Array.isArray(desktop) ||
      Object.keys(desktop).some(key => !["product_name", "icon"].includes(key)) ||
      Object.values(desktop).some(value => typeof value !== "string" || !value || value !== value.trim()) ||
      (desktop.product_name && (desktop.product_name.length > 80 || /[<>:"/\\|?*\x00-\x1f]/u.test(desktop.product_name))) ||
      (desktop.icon && !/^[\w-][\w.-]*\.png$/i.test(desktop.icon)))
      throw new Error(`客户桌面名称或图标配置无效：${name}`);
  }
}

function isOutside(root, file) {
  const path = relative(root, file);
  return path === ".." || path.startsWith(`..${sep}`) || isAbsolute(path);
}

function readProfileFile(name, root) {
  // 名称已经过校验，统一按约定目录读取，不再维护第二份名称到文件的映射。
  const reference = `branding/profiles/${name}.json`;
  const path = join(root, reference);
  let source;
  try {
    const realPath = realpathSync(path);
    if (isOutside(realpathSync(root), realPath))
      throw new Error(`客户展示方案 ${name} 的文件不能通过链接指向项目外`);
    source = readFileSync(realPath, "utf8");
  } catch (error) {
    if (error.code === "ENOENT")
      throw new Error(`客户展示方案 ${name} 的配置文件不存在：${reference}`);
    throw error;
  }
  try {
    return JSON.parse(source);
  } catch {
    throw new Error(`客户展示方案 ${name} 的配置文件不是有效 JSON：${reference}`);
  }
}

function resolveBranding(plugins, root, selectedProfile) {
  const definitions = JSON.parse(readFileSync(join(root, "product-branding.json"), "utf8"));
  const frontends = readPluginFrontends(root);
  if (!definitions || typeof definitions !== "object" || Array.isArray(definitions))
    throw new Error("product-branding.json 格式无效");
  validateBranding(definitions.default, "default", { requireTitle: true });
  if (Object.hasOwn(definitions, "profiles"))
    throw new Error("展示方案放在 branding/profiles/<名称>.json，通过 ERP_BRANDING_PROFILE 选择");
  const selected = selectedProfile ?? definitions.selected_profile;
  if (selected !== undefined && selected !== null &&
    (typeof selected !== "string" || selected === "null" || !/^[a-z][a-z0-9_]*$/.test(selected)))
    throw new Error("ERP_BRANDING_PROFILE 或 selected_profile 必须是小写 snake_case 配置名称");
  for (const [key, value] of Object.entries(definitions)) {
    if (["default", "selected_profile"].includes(key)) continue;
    if (!Object.hasOwn(frontends, key)) throw new Error(`品牌覆盖引用未知插件：${key}`);
    validateBranding(value, key);
  }
  const active = [...new Set(plugins)].filter(key => key !== "default");
  // 外置文件只在选中时读取，公共部署无需准备未选客户的私有配置。
  const profile = selected ? readProfileFile(selected, root) : undefined;
  if (profile) validateProfile(profile, selected, frontends);
  const applicable = profile && active.includes(profile.plugin_key) ? profile : undefined;
  const candidates = active.filter(key => frontends[key]?.branding || definitions[key]);
  const key = applicable?.plugin_key ?? (candidates.length === 1 ? candidates[0] : undefined);
  const branding = mergeBranding({
    title: "综合管理系统", subtitle: "统一业务管理平台", english_name: "INTEGRATED MANAGEMENT SYSTEM",
    mark: "管", assistant_name: "业务助手", description: "统一业务入口，协同各项工作。",
    logo: "/logo.svg", sidebar_logo_style: "standard", header_logo: "", favicon: "/favicon.ico",
    miniapp_logo: "", miniapp_assistant_avatar: "",
  }, definitions.default, frontends[key]?.branding, definitions[key], applicable?.branding);
  // 客户图片失效时仍使用公共插件的图片，不再次落回客户覆盖值。
  branding.fallback_logo = frontends[key]?.branding?.logo || definitions.default.logo || "/logo.svg";
  branding.login = {
    school_name: branding.title, english_name: branding.english_name,
    welcome_title: "欢迎登录", subtitle: branding.subtitle, tagline: branding.description,
    logo: "", background: "", background_alt: "", ai_note: "按岗位查询信息，重要操作由本人确认。",
    help_lines: ["账号由管理员统一分配。", "忘记密码请联系管理员。"], steps: [],
    ...branding.login,
  };
  return { branding: Object.freeze(branding), profile: applicable ? selected : undefined, applicable };
}

/** 桌面覆盖仅用于当前套件，不向网页发布桌面资源。 */
export function getDesktopBranding(plugins, suite, root = repositoryRoot, selected = process.env.ERP_BRANDING_PROFILE) {
  const { branding, profile, applicable } = resolveBranding(plugins, root, selected);
  const desktop = applicable?.plugin_key === suite ? applicable.desktop : undefined;
  return { assistant_name: branding.assistant_name, ...(desktop ? { profile, desktop } : {}) };
}

/** 公共默认值与客户差异按字段合并；客户方案只对其绑定的部署插件生效。 */
export function getProductBranding(plugins, root = repositoryRoot) {
  return resolveBranding(plugins, root, process.env.ERP_BRANDING_PROFILE).branding;
}

export function getWebBranding(plugins, selected = process.env.ERP_BRANDING_PROFILE, root = repositoryRoot) {
  const { branding, profile } = resolveBranding(plugins, root, selected);
  const assets = new Map();
  if (!profile) return { branding, assets };

  const prefix = `/branding/${profile}/`;
  const webFields = brandAssetFields.filter(field => !field.startsWith("miniapp_"));
  const paths = [...webFields.map(field => branding[field]), branding.login.logo, branding.login.background];
  const profileRoot = join(root, "branding", "profiles");
  const directory = join(profileRoot, profile);
  for (const path of new Set(paths)) {
    if (!path?.startsWith(prefix)) continue;
    const name = path.slice(prefix.length);
    if (!/^[a-z0-9][a-z0-9_-]*\.(?:png|webp|jpe?g|ico)$/i.test(name))
      throw new Error(`品牌资源文件名无效：${path}`);
    const base = realpathSync(directory);
    const file = realpathSync(join(directory, name));
    if (isOutside(realpathSync(profileRoot), base) || isOutside(realpathSync(root), base) || isOutside(base, file))
      throw new Error(`品牌资源不能通过链接指向配置目录外：${path}`);
    assets.set(path.slice(1), readFileSync(file));
  }
  return { branding, assets };
}

/** 构建时只提取配置用到的图标，避免整套图标进入页面或运行时联网。 */
export function loginStepIcons(steps, collection) {
  return Object.fromEntries(steps.filter(step => step.icon).map(({ icon }) => {
    const data = collection.icons[icon.slice(3)];
    if (!data) throw new Error(`登录步骤图标不存在：${icon}`);
    return [icon, { width: collection.width, height: collection.height, ...data }];
  }));
}

/** HTML 初始标题与应用挂载后的标题同源，避免启动时闪现旧品牌。 */
export function productBrandingHtml(branding) {
  const escape = value => value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
  return {
    name: "product-branding-html",
    transformIndexHtml: {
      order: "post",
      handler: (html, context) => {
        const favicon = branding.favicon || "/favicon.ico";
        const href = /^https:\/\//.test(favicon) ? favicon :
          `${context?.base || "/"}${favicon.replace(/^\/+/, "")}`;
        return html.replace(/<title>[^<]*<\/title>/i, () => `<title>${escape(branding.title)}</title>`)
          .replace(/<link\b(?=[^>]*\brel=["']icon["'])[^>]*>/i,
            () => `<link rel="icon" href="${escape(href)}" />`);
      },
    },
  };
}
