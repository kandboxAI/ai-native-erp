<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { http, getHttpErrorMessage } from "@/utils/http";
import type { MesDrawingPreviewPage } from "../../../api/mes";
import DrawingView from "../quoting/components/DrawingView.vue";
import { canPreviewDrawing, request, type QuoteLine } from "./api";
const props = defineProps<{ line: QuoteLine; quoteId: string; detached?: boolean }>();
const files = computed(() => (props.line.files || []).filter(canPreviewDrawing));
const fileId = ref("");
const pages = ref<MesDrawingPreviewPage[]>([]);
const page = ref(0);
const path = ref("");
const image = ref("");
const loading = ref(false);
const error = ref("");
const fullscreen = ref(false);
let sequence = 0;
watch(
    () => [props.line.id, props.quoteId, files.value] as const,
    ([lineId, quoteId], previous) => {
        // 保存当前货品会替换附件数组，仍在查看的图纸和页码应保留。
        if (previous?.[0] === lineId && previous?.[1] === quoteId &&
            files.value.some(f => f.attachment_id === fileId.value)) return;
        fileId.value =
            files.value.find((f) => f.role_key === "drawing")?.attachment_id ||
            files.value[0]?.attachment_id ||
            "";
    },
    { immediate: true },
);
async function load() {
    const current = ++sequence;
    pages.value = [];
    image.value = "";
    path.value = "";
    page.value = 0;
    error.value = "";
    const file = files.value.find((f) => f.attachment_id === fileId.value);
    if (!file) {
        loading.value = false;
        return;
    }
    if (!props.quoteId || !props.line.id) {
        loading.value = false;
        error.value = "请先保存报价后预览图纸";
        return;
    }
    loading.value = true;
    try {
        if (file.kind === "pdf") {
            const p =
                "/" +
                props.quoteId +
                "/lines/" +
                props.line.id +
                "/files/" +
                file.attachment_id +
                "/preview";
            const result = await request<{ pages: MesDrawingPreviewPage[] }>(p);
            if (current !== sequence) return;
            if (!result.pages.length) throw Error("没有可预览的页面");
            path.value = p;
            pages.value = result.pages;
        } else {
            const result = await http.request<{ data: { url: string } }>(
                "get",
                "/api/files/" + file.attachment_id + "/url",
            );
            if (current !== sequence) return;
            image.value = result.data.url;
        }
    } catch (e) {
        if (current === sequence)
            error.value = getHttpErrorMessage(e, "图纸读取失败");
    } finally {
        if (current === sequence) loading.value = false;
    }
}
watch(() => [props.line.id, props.quoteId, fileId.value] as const, load, {
    immediate: true,
});
</script>
<template>
    <section class="cost-drawing" :class="{ detached }" aria-label="图纸预览">
        <div class="cost-drawing-heading">
            <strong>图纸预览 · {{ line.drawing_no }}</strong>
            <slot v-if="detached" name="actions" />
            <el-button v-else-if="files.length" size="small" @click="fullscreen = true">全屏预览</el-button>
        </div>
        <p v-if="!files.length">暂无可预览的 PDF 或图片图纸</p>
        <template v-else>
            <select v-if="detached" v-model="fileId" aria-label="选择图纸">
                <option v-for="file in files" :key="file.attachment_id" :value="file.attachment_id">
                    {{ file.name }}
                </option>
            </select>
            <el-select v-else v-model="fileId" aria-label="选择图纸" style="width: 100%; margin: 8px 0"
                ><el-option
                    v-for="file in files"
                    :key="file.attachment_id"
                    :value="file.attachment_id"
                    :label="file.name"
            /></el-select>
            <div v-if="error">
                {{ error }}
                <el-button link type="primary" @click="load">重试</el-button>
            </div>
            <div v-else class="viewer" v-loading="loading">
                <DrawingView
                    v-if="image"
                    :key="image"
                    :page="{ number: 1 }"
                    :image-url="image"
                    direct-image
                />
                <template v-else-if="pages.length">
                    <select v-if="detached && pages.length > 1" v-model="page" aria-label="选择页码">
                        <option v-for="(p, i) in pages" :key="p.number" :value="i">
                            第 {{ p.number }} 页
                        </option>
                    </select>
                    <el-select
                        v-else-if="pages.length > 1"
                        v-model="page"
                        aria-label="选择页码"
                        style="width: 130px"
                        ><el-option
                            v-for="(p, i) in pages"
                            :key="p.number"
                            :value="i"
                            :label="'第 ' + p.number + ' 页'"
                    /></el-select>
                    <DrawingView
                        :key="page"
                        :page="pages[page]"
                        :image-url="'/api/mes/quotations' + path + '/' + pages[page].number"
                    />
                </template>
            </div>
        </template>
    </section>
    <el-dialog
        v-if="!detached"
        v-model="fullscreen"
        title="图纸全屏预览"
        fullscreen
        append-to-body
        destroy-on-close
    >
        <section class="cost-drawing fullscreen-drawing" aria-label="图纸预览">
            <strong>图纸预览 · {{ line.drawing_no }}</strong>
            <p v-if="!files.length">暂无可预览的 PDF 或图片图纸</p>
            <template v-else>
                <el-select v-model="fileId" aria-label="选择图纸" style="width: 100%; margin: 8px 0"
                    ><el-option
                        v-for="file in files"
                        :key="file.attachment_id"
                        :value="file.attachment_id"
                        :label="file.name"
                /></el-select>
                <div v-if="error">
                    {{ error }}
                    <el-button link type="primary" @click="load">重试</el-button>
                </div>
                <div v-else v-loading="loading">
                    <DrawingView
                        v-if="image"
                        :key="image"
                        :page="{ number: 1 }"
                        :image-url="image"
                        direct-image
                    />
                    <template v-else-if="pages.length"
                        ><el-select
                            v-if="pages.length > 1"
                            v-model="page"
                            aria-label="选择页码"
                            style="width: 130px"
                            ><el-option
                                v-for="(p, i) in pages"
                                :key="p.number"
                                :value="i"
                                :label="'第 ' + p.number + ' 页'"
                        /></el-select>
                        <DrawingView
                            :key="page"
                            :page="pages[page]"
                            :image-url="'/api/mes/quotations' + path + '/' + pages[page].number"
                        />
                    </template>
                </div>
            </template>
        </section>
    </el-dialog>
</template>
<style scoped>
.cost-drawing {
    min-width: 0;
}

.cost-drawing-heading {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px 12px;
}

.cost-drawing-heading strong {
    overflow-wrap: anywhere;
}

.fullscreen-drawing :deep(.drawing-scroll) {
    height: max(200px, calc(100vh - 240px));
}

.detached {
    height: 100%;
    display: flex;
    flex-direction: column;
    gap: 8px;
}
.detached .cost-drawing-heading strong {
    margin-right: auto;
}
.detached select {
    align-self: flex-start;
    max-width: 100%;
    padding: 6px 10px;
    border: 1px solid var(--el-border-color);
    border-radius: 4px;
    color: inherit;
    background: var(--el-bg-color);
}
.detached .viewer,
.detached :deep(.drawing-view) {
    display: flex;
    flex-direction: column;
    min-height: 0;
    flex: 1;
}
.detached :deep(.drawing-scroll) {
    flex: 1;
    min-height: 180px;
    height: auto;
}
</style>
