import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import { parse, compileTemplate } from "@vue/compiler-sfc";
import ts from "typescript";
import * as vue from "vue";

const { descriptor } = parse(readFileSync(new URL("../../../knowledge/web/src/views/knowledge/components/KnowledgeLibrary.vue", import.meta.url), "utf8"));

test("整目录导入保留所选目录、空子目录和文件归属", async () => {
  const source = readFileSync(new URL("../../../knowledge/web/src/views/knowledge/components/folderImport.ts", import.meta.url), "utf8");
  const exports = {};
  runInNewContext(ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ESNext }
  }).outputText, { exports, File, window: {} });
  const directory = (name, children = []) => ({
    name, kind: "directory",
    async *values() { yield* children; }
  });
  const file = { kind: "file", getFile: async () => new File(["资料"], "手册.txt") };
  const image = { kind: "file", getFile: async () => new File(["图片"], "campus.JPEG") };
  const result = await exports.readFolderImport(directory("运营", [
    directory("空目录"), directory("培训", [directory("2026", [file, image])]),
  ]));
  assert.deepEqual([...result.directories], ["运营", "运营/空目录", "运营/培训", "运营/培训/2026"]);
  assert.equal(result.files[0].folderPath, "运营/培训/2026");
  assert.equal(result.files[0].file.name, "手册.txt");
  assert.equal(result.files[1].file.type, "image/jpeg");
  assert.equal(result.skipped, 0);
});

