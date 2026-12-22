import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { test } from "node:test";
import { operation, operationPayload } from "../src/views/mes/work-orders/operationDefinitions.ts";

const require = createRequire(new URL("../../../core/web/package.json", import.meta.url));
const vue = require("vue");
const { renderToString } = require("vue/server-renderer");
const { parse, compileScript } = require("vue/compiler-sfc");
const ts = require("typescript");
const source = readFileSync(new URL("../src/views/mes/components/CuttingMaterial.vue", import.meta.url), "utf8");
const script = compileScript(parse(source).descriptor, { id: "cutting-material", inlineTemplate: true });
const { outputText } = ts.transpileModule(script.content, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
});

async function field(row, getMesProductOptions) {
  const exports = {};
  new Function("exports", "require", outputText)(exports, name => {
    if (name === "vue") return vue;
    if (name === "@plugins/mes/web/src/api/mes") return { getMesProductOptions };
    throw Error(name);
  });
  let input;
  const app = vue.createSSRApp(exports.default, {
    modelValue: row.purchase_material, defaultMaterial: "6061", disabled: false,
    productId: "product", "onUpdate:modelValue": value => { row.purchase_material = value; },
  });
  app.component("ElAutocomplete", {
    inheritAttrs: false,
    props: ["modelValue", "fetchSuggestions"],
    setup(props, { attrs }) { input = { ...props, ...attrs }; return () => null; },
  });
  await renderToString(app);
  return input;
}

test("下料材料沿用货品材料，按编号搜索去重，选用名称或手填均不建档", async () => {
  const row = { ...operation(1), operation_name: "下料", purchase_kind_key: "semi", purchase_specification: "10×20" };
  const input = await field(row, async keyword => keyword === "R1" ? [
    { value: "product", item_name: "成品" },
    { value: "1", item_name: "7075" }, { value: "2", item_name: "7075" },
  ] : []);
  assert.equal(input.modelValue, "6061");
  let suggestions;
  await input.fetchSuggestions(" R1 ", items => { suggestions = items; });
  assert.deepEqual(suggestions, [{ value: "7075" }]);
  input["onUpdate:modelValue"](suggestions[0].value);
  assert.equal(operationPayload([row])[0].purchase_material, "7075");
  await input.fetchSuggestions("新材料", items => { suggestions = items; });
  assert.deepEqual(suggestions, []);
  input["onUpdate:modelValue"](" 新材料 ");
  const [saved] = operationPayload([row]);
  assert.equal(saved.purchase_material, "新材料");
  assert.equal(saved.purchase_specification, "10×20");
  assert.equal(saved.new_item, undefined);
  input.onClear();
  assert.equal(row.purchase_material, null);
});
