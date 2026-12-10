<script setup lang="ts">
import { reactive, ref, watch } from "vue";
import { ElMessage } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import {
  listDictionaryEntries,
  createDictionaryItem,
  updateDictionaryItem,
  type SystemDictionaryRow,
} from "@/api/systemDictionary";
import { useBasicDataStoreHook } from "@/store/modules/basicData";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
const open = defineModel<boolean>();
const emit = defineEmits(["saved"]);
const rows = ref<SystemDictionaryRow[]>([]),
  total = ref(0),
  page = ref(1),
  keyword = ref(""),
  busy = ref(false),
  editing = ref(false),
  saving = ref(false),
  dictId = ref("");
const form = reactive({
  id: "",
  item_code: "",
  item_name: "",
  sort_no: 10,
  is_active: true,
  remark: "",
});
async function load() {
  busy.value = true;
  try {
    const result = await listDictionaryEntries({
      dict_code: "edu_room_type",
      keyword: keyword.value || undefined,
      page: page.value,
      page_size: 10,
    });
    rows.value = result.data.items;
    total.value = result.data.total;
    if (rows.value.length) dictId.value = rows.value[0].dict_id;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error));
  } finally {
    busy.value = false;
  }
}
watch(
  open,
  (value) => {
    if (value) {
      page.value = 1;
      keyword.value = "";
      void load();
    }
  },
  { immediate: true },
);
function edit(row?: SystemDictionaryRow) {
  Object.assign(
    form,
    row
      ? { ...row, sort_no: row.sort_no ?? 10, remark: row.remark || "" }
      : {
          id: "",
          item_code: "",
          item_name: "",
          sort_no: 10,
          is_active: true,
          remark: "",
        },
  );
  editing.value = true;
}
async function save() {
  if (!form.item_name.trim()) return void ElMessage.warning("请填写类型名称");
  saving.value = true;
  try {
    const data = {
      item_name: form.item_name.trim(),
      sort_no: form.sort_no,
      is_active: form.is_active,
      remark: form.remark || null,
    };
    if (form.id) await updateDictionaryItem(form.id, data);
    else
      await createDictionaryItem({
        ...data,
        dict_id: dictId.value,
        item_code: `room_${Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("")}`,
      });
    useBasicDataStoreHook().invalidateDictOptions("edu_room_type");
    ElMessage.success("场地类型已保存");
    editing.value = false;
    emit("saved");
    await load();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error));
  } finally {
    saving.value = false;
  }
}
</script>
<template>
  <el-dialog
    v-model="open"
    title="场地类型管理"
    width="min(820px,94vw)"
    append-to-body
  >
    <div v-loading="busy" class="erp-list-panel">
      <el-form
        inline
        class="erp-query-form"
        @submit.prevent="
          page = 1;
          load();
        "
      >
        <el-form-item label="类型名称"
          ><el-input v-model="keyword" clearable placeholder="搜索场地类型"
        /></el-form-item>
        <el-form-item
          ><el-button type="primary" native-type="submit"
            >查询</el-button
          ></el-form-item
        >
      </el-form>
      <div class="room-type-toolbar">
        <ActionButton
          v-if="hasPerms('dictionary_item:create')"
          intent="create"
          :disabled="!dictId"
          @click="edit()"
          >新增类型</ActionButton
        >
      </div>
      <el-table :data="rows">
        <el-table-column prop="item_name" label="类型名称" min-width="130" />
        <el-table-column label="状态" width="85"
          ><template #default="{ row }"
            ><el-tag :type="row.is_active ? 'success' : 'info'">{{
              row.is_active ? "启用" : "停用"
            }}</el-tag></template
          ></el-table-column
        >
        <el-table-column prop="sort_no" label="排序" width="75" />
        <el-table-column
          prop="remark"
          label="备注"
          min-width="180"
          show-overflow-tooltip
        />
        <el-table-column
          v-if="hasPerms('dictionary_item:update')"
          label="操作"
          width="80"
          ><template #default="{ row }"
            ><el-button
              link
              type="primary"
              @click="edit(row as SystemDictionaryRow)"
              >修改</el-button
            ></template
          ></el-table-column
        >
      </el-table>
      <ListPagination
        v-model:current-page="page"
        :page-size="10"
        layout="total, prev, pager, next"
        :total="total"
        @current-change="load"
      />
    </div>
    <template #footer
      ><div class="erp-form-actions">
        <el-button @click="open = false">关闭</el-button>
      </div></template
    >
  </el-dialog>
  <el-dialog
    v-model="editing"
    :title="form.id ? '修改场地类型' : '新增场地类型'"
    width="min(500px,94vw)"
    append-to-body
  >
    <el-form label-position="top">
      <el-form-item label="类型名称" required
        ><el-input
          v-model="form.item_name"
          maxlength="64"
          placeholder="如：舞蹈室"
      /></el-form-item>
      <div class="room-type-fields">
        <el-form-item label="排序"
          ><el-input-number
            v-model="form.sort_no"
            :min="0"
            :precision="0" /></el-form-item
        ><el-form-item label="启用"
          ><el-switch v-model="form.is_active"
        /></el-form-item>
      </div>
      <el-form-item label="备注"
        ><el-input
          v-model="form.remark"
          type="textarea"
          :rows="2"
          maxlength="500"
      /></el-form-item>
    </el-form>
    <template #footer
      ><div class="erp-form-actions">
        <el-button @click="editing = false">取消</el-button
        ><el-button type="primary" :loading="saving" @click="save"
          >保存</el-button
        >
      </div></template
    >
  </el-dialog>
</template>
<style scoped>
.room-type-toolbar {
  margin-bottom: 20px;
}
.room-type-fields {
  display: flex;
  gap: 32px;
}
</style>