function setup({ failedId, cancel = false, props = {}, query = {}, requiresReview = false, publishError, beforeDelete, directoryBrowsing = false } = {}) {
  const rows = ["a", "b", "c"].map(id => ({ id, knowledge_base_name: id, can_manage: true }));
  const calls = [], alerts = [], errors = [], queries = [], versionCalls = [];
  const exports = {};
  const confirmations = [];
  const baseCalls = [];
  const folderCalls = [];
  runInNewContext(ts.transpileModule(`${descriptor.scriptSetup.content}\nexport { currentBase, selectedManagementBases, selectedBase, bases, loading, removeBase, managementQuery, filteredManagedBases, openBaseManagement, loadDocuments, resetList1, documentQuery, isBaseScoped, documentBases, writableBases, canCreateDocument, editDocument, saveDocument, editDialog, editorRequiresReview, versionDialog, engineBaseForm, editingBaseId, openCreateBase, saveEngineBase, authorizationDialog, openFolderCreate, openFileUpload, uploadBaseId, folderBaseId, selectedFolder, folderParentId, handleUploadDrop, scannedFolder, openDocumentMove, moveTarget, moveFolderTree, uploadKnowledgeFolder, browseFolder, documentRows, folderBreadcrumbs, libraryTree, selectTreeNode, canSelectRow, selectedRows, selectedDocuments, selectedFolders, clearFolders };`, {
    compilerOptions: { module: ts.ModuleKind.CommonJS }
  }).outputText, {
    exports, defineOptions() {}, defineProps: () => props, defineEmits: () => () => {},
    require: name => {
      if (name === "vue") return { ...vue, onMounted() {}, watch() {} };
      if (name === "vue-router") return { useRoute: () => ({ query }), useRouter: () => ({}) };
      if (name === "element-plus") return {
        ElMessage: { success() {}, error: message => errors.push(message) },
        ElMessageBox: {
          confirm: async (_message, _title, options) => {
            if (!options.beforeClose) {
              if (options.confirmButtonText === "清空") folderCalls.push(["confirm", _message]);
              if (cancel) throw new Error("cancel");
              return;
            }
            const instance = { confirmButtonLoading: false };
            const dialog = { instance, closed: false, options };
            confirmations.push(dialog);
            await options.beforeClose(cancel ? "cancel" : "confirm", instance, () => { dialog.closed = true; });
            assert.equal(dialog.closed, true);
            if (cancel) throw new Error("cancel");
          },
          alert: async message => { alerts.push(message); }
        }
      };
      if (name === "@/utils/auth") return { hasPerms: () => true };
      if (name === "@/utils/http") return { getHttpErrorMessage: error => error.message };
      if (name === "./folderImport") return {
        readFolderImport: async entry => ({ directories: [entry.name], files: [] }),
      };
      if (name === "@plugins/knowledge/web/src/api/knowledge") return {
        deleteBase: async id => {
          calls.push(id);
          await beforeDelete?.(id);
          if (id === failedId) throw new Error("审核中，不可删除");
          rows.splice(rows.findIndex(row => row.id === id), 1);
        },
        listBases: async () => ({ data: [...rows] }),
        listConnections: async () => ({ data: [] }),
        previewKnowledgeFolderDeletion: async (baseId, folderId) => {
          folderCalls.push(["preview", baseId, folderId]);
          return { data: { document_count: 2 } };
        },
        clearKnowledgeFolder: async (baseId, folderId, count) => {
          folderCalls.push(["clear", baseId, folderId, count]);
          return { data: { document_count: count } };
        },
        listKnowledgeRootFolders: async () => ({ data: directoryBrowsing
          ? ["a", "b"].map(baseId => ({
              id: `${baseId}-folder`, parent_id: null, folder_name: "测试",
              knowledge_base_id: baseId, knowledge_base_name: baseId,
              created_by_name: "管理员",
            }))
          : [] }),
        listKnowledgeFolders: async baseId => ({ data: [
          { id: `${baseId}-folder`, parent_id: null, folder_name: baseId },
          ...(directoryBrowsing ? [{ id: "empty", parent_id: `${baseId}-folder`, folder_name: "空目录", created_by_name: "目录创建人" }] : []),
        ] }),
        importKnowledgeFolder: async () => ({ data: {
          document_count: 0, folder_ids: { a: "a-folder" },
          submission_counts: { review: 0, approved: 0, draft: 0 }, submission_error: null,
        } }),
        getBaseModels: async () => ({ data: [] }),
        createEngineBase: async data => { baseCalls.push({ ...data }); return { data: { id: "a" } }; },
        saveBaseEditor: async (_id, data) => { baseCalls.push({ ...data }); return { data: { id: "a" } }; },
        getDocumentEditor: async () => ({ data: { document_name: "岗位工作.md", content: "修订正文" } }),
        getDocumentReadAccess: async () => ({ data: { requires_review: requiresReview } }),
        saveDocumentEditor: async () => { versionCalls.push("save"); return { data: { version_id: "saved-draft" } }; },
        listDocumentVersions: async () => ({ data: [{ id: "old" }, { id: "saved-draft", content_hash_snapshot: "saved-hash" }] }),
        submitDocumentVersion: async (version, choices) => {
          versionCalls.push({ id: version.id, hash: version.content_hash_snapshot, choices });
          if (publishError) throw new Error(publishError);
        },
        getKnowledgeDocument: async id => ({ data: { id, knowledge_base_id: "a" } }),
        listDocumentPage: async query => {
          queries.push(query);
          const items = directoryBrowsing && query.folder_id === "a-folder"
            ? [{ id: "inside", document_name: "直属文档" }]
            : [];
          return { data: { total: items.length, items } };
        }
      };
      return {};
    }
  });
  exports.bases.value = [...rows];
  exports.versionDialog.value = { open: async () => { versionCalls.push("open-versions"); } };
  return { ...exports, calls, alerts, errors, queries, versionCalls, confirmations, baseCalls, folderCalls };
}

