<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useUserStoreHook } from "@/store/modules/user";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import BankEvidence from "./BankEvidence.vue";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import { getHttpErrorMessage } from "@/utils/http";
import { useSampleApi, type BankPreview, type BankPending, type BankRow } from "@plugins/mini/web/src/api/mini";
import { useBusinessContext } from "@plugins/mini/web/src/api/miniContext";

const props = defineProps<{ purposes?: {org_id:string; purpose:string}[] }>();
const emit = defineEmits<{ posted: [] }>();
const { bank } = useSampleApi();
const user = useUserStoreHook();
const canUseLibrary = computed(() => ["mini:bank:archive", "knowledge:authorization:manage"].every(p => user.permissions.includes(p)));
const library = ref<Awaited<ReturnType<typeof bank.library>>["data"]>();
async function selectLibrary() {
  library.value = undefined;
  const result = await check(bank.library(org.value));
  if (!result.base_id) {
    await ElMessageBox.confirm("将在本组织的知识引擎中创建财务知识库，仅向拥有财务原件权限的管理人员开放。", "启用财务知识库", {confirmButtonText:"创建"});
    await check(bank.enableLibrary(org.value));
    ElMessage.success("财务知识库已创建，可通过知识库或智能体上传 XLSX");
    library.value = await check(bank.library(org.value));
  } else library.value = result;
}
const route = useRoute();
const router = useRouter();
const context = useBusinessContext();
const organizations = computed(() => context?.organizations.value ?? []);
const org = ref("");
const organization = computed(() => organizations.value.find(o => o.id === org.value)?.org_name);
const open = ref(false);
const loading = ref(false);
const failure = ref("");
const file = ref<HTMLInputElement>();
const list = ref<BankPending[]>([]);
const draft = ref<BankPreview>();
const newName = ref("");
const account = ref("");
const page = ref(1);
const filter = ref("all");
function suggest(query: string, done: (data: {value:string}[]) => void) {
  done((props.purposes || []).filter(p => p.org_id === org.value && p.purpose.includes(query)).map(p => ({value:p.purpose})));
}
const matches = ref<Record<number,string>>({});
const original = ref<Record<number,string>>({});
const rows = computed(() => draft.value?.items ?? []);
const fresh = computed(() => rows.value.filter(r => !r.duplicate));
const unresolved = computed(() => fresh.value.filter(r => !matches.value[r.row_no]).length);
const additions = computed(() => fresh.value.filter(r => matches.value[r.row_no] === "new").length);
const signature = (r: BankPreview["items"][number]) => JSON.stringify([r.category_code, r.purpose || null]);
const changes = computed(() => fresh.value.filter(r => signature(r) !== original.value[r.row_no])
  .map(({ row_no, category_code, purpose }) => ({ row_no, category_code, purpose: purpose || null })));
const visible = computed(() => rows.value.filter(r => filter.value === "all" ||
  (filter.value === "check" ? !r.duplicate && r.candidates.length > 0 :
    filter.value === "skip" ? r.duplicate : !r.duplicate)));
