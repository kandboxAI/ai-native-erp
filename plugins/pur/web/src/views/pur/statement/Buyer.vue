<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import ListPagination from "@/components/ListPagination/index.vue";
import ActionButton from "@/components/ActionButton/index.vue";
import {
  statementOptions,
  listBuyers,
  listSellers,
  saveProfiles,
  type SellerProfile,
  type Party,
  saveBuyer,
  type StatementOptions,
  type BuyerProfile,
} from "@plugins/pur/web/src/api/pur";
import ProfileDialog from "./ProfileDialog.vue";
import { fields, emptyParty, openTemplate } from "./party";
defineOptions({ name: "PurBuyer" });
const manage = hasPerms("pur:order:manage");
const options = ref<StatementOptions>(),
  org = ref(""),
  keyword = ref(""),
  state = ref(""),
  buyers = ref<BuyerProfile[]>([]),
  sellers = ref<SellerProfile[]>([]),
  tab = ref("buyer"),
  rows = computed(() => (tab.value === "buyer" ? buyers.value : sellers.value)),
  page = ref(1),
  size = ref(10);
const profileOpen = ref(false),
  existing = ref<SellerProfile>(),
  imported = ref<{ buyer?: Party; seller?: Party }>();
const supplierNo = (id: string) =>
  options.value?.suppliers.find((s) => s.id === id)?.supplier_no || "";
const search = ref(""),
  filter = ref("");
const loading = ref(false),
  busy = ref(false),
  visible = ref(false),
  source = ref<HTMLInputElement>();
const fresh = (): BuyerProfile => ({
  id: "",
  party: emptyParty(""),
  is_active: true,
  is_default: false,
});
const draft = ref(fresh());
const filtered = computed(() =>
  rows.value.filter(
    (r) =>
      (!filter.value ||
        filter.value === (r.is_active ? "active" : "inactive")) &&
      [
        r.party.name,
        r.party.tax_no,
        r.party.contact,
        supplierNo((r as SellerProfile).supplier_id),
      ].some((x) => x.toLowerCase().includes(search.value)),
  ),
);
const shown = computed(() =>
  filtered.value.slice((page.value - 1) * size.value, page.value * size.value),
);
const defaultName = computed(
  () => buyers.value.find((x) => x.is_default)?.party.name,
);
const fail = (e: unknown) =>
  ElMessage.error(getHttpErrorMessage(e, "对账抬头操作失败"));