test("全部文档页可直接建目录或上传，切换建目录的目标库时使用新库根目录", () => {
  const state = setup();
  state.bases.value[0].can_contribute = true;
  state.bases.value[1].can_contribute = true;
  assert.match(descriptor.template.content, /v-if="canCreateDocument"[^>]*@click="openFolderCreate"/);
  assert.match(descriptor.template.content, /v-if="canCreateDocument"[^>]*@click="openFileUpload"/);
  state.openFolderCreate();
  assert.equal(state.folderBaseId.value, "a");
  assert.equal(state.folderParentId.value, undefined);
  state.selectedBase.value = "b";
  state.selectedFolder.value = "child-b";
  state.openFileUpload();
  assert.equal(state.uploadBaseId.value, "b");
  state.openFolderCreate();
  assert.equal(state.folderBaseId.value, "b");
  assert.equal(state.folderParentId.value, "child-b");
  state.folderBaseId.value = "a";
  assert.equal(state.folderParentId.value, undefined);
});

test("同一上传区域识别文件夹，普通文件保留上传组件的处理", async () => {
  const state = setup();
  let intercepted = 0;
  const drop = isDirectory => ({
    dataTransfer: { items: [{ webkitGetAsEntry: () => ({ isDirectory, name: "运营" }) }] },
    preventDefault: () => intercepted++,
    stopPropagation: () => intercepted++,
  });
  await state.handleUploadDrop(drop(false));
  assert.equal(intercepted, 0);
  await state.handleUploadDrop(drop(true));
  assert.equal(intercepted, 2);
  assert.equal(state.scannedFolder.value.directories[0], "运营");
});

test("从全部文档直接移动单篇时，使用该文档所属库的目录", async () => {
  const state = setup();
  await state.openDocumentMove([{ id: "doc", knowledge_base_id: "b", can_contribute: true }]);
  assert.equal(state.moveTarget.value.baseId, "b");
  assert.deepEqual([...state.moveTarget.value.documentIds], ["doc"]);
  assert.equal(state.moveFolderTree.value[0].children[0].value, "b-folder");
  assert.equal(state.selectedBase.value, "");
});

test("导入后更新目录树和列表，点击目录只查询直属文档", async () => {
  const state = setup({ directoryBrowsing: true });
  state.uploadBaseId.value = "a";
  state.scannedFolder.value = { directories: ["a", "a/空目录"], files: [] };
  await state.uploadKnowledgeFolder();
  assert.equal(state.queries.at(-1).folder_id, "root");
  assert.deepEqual(Array.from(state.documentRows.value, row => row.id), ["a-folder"]);
  assert.equal(state.documentRows.value[0].is_folder, true);

  await state.browseFolder("a-folder");
  assert.equal(state.queries.at(-1).folder_id, "a-folder");
  assert.deepEqual(Array.from(state.documentRows.value, row => row.id), ["empty", "inside"]);
  assert.equal(state.documentRows.value[0].created_by_name, "目录创建人");
  const empty = state.libraryTree.value[0].children[0].children[0];
  await state.selectTreeNode(empty);
  assert.equal(state.queries.at(-1).folder_id, "empty");
  assert.deepEqual(Array.from(state.folderBreadcrumbs.value, row => row.folder_name), ["a", "空目录"]);
  assert.equal(state.documentRows.value.length, 0);
});

test("全部知识库直接显示顶层目录，同名目录进入各自知识库", async () => {
  const state = setup({ directoryBrowsing: true });
  await state.resetList1();
  assert.equal(state.queries.at(-1).knowledge_base_id, undefined);
  assert.equal(state.queries.at(-1).folder_id, "root");
  assert.deepEqual(Array.from(state.documentRows.value, row => row.knowledge_base_name), ["a", "b"]);
  assert.equal(state.documentRows.value[0].created_by_name, "管理员");
  const folder = state.documentRows.value[1];
  await state.browseFolder(folder.id, folder.knowledge_base_id);
  assert.equal(state.queries.at(-1).knowledge_base_id, "b");
  assert.equal(state.queries.at(-1).folder_id, "b-folder");
  await state.browseFolder("", "");
  assert.deepEqual(Array.from(state.documentRows.value, row => row.id), ["a-folder", "b-folder"]);
  await state.selectTreeNode(state.libraryTree.value[0]);
  assert.equal(state.queries.at(-1).knowledge_base_id, "a");
  assert.equal(state.queries.at(-1).folder_id, "root");
});

