<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { http, getHttpErrorMessage } from "@/utils/http";
import type { MesDrawingPreviewPage } from "../../../api/mes";
import DrawingView from "../quoting/components/DrawingView.vue";
import { request, type QuoteLine } from "./api";
const props = defineProps<{ line: QuoteLine; quoteId: string }>();
const files = computed(() =>
    (props.line.files || []).filter(
        (f) => f.kind === "pdf" || /\.(png|jpe?g)$/i.test(f.name),
    ),
);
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
    () => {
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
    <section class="cost-drawing" aria-label="图纸预览">
        <div class="cost-drawing-heading">
            <strong>图纸预览 · {{ line.drawing_no }}</strong>
            <el-button v-if="files.length" size="small" @click="fullscreen = true">全屏预览</el-button>
        </div>
        <p v-if="!files.length">暂无可预览的 PDF 或图片图纸</p>
        <template v-else>
            <el-select v-model="fileId" aria-label="选择图纸" style="width: 100%; margin: 8px 0"><el-option
                    v-for="file in files" :key="file.attachment_id" :value="file.attachment_id"
                    :label="file.name" /></el-select>
            <div v-if="error">
                {{ error }}
                <el-button link type="primary" @click="load">重试</el-button>
            </div>
            <div v-else v-loading="loading">
                <DrawingView v-if="image" :key="image" :page="{ number: 1 }" :image-url="image" direct-image />
                <template v-else-if="pages.length"><el-select v-if="pages.length > 1" v-model="page" aria-label="选择页码"
                        style="width: 130px"><el-option v-for="(p, i) in pages" :key="p.number" :value="i"
                            :label="'第 ' + p.number + ' 页'" /></el-select>
                    <DrawingView :key="page" :page="pages[page]"
                        :image-url="'/api/mes/quotations' + path + '/' + pages[page].number" />
                </template>
            </div>
        </template>
    </section>
    <el-dialog v-model="fullscreen" title="图纸全屏预览" fullscreen append-to-body destroy-on-close>
        <section class="cost-drawing fullscreen-drawing" aria-label="图纸预览">
            <strong>图纸预览 · {{ line.drawing_no }}</strong>
            <p v-if="!files.length">暂无可预览的 PDF 或图片图纸</p>
            <template v-else>
                <el-select v-model="fileId" aria-label="选择图纸" style="width: 100%; margin: 8px 0"><el-option
                        v-for="file in files" :key="file.attachment_id" :value="file.attachment_id"
                        :label="file.name" /></el-select>
                <div v-if="error">
                    {{ error }}
                    <el-button link type="primary" @click="load">重试</el-button>
                </div>
                <div v-else v-loading="loading">
                    <DrawingView v-if="image" :key="image" :page="{ number: 1 }" :image-url="image" direct-image />
                    <template v-else-if="pages.length"><el-select v-if="pages.length > 1" v-model="page"
                            aria-label="选择页码" style="width: 130px"><el-option v-for="(p, i) in pages" :key="p.number"
                                :value="i" :label="'第 ' + p.number + ' 页'" /></el-select>
                        <DrawingView :key="page" :page="pages[page]"
                            :image-url="'/api/mes/quotations' + path + '/' + pages[page].number" />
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
</style>