let seq = 0;
async function query() {
  const token = ++seq;
  search.value = keyword.value.trim().toLowerCase();
  filter.value = state.value;
  page.value = 1;
  if (!org.value) return;
  loading.value = true;
  try {
    const [left, right] = await Promise.all([
      listSellers(org.value),
      listBuyers(org.value),
    ]);
    if (token === seq) {
      sellers.value = left;
      buyers.value = right;
    }
  } catch (e) {
    if (token === seq) {
      buyers.value = [];
      sellers.value = [];
      fail(e);
    }
  } finally {
    if (token === seq) loading.value = false;
  }
}
function reset() {
  keyword.value = "";
  state.value = "";
  buyers.value = [];
  sellers.value = [];
  return query();
}
onMounted(async () => {
  try {
    options.value = await statementOptions();
    const orgs = options.value.orgs;
    org.value =
      orgs.find((o) => o.id === options.value?.org_id)?.id ?? orgs[0]?.id ?? "";
    await query();
  } catch (e) {
    fail(e);
  }
});
function edit(row?: BuyerProfile) {
  if (tab.value === "seller") {
    existing.value = row as SellerProfile | undefined;
    imported.value = undefined;
    profileOpen.value = true;
    return;
  }
  draft.value = row
    ? { ...row, party: { ...row.party } }
    : { ...fresh(), is_default: rows.value.length === 0 };
  visible.value = true;
}
async function upload() {
  const file = source.value?.files?.[0];
  if (!file) return;
  source.value!.value = "";
  busy.value = true;
  try {
    const read = await openTemplate(await file.arrayBuffer());
    const buyer = read("J"),
      seller = read("D");
    if (!buyer && !seller) throw Error("模板中未找到供货商或购货商名称");
    existing.value = undefined;
    imported.value = { buyer, seller };
    profileOpen.value = true;
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      ElMessage.error(e instanceof Error ? e.message : "模板读取失败");
  } finally {
    busy.value = false;
  }
}
async function saved(left: boolean) {
  if (!left) tab.value = "buyer";
  else if (!imported.value?.buyer) tab.value = "seller";
  profileOpen.value = false;
  await reset();
}
async function save(row: BuyerProfile) {
  if (busy.value || !org.value) return;
  if (!row.party.name.trim()) return ElMessage.warning("请填写购货商名称");
  busy.value = true;
  try {
    if (
      row.is_default &&
      defaultName.value &&
      !rows.value.some((r) => r.id === row.id && r.is_default)
    )
      await ElMessageBox.confirm(
        "将替换当前默认购货商「" + defaultName.value + "」，确认继续？",
        "设置默认购货商",
      );
    if (tab.value === "seller")
      await saveProfiles(org.value, row as SellerProfile);
    else
      await saveBuyer({ ...row, id: row.id || undefined, org_id: org.value });
    visible.value = false;
    ElMessage.success("对账抬头已保存");
    await reset();
  } catch (e) {
    if (e !== "cancel" && e !== "close") fail(e);
  } finally {
    busy.value = false;
  }
}
async function toggle(row: BuyerProfile) {
  if (row.is_active) {
    try {
      await ElMessageBox.confirm(
        "停用后新对账单无法选择「" +
          row.party.name +
          "」。" +
          (row.is_default ? "同时将取消默认设置。" : "") +
          "历史对账单不受影响。",
        "停用抬头",
      );
    } catch {
      return;
    }
  }
  await save({ ...row, is_active: !row.is_active, is_default: false });
}
</script>
<template>
  <div>
    <el-card shadow="never">
      <template #header>
        <div class="heading">
          <strong>对账抬头管理</strong>
          <div v-if="manage">
            <input
              ref="source"
              type="file"
              hidden
              accept=".xls,.xlsx"
              @change="upload"
            />
            <ActionButton
              intent="import"
              :disabled="busy || loading || !org"
              @click="source?.click()"
              >导入客户模板</ActionButton
            >
            <ActionButton
              intent="create"
              :disabled="busy || loading || !org"
              @click="edit()"
              >新增抬头</ActionButton
            >
          </div>
        </div>
      </template>
      <el-tabs v-model="tab" @tab-change="reset"
        ><el-tab-pane label="购货商抬头" name="buyer" /><el-tab-pane
          label="供货商抬头"
          name="seller"
      /></el-tabs>
      <el-form inline class="erp-query-form" @submit.prevent="query">
        <el-form-item label="购货组织"
          ><el-select
            v-model="org"
            :disabled="busy || visible"
            style="width: 210px"
            @change="reset"
            ><el-option
              v-for="o in options?.orgs"
              :key="o.id"
              :value="o.id"
              :label="o.org_name" /></el-select
        ></el-form-item>
        <el-form-item
          ><el-input
            v-model="keyword"
            clearable
            :placeholder="
              tab === 'buyer'
                ? '购货商、税号或联系人'
                : '供货商、编号、税号或联系人'
            "
            style="width: 230px"
        /></el-form-item>
        <el-form-item
          ><el-select
            v-model="state"
            clearable
            placeholder="全部状态"
            style="width: 135px"
            ><el-option label="启用" value="active" /><el-option
              label="停用"
              value="inactive" /></el-select
        ></el-form-item>
        <el-form-item
          ><el-button type="primary" native-type="submit" :disabled="busy"
            >查询</el-button
          ><el-button :disabled="busy" @click="reset"
            >重置</el-button
          ></el-form-item
        >
      </el-form>
      <el-table
        v-loading="loading"
        :data="shown"
        row-key="id"
        :empty-text="
          !org
            ? '暂无可用购货组织'
            : rows.length
              ? '没有符合条件的抬头'
              : '暂无对账抬头'
        "
      >
        <el-table-column v-if="tab === 'seller'" label="供应商编号" width="125"
          ><template #default="{ row }">{{
            supplierNo(row.supplier_id) || "—"
          }}</template></el-table-column
        >
        <el-table-column
          :label="tab === 'buyer' ? '购货商' : '供货商'"
          min-width="245"
          ><template #default="{ row }"
            >{{ row.party.name }}
            <el-tag v-if="row.is_default" size="small">默认</el-tag></template
          ></el-table-column
        >
        <el-table-column label="税号" prop="party.tax_no" min-width="180" />
        <el-table-column label="联系人" prop="party.contact" width="105" />
        <el-table-column label="电话" prop="party.phone" min-width="135" />
        <el-table-column
          label="开户行"
          prop="party.bank"
          min-width="170"
          show-overflow-tooltip
        />
        <el-table-column label="状态" width="85"
          ><template #default="{ row }"
            ><el-tag :type="row.is_active ? 'success' : 'info'">{{
              row.is_active ? "启用" : "停用"
            }}</el-tag></template
          ></el-table-column
        >
        <el-table-column label="操作" fixed="right" :width="manage ? 210 : 85"
          ><template #default="{ row }">
            <el-button
              link
              type="primary"
              :disabled="busy"
              @click="edit(row as BuyerProfile)"
              >{{ manage ? "编辑" : "查看" }}</el-button
            >
            <template v-if="manage">
              <el-button
                v-if="tab === 'buyer' && row.is_active && !row.is_default"
                link
                type="success"
                :disabled="busy"
                @click="save({ ...(row as BuyerProfile), is_default: true })"
                >设为默认</el-button
              >
              <el-button
                link
                :type="row.is_active ? 'danger' : 'success'"
                :disabled="busy"
                @click="toggle(row as BuyerProfile)"
                >{{ row.is_active ? "停用" : "启用" }}</el-button
              >
            </template></template
          ></el-table-column
        >
      </el-table>
      <ListPagination
        v-model:current-page="page"
        v-model:page-size="size"
        :total="filtered.length"
      />
    </el-card>
    <ProfileDialog
      v-if="profileOpen"
      :org="org"
      :manage="manage"
      :sellers="sellers"
      :buyers="buyers"
      :suppliers="options?.suppliers || []"
      :existing="existing"
      :imported="imported"
      @close="profileOpen = false"
      @saved="saved"
    />
    <el-dialog
      v-model="visible"
      :title="!manage ? '查看抬头' : draft.id ? '编辑抬头' : '新增抬头'"
      width="min(610px,96vw)"
      destroy-on-close
      :close-on-click-modal="false"
      :show-close="!busy"
      :close-on-press-escape="!busy"
    >
      <el-form label-width="100px" :disabled="busy || !manage" @submit.prevent>
        <el-form-item
          v-for="[key, label] in fields"
          :key="key"
          :required="key === 'name'"
          :label="key === 'name' ? '购货商名称' : label"
          ><el-input v-model="draft.party[key]" maxlength="256" clearable
        /></el-form-item>
        <el-form-item label="启用"
          ><el-switch
            v-model="draft.is_active"
            @change="
              (v) => {
                if (!v) draft.is_default = false;
              }
            "
        /></el-form-item>
        <el-form-item label="默认购货商"
          ><el-switch
            v-model="draft.is_default"
            :disabled="!draft.is_active"
          /><span class="hint">生成对账单时自动选中</span></el-form-item
        >
      </el-form>
      <div class="erp-form-actions">
        <el-button :disabled="busy" @click="visible = false">{{
          manage ? "取消" : "关闭"
        }}</el-button
        ><el-button
          v-if="manage"
          type="primary"
          :loading="busy"
          @click="save(draft)"
          >保存</el-button
        >
      </div>
    </el-dialog>
  </div>
</template>
<style scoped>
.heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}
.hint {
  margin-left: 12px;
  color: var(--el-text-color-secondary);
}
</style>