test("勾选文件夹按各自所属库预检，统一确认数量后清空", async () => {
  const state = setup({ directoryBrowsing: true });
  state.bases.value[0].can_manage = false;
  state.bases.value[0].can_contribute = true;
  state.bases.value[1].can_manage = false;
  await state.resetList1();
  const [first, second] = state.documentRows.value;
  assert.equal(state.canSelectRow(first), true);
  assert.equal(state.canSelectRow(second), false);
  state.bases.value[1].can_manage = true;
  state.selectedRows.value = [first, second, { id: "document", knowledge_base_id: "a", can_contribute: true }];
  assert.deepEqual(Array.from(state.selectedDocuments.value, row => row.id), ["document"]);
  await state.clearFolders(state.selectedFolders.value);
  assert.equal(state.folderCalls[2][0], "confirm");
  assert.match(state.folderCalls[2][1], /4 份文档/);
  assert.deepEqual(state.folderCalls.filter(call => call[0] !== "confirm"), [
    ["preview", "a", "a-folder"], ["preview", "b", "b-folder"],
    ["clear", "a", "a-folder", 2], ["clear", "b", "b-folder", 2],
  ]);
});

test("知识库默认不免审批，新建和编辑提交勾选值，重新新建恢复默认", async () => {
  const state = setup();
  state.authorizationDialog.value = { open: async () => {} };
  await state.openCreateBase();
  assert.equal(state.engineBaseForm.is_review_exempt, false);
  Object.assign(state.engineBaseForm, { connection_id: "connection", knowledge_base_name: "知识库",
    embedding_model_no: "emb", summary_model_no: "qa", is_review_exempt: true });
  await state.saveEngineBase();
  assert.equal(state.baseCalls[0].is_review_exempt, true);
  state.editingBaseId.value = "a";
  state.engineBaseForm.is_review_exempt = false;
  await state.saveEngineBase();
  assert.equal(state.baseCalls[1].is_review_exempt, false);
  await state.openCreateBase();
  assert.equal(state.engineBaseForm.is_review_exempt, false);
  assert.deepEqual(state.errors, []);
  assert.match(descriptor.template.content, /v-model="engineBaseForm.is_review_exempt"/);
  assert.match(descriptor.template.content, /v-model="baseForm.is_review_exempt"/);
});

test("编辑知识库时提交图片多模态开关和所选模型编号", async () => {
  const state = setup();
  state.editingBaseId.value = "a";
  Object.assign(state.engineBaseForm, { knowledge_base_name: "资料·设备维护", embedding_model_no: "emb",
    is_vision_enabled: true, vision_model_no: "weknora-model" });
  await state.saveEngineBase();
  assert.equal(state.baseCalls[0].is_vision_enabled, true);
  assert.equal(state.baseCalls[0].vision_model_no, "weknora-model");
  state.engineBaseForm.is_vision_enabled = false;
  await state.saveEngineBase();
  assert.equal(state.baseCalls[1].is_vision_enabled, false);
  assert.equal(state.baseCalls[1].vision_model_no, undefined);
  assert.deepEqual(state.errors, []);
});

test("岗位文档保存后提交刚保存的版本，普通库仍只保存草稿", async () => {
  for (const requiresReview of [false, true]) {
    const state = setup({ requiresReview });
    await state.editDocument({ id: "document", can_edit: true });
    assert.equal(state.editorRequiresReview.value, requiresReview);
    await state.saveDocument();
    const expected = requiresReview ? ["save", "open-versions"] : ["save", { id: "saved-draft", hash: "saved-hash", choices: {} }, "open-versions"];
    assert.equal(JSON.stringify(state.versionCalls), JSON.stringify(expected));
    assert.deepEqual(state.errors, []);
    assert.equal(state.editDialog.value, false);
  }
  assert.match(descriptor.template.content, /editorRequiresReview \? "保存" : "保存并发布"/);
});