watch(filter, () => { page.value = 1; });
function money(v: string) {
  const [whole, cents = "00"] = v.split(".");
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + "." + cents;
}
async function run(work: () => Promise<void>) {
  if (loading.value) return;
  loading.value = true;
  failure.value = "";
  try { await work(); }
  catch (e) { if (e !== "cancel" && e !== "close") failure.value = getHttpErrorMessage(e, "操作失败，请刷新后再试"); }
  finally { loading.value = false; }
}
async function check<T>(request: Promise<{ code: number; message: string; data: T }>) {
  const result = await request;
  if (result.code !== 0) throw new Error(result.message);
  return result.data;
}
async function pending() {
  library.value = undefined;
  list.value = [];
  if (org.value) list.value = await check(bank.pending(org.value));
}
function start() {
  open.value = true;
  draft.value = undefined;
  org.value = context?.operationOrg.value || (organizations.value.length === 1 ? organizations.value[0].id : "");
  void run(pending);
}
async function show(id: string, target?: string) {
  if (!/^[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}$/i.test(id)) throw new Error("草案编号无效");
  const d = await check(bank.preview(id, target));
  draft.value = d;
  org.value = d.org_id;
  account.value = d.account_id || (d.accounts.length ? "" : "new");
  newName.value = "银行账户 " + d.account;
  matches.value = Object.fromEntries(d.items.map(r => [r.row_no, r.candidates.length ? "" : "new"]));
  original.value = Object.fromEntries(d.items.map(r => [r.row_no, signature(r)]));
  filter.value = "all";
  page.value = 1;
}
watch(() => route.query.bank_draft_id, id => {
  if (typeof id !== "string" || (route.name !== "MiniCash" && route.path !== "/mini/cash")) return;
  if (loading.value) return;
  draft.value = undefined;
  open.value = true;
  void run(() => show(id));
}, { immediate: true });
function closed() {
  if (route.query.bank_draft_id) {
    const query = { ...route.query };
    delete query.bank_draft_id;
    void router.replace({ query });
  }
  draft.value = undefined;
}
function upload() {
  const blob = file.value?.files?.[0];
  if (!blob || !org.value) return;
  file.value.value = "";
  void run(async () => {
    if (!/\.xlsx$/i.test(blob.name) || !blob.size || blob.size > 2097152) throw new Error("请选择 2 MiB 以内的 XLSX 文件");
    const data = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(",")[1]);
      reader.onerror = () => reject(new Error("文件读取失败"));
      reader.readAsDataURL(blob);
    });
    const result = await check(bank.upload(org.value, data, blob.name));
    await show(result.id);
  });
}
function selectAccount(id: string) {
  const d = draft.value!;
  void run(async () => {
    if (changes.value.length) {
      await ElMessageBox.confirm("切换账户前将保存用途并重新匹配已有流水。", "切换资金账户");
      await check(bank.revise(d.id, d.revision, changes.value));
    }
    await show(d.id, id === "new" ? undefined : id);
    if (id === "new" && !draft.value?.bound) account.value = "new";
  });
}
function save() {
  const d = draft.value!;
  void run(async () => {
    const selected = account.value;
    const name = newName.value;
    const previous = matches.value;
    await check(bank.revise(d.id, d.revision, changes.value));
    await show(d.id, d.account_id || undefined);
    if (selected === "new" && !draft.value?.bound) {
      account.value = selected;
      newName.value = name;
    }
    for (const row of fresh.value) {
      const choice = previous[row.row_no];
      if (row.candidates.some(c => c.id === choice)) matches.value[row.row_no] = choice;
    }
    ElMessage.success("用途已保存");
  });
}
function discard() {
  const d = draft.value!;
  void run(async () => {
    await ElMessageBox.confirm("放弃当前草案？不会修改资金流水。", "放弃导入");
    await check(bank.discard(d.id, d.revision));
    draft.value = undefined;
    await pending();
  });
}
function post() {
  const d = draft.value!;
  if (!organization.value || !account.value || unresolved.value || d.warnings.length ||
      (account.value === "new" && !newName.value.trim())) return;
  const name = d.accounts.find(a => a.id === account.value)?.name ?? newName.value.trim();
  void run(async () => {
    await ElMessageBox.confirm("向「" + organization.value + "」的「" + name + "」登记 " + additions.value +
      " 笔，关联 " + (fresh.value.length - additions.value) + " 笔，跳过 " + (rows.value.length - fresh.value.length) +
      " 笔。请确认用途和账户无误。", "确认银行流水", { confirmButtonText: "确认登记", type: "warning" });
    const result = await check(bank.apply(d.id, {
      revision: d.revision, preview: d.preview, account_id: d.account_id, confirmed: true,
      ...d.account_id ? {} : { account_name: name },
      choices: fresh.value.map(r => ({ row_no: r.row_no, category_code: r.category_code, ...(r.purpose !== undefined ? {purpose:r.purpose || null} : {}), match: matches.value[r.row_no] })),
    }));
    ElMessage.success("新增 " + result.created + " 笔，关联 " + result.matched + " 笔，跳过 " + result.skipped + " 笔");
    if (result.checkpoint_conflict) ElMessage.warning("当日已有不同余额，已保留原记录，请到余额核对页检查");
    open.value = false;
    emit("posted");
  });
}
</script>