test("发布失败说明草稿已保存，并打开版本窗口供重试", async () => {
  const state = setup({ publishError: "请先配置读取对象" });
  await state.editDocument({ id: "document", can_edit: true });
  await state.saveDocument();
  assert.deepEqual(state.errors, ["草稿已保存，后续提交未成功：请先配置读取对象"]);
  assert.equal(state.versionCalls.at(-1), "open-versions");
});

test("知识库表格仅单选可管理，多选仅可删除", () => {
  const state = setup();
  assert.equal(state.currentBase.value, undefined);
  state.selectedManagementBases.value = [state.bases.value[0]];
  assert.equal(state.currentBase.value.id, "a");
  state.selectedManagementBases.value = state.bases.value;
  assert.equal(state.currentBase.value, undefined);
  const template = descriptor.template.content;
  assert.match(template, /@selection-change="selectedManagementBases = \$event"/);
  assert.match(template, /:reserve-selection="true"/);
  for (const handler of ["openEditBase", "sync()", "reviewWorkflowDialog.open(currentBase)", "authorizationDialog.open({ base: currentBase })"]) {
    assert.ok(template.includes(`:disabled="loading || !currentBase" @click="${handler}"`));
  }
  assert.deepEqual(compileTemplate({ source: template, filename: "authorization.vue", id: "test" }).errors, []);
});

test("知识库名称搜索忽略首尾空格和大小写，保留选择且不显示无管理权限的库", () => {
  const state = setup();
  state.bases.value = [
    { id: "a", knowledge_base_name: "岗位·质检员 ABC", can_manage: true },
    { id: "b", knowledge_base_name: "岗位·厨师", can_manage: true },
    { id: "c", knowledge_base_name: "质检员私有库", can_manage: false }
  ];
  state.selectedManagementBases.value = [state.bases.value[1]];
  state.managementQuery.value = " 质检员 abc ";
  assert.deepEqual(Array.from(state.filteredManagedBases.value, row => row.id), ["a"]);
  assert.equal(state.selectedManagementBases.value[0].id, "b");
  state.managementQuery.value = "不存在";
  assert.equal(state.filteredManagedBases.value.length, 0);
  state.managementQuery.value = "";
  assert.equal(state.filteredManagedBases.value.length, 2);
  state.managementQuery.value = "厨师";
  state.openBaseManagement();
  assert.equal(state.managementQuery.value, "");
  assert.equal(state.selectedManagementBases.value.length, 0);
});

test("批量删除继续处理失败后的库，保留失败项并清除已删除筛选", async () => {
  const state = setup({ failedId: "b" });
  state.selectedManagementBases.value = [...state.bases.value];
  state.selectedBase.value = "a";
  await state.removeBase();
  assert.deepEqual(state.calls, ["a", "b", "c"]);
  assert.deepEqual(Array.from(state.selectedManagementBases.value, row => row.id), ["b"]);
  assert.deepEqual(Array.from(state.bases.value, row => row.id), ["b"]);
  assert.equal(state.selectedBase.value, "");
  assert.match(state.alerts[0], /成功删除 2 个，失败 1 个/);
  assert.match(state.alerts[0], /b：审核中，不可删除/);
  assert.deepEqual(state.errors, []);
  assert.equal(state.loading.value, false);
});

test("取消、空选择或忙碌时不删除，单选删除仍可用", async () => {
  const canceled = setup({ cancel: true });
  canceled.selectedManagementBases.value = canceled.bases.value;
  await canceled.removeBase();
  assert.deepEqual(canceled.calls, []);
  const state = setup();
  await state.removeBase();
  assert.deepEqual(state.calls, []);
  state.selectedManagementBases.value = [state.bases.value[0]];
  state.loading.value = true;
  await state.removeBase();
  assert.deepEqual(state.calls, []);
  state.loading.value = false;
  await state.removeBase();
  assert.deepEqual(state.calls, ["a"]);
  assert.equal(state.selectedManagementBases.value.length, 0);
});


test("嵌入列表只查询当前知识库，重置保留岗位库，未选库不查询全部文档", async () => {
  const state = setup({ props: { embedded: true, knowledgeBaseId: "position-base" } });
  assert.equal(state.selectedBase.value, "position-base");
  await state.loadDocuments();
  state.documentQuery.value = "职责";
  await state.resetList1();
  assert.equal(state.selectedBase.value, "position-base");
  assert.equal(state.documentQuery.value, "");
  assert.ok(state.queries.every(query => query.knowledge_base_id === "position-base"));
  const empty = setup({ props: { embedded: true } });
  await empty.loadDocuments();
  assert.equal(empty.queries.length, 0);
});


test("知识库文档通过知识管理加载文档列表", () => {
  const file = "authorization.vue";
  const source = readFileSync(new URL(`../../../knowledge/web/src/views/knowledge/${file}`, import.meta.url), "utf8");
  const { descriptor } = parse(source);
  assert.match(source, /import KnowledgeLibrary from/);
  assert.match(descriptor.template.content, /<KnowledgeLibrary/);
  assert.deepEqual(compileTemplate({ source: descriptor.template.content, filename: file, id: file }).errors, []);
});


test("从岗位知识进入固定当前库，重置及上传选项不包含其他库", async () => {
  const state = setup({ query: { knowledge_base_id: "a" } });
  assert.equal(state.isBaseScoped.value, true);
  assert.deepEqual(Array.from(state.documentBases.value, row => row.id), ["a"]);
  state.documentQuery.value = "职责";
  await state.resetList1();
  assert.equal(state.selectedBase.value, "a");
  assert.equal(state.queries.at(-1).knowledge_base_id, "a");
  assert.equal(setup().isBaseScoped.value, false);
  assert.doesNotMatch(descriptor.template.content, /<h3 v-else>知识库文档/);
});


test("只读库不提供新增或上传目标，混合授权只允许写入有贡献许可的库", () => {
  const state = setup();
  state.bases.value = [{ id: "read", can_contribute: false }];
  assert.equal(state.canCreateDocument.value, false);
  state.bases.value.push({ id: "write", can_contribute: true });
  assert.deepEqual(Array.from(state.writableBases.value, row => row.id), ["write"]);
  assert.equal(state.canCreateDocument.value, true);
  const source = readFileSync(new URL("../../../knowledge/web/src/views/knowledge/components/DocumentValidation.vue", import.meta.url), "utf8");
  const { descriptor: reader } = parse(source);
  assert.match(reader.scriptSetup.content, /defineExpose\(\{ open, openReader \}\)/);
  assert.deepEqual(compileTemplate({ source: reader.template.content, filename: "DocumentValidation.vue", id: "reader" }).errors, []);
});


test("删除期间确认框显示 loading，请求结束后才关闭", async () => {
  let finish;
  const pending = new Promise(resolve => { finish = resolve; });
  const state = setup({ beforeDelete: () => pending });
  state.selectedManagementBases.value = [state.bases.value[0]];
  const removing = state.removeBase();
  const dialog = state.confirmations[0];
  assert.equal(dialog.closed, false);
  assert.equal(dialog.instance.confirmButtonLoading, true);
  assert.equal(dialog.instance.confirmButtonText, "删除中…");
  assert.equal(dialog.instance.showCancelButton, false);
  assert.equal(dialog.options.showClose, false);
  assert.equal(dialog.options.closeOnClickModal, false);
  assert.equal(dialog.options.closeOnPressEscape, false);
  for (const action of ["confirm", "cancel", "close"]) {
    await dialog.options.beforeClose(action, dialog.instance, () => { dialog.closed = true; });
  }
  assert.equal(dialog.closed, false);
  assert.deepEqual(state.calls, ["a"]);
  finish();
  await removing;
  assert.equal(dialog.closed, true);
  assert.equal(dialog.instance.confirmButtonLoading, false);
  assert.equal(state.loading.value, false);
});