<template>
  <ActionButton intent="import" @click="start">银行对账</ActionButton>
  <el-dialog v-model="open" append-to-body :width="draft ? 'min(1240px,96vw)' : 'min(600px,94vw)'"
    :close-on-click-modal="false" :show-close="!loading" :close-on-press-escape="!loading"
    title="银行流水对账" @closed="closed">
    <div v-loading="loading">
      <el-alert v-if="failure" type="error" :title="failure" :closable="false" />
      <template v-if="!draft">
        <el-form inline>
          <el-form-item label="所属组织">
            <el-select v-model="org" style="width:210px" @change="run(pending)">
              <el-option v-for="o in organizations" :key="o.id" :value="o.id" :label="o.org_name" />
            </el-select>
          </el-form-item>
          <input ref="file" hidden type="file" accept=".xlsx" @change="upload" />
          <ActionButton intent="import" :disabled="!org" @click="file?.click()">选择银行原表</ActionButton>
          <el-button v-if="canUseLibrary" :disabled="!org" @click="run(selectLibrary)">从财务知识库选择</el-button>
        </el-form>
        <el-table v-if="library" :data="library.items" max-height="230" empty-text="财务知识库暂无 XLSX，请先上传原表">
          <el-table-column prop="name" label="财务知识库原件" />
          <el-table-column prop="version" label="版本" width="72" />
          <el-table-column width="105"><template #default="{row}">
            <el-button link type="primary" @click="run(async () => show((await check(bank.fromLibrary(org, row.version_id))).id))">生成草案</el-button>
          </template></el-table-column>
        </el-table>
        <p>支持企业网银历史明细 XLSX，单账户、最多 1000 笔、2 MiB。通过文件服务暂存原件，确认登记后归档，放弃草案会清除暂存原件。</p>
        <h4>我的待确认草案</h4>
        <el-table :data="list" empty-text="暂无待确认草案" max-height="340">
          <el-table-column prop="account" label="银行账号" width="120" />
          <el-table-column label="上传时间"><template #default="{row}">{{ new Date(row.created_at).toLocaleString() }}</template></el-table-column>
          <el-table-column width="86"><template #default="{row}"><el-button link type="primary" @click="run(() => show(row.id))">核对</el-button></template></el-table-column>
        </el-table>
      </template>
      <template v-else>
        <div class="summary">
          <strong>{{ organization }} · {{ draft.account }} · V{{ draft.revision }}</strong>
          <span>{{ rows[0]?.occurred_at.slice(0,10) }} 至 {{ rows[rows.length-1]?.occurred_at.slice(0,10) }}</span>
          <span>收入 ¥{{ money(draft.income) }}　支出 ¥{{ money(draft.expense) }}</span>
          <span>期初 ¥{{ money(draft.opening) }}　末笔余额 ¥{{ money(draft.closing) }}</span>
        </div>
        <div class="summary">
          <el-select :model-value="account" :disabled="draft.bound" placeholder="选择已有银行账户或新建" style="width:240px" @change="selectAccount">
            <el-option v-for="a in draft.accounts" :key="a.id" :value="a.id" :label="a.name" />
            <el-option v-if="!draft.bound" value="new" label="新建银行账户" />
          </el-select>
          <el-input v-if="account === 'new'" v-model="newName" maxlength="128" placeholder="账户名称" style="width:200px" />
          <span v-if="account === 'new'">采用推算期初余额</span>
          <el-button @click="run(() => show(draft!.id, draft!.account_id || undefined))">重新核对</el-button>
        </div>
        <el-alert v-for="msg in draft.warnings" :key="msg" type="error" :closable="false" :title="msg" />
        <div class="summary">
          <el-radio-group v-model="filter">
            <el-radio-button value="all">全部 {{ rows.length }}</el-radio-button>
            <el-radio-button value="fresh">未导入 {{ fresh.length }}</el-radio-button>
            <el-radio-button value="check">同额候选</el-radio-button>
            <el-radio-button value="skip">已导入 {{ rows.length - fresh.length }}</el-radio-button>
          </el-radio-group>
          <span>同日同向同额 {{ unresolved }} 笔待选择。关联已有流水将沿用原用途。经营用途选填，留空不影响入账和统计。</span>
        </div>
        <el-table :data="visible.slice((page-1)*20,page*20)" row-key="row_no" max-height="44vh" empty-text="无匹配记录">
          <el-table-column prop="row_no" label="原行" width="62" />
          <el-table-column prop="occurred_at" label="交易时间" width="166" />
          <el-table-column label="收支（元）" width="120" align="right"><template #default="{row}">{{ money(row.amount) }}</template></el-table-column>
          <el-table-column label="余额（元）" width="124" align="right"><template #default="{row}">{{ money(row.balance) }}</template></el-table-column>
          <el-table-column prop="counterparty" label="对方" min-width="110" />
          <el-table-column prop="bank_summary" label="银行摘要" min-width="125" show-overflow-tooltip />
          <el-table-column prop="bank_purpose" label="银行用途" min-width="125" show-overflow-tooltip />
          <el-table-column label="凭据" width="92">
            <template #default="{row}"><BankEvidence :bank="row as BankRow" /></template>
          </el-table-column>
          <el-table-column label="经营用途（可改）" min-width="156">
            <template #default="{row}">
              <span v-if="row.duplicate">—</span>
              <span v-else-if="matches[row.row_no] && matches[row.row_no] !== 'new'">沿用原流水</span>
              <el-autocomplete v-else v-model="row.purpose" :fetch-suggestions="suggest" maxlength="64" clearable placeholder="选填" />
            </template>
          </el-table-column>
          <el-table-column label="登记方式" min-width="200">
            <template #default="{row}">
              <span v-if="row.duplicate">跳过</span>
              <el-select v-else-if="row.candidates.length" v-model="matches[row.row_no]" placeholder="请选择匹配方式">
                <el-option value="new" label="另记一笔" />
                <el-option v-for="c in row.candidates" :key="c.id" :value="c.id" :label="'关联 ' + (c.purpose || c.summary || '已有流水') + ' · ' + c.id.slice(-6)" />
              </el-select>
              <span v-else>新增</span>
            </template>
          </el-table-column>
        </el-table>
        <ListPagination :current-page="page" :page-size="20" :total="visible.length" @update:current-page="page = $event" />
        <div class="erp-form-actions">
          <el-button @click="discard">放弃草案</el-button>
          <el-button @click="open = false">关闭</el-button>
          <el-button :disabled="!changes.length" @click="save">保存用途</el-button>
          <el-button type="primary" :disabled="!organization || !account || (account === 'new' && !newName.trim()) || unresolved > 0 || !!draft.warnings.length" @click="post">
            确认登记 {{ additions }} 笔
          </el-button>
        </div>
      </template>
    </div>
  </el-dialog>
</template>

<style scoped>
.summary { display:flex; flex-wrap:wrap; align-items:center; gap:16px; margin-bottom:16px; }
p { color:var(--el-text-color-secondary); margin:0 0 20px; }
h4 { margin:16px 0; }
:deep(.erp-list-pagination) { margin-top:20px; }
</style>
