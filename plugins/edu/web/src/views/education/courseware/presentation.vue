<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { message } from "@/utils/message";
import { getCoursewareDetail, type CoursewareItem } from "@plugins/edu/web/src/api/eduCourseware";

defineOptions({ name: "EduCoursewarePresentation" });

const productTitle = __PRODUCT_BRANDING__.title;

const route = useRoute();
const router = useRouter();
const stageRef = ref<HTMLElement>();
const slideIndex = ref(0);
const showOutline = ref(true);
const loading = ref(true);
const item = ref<CoursewareItem>();

const slides = computed(() => item.value?.slides || []);
const activeSlide = computed(() => slides.value[slideIndex.value]);

function previous() {
  if (!slides.value.length) return;
  slideIndex.value = Math.max(0, slideIndex.value - 1);
}

function next() {
  if (!slides.value.length) return;
  slideIndex.value = Math.min(slides.value.length - 1, slideIndex.value + 1);
}

function exitPresentation() {
  router.push("/education/courseware");
}

async function toggleFullscreen() {
  try {
    if (!document.fullscreenElement) await stageRef.value?.requestFullscreen();
    else await document.exitFullscreen();
  } catch {
    message("当前浏览器暂不支持全屏展示", { type: "warning" });
  }
}

function onKeydown(event: KeyboardEvent) {
  if (["ArrowRight", "PageDown", " "].includes(event.key)) {
    event.preventDefault();
    next();
  }
  if (["ArrowLeft", "PageUp"].includes(event.key)) {
    event.preventDefault();
    previous();
  }
  if (event.key.toLowerCase() === "f") toggleFullscreen();
  if (event.key === "Escape" && !document.fullscreenElement) exitPresentation();
}

onMounted(async () => {
  document.addEventListener("keydown", onKeydown);
  try {
    item.value = (await getCoursewareDetail(String(route.params.id))).data;
  } finally {
    loading.value = false;
  }
});
onBeforeUnmount(() => document.removeEventListener("keydown", onKeydown));
</script>

<template>
  <div ref="stageRef" class="presentation-page">
    <template v-if="item && activeSlide">
      <header class="presentation-header">
        <div class="header-title">
          <button type="button" title="退出授课" @click="exitPresentation">
            <IconifyIconOnline icon="ri:arrow-left-line" />
          </button>
          <div>
            <strong>{{ item.name }}</strong>
            <span
              >{{ item.courseName }} · {{ item.extension }} · 课件授课预览</span
            >
          </div>
        </div>
        <div class="header-actions">
          <button type="button" @click="showOutline = !showOutline">
            <IconifyIconOnline icon="ri:list-check-2" />
            {{ showOutline ? "收起目录" : "展开目录" }}
          </button>
          <button type="button" @click="toggleFullscreen">
            <IconifyIconOnline icon="ri:fullscreen-line" />
            全屏授课
          </button>
          <button type="button" class="exit-button" @click="exitPresentation">
            退出授课
          </button>
        </div>
      </header>

      <main
        class="presentation-body"
        :class="{ 'outline-hidden': !showOutline }"
      >
        <aside v-show="showOutline" class="slide-outline">
          <div class="outline-title">
            <span>课件目录</span><small>{{ slides.length }} 页演示</small>
          </div>
          <button
            v-for="(slide, index) in slides"
            :key="slide.title"
            type="button"
            class="outline-item"
            :class="{ active: index === slideIndex }"
            @click="slideIndex = index"
          >
            <span class="thumbnail-number">{{
              String(index + 1).padStart(2, "0")
            }}</span>
            <span class="thumbnail-copy"
              ><small>{{ slide.eyebrow }}</small
              ><strong>{{ slide.title }}</strong></span
            >
          </button>
        </aside>

        <section class="slide-workspace">
          <div
            class="slide-canvas"
            :class="'slide-canvas--' + (slideIndex % 3)"
          >
            <div class="slide-mark">{{ productTitle }}</div>
            <div class="slide-content">
              <span class="slide-eyebrow">{{ activeSlide.eyebrow }}</span>
              <h1>{{ activeSlide.title }}</h1>
              <p>{{ activeSlide.body }}</p>
              <div class="slide-points">
                <div v-for="(point, index) in activeSlide.points" :key="point">
                  <span>{{ index + 1 }}</span
                  ><strong>{{ point }}</strong>
                </div>
              </div>
            </div>
            <footer>
              <span>{{ item.uploaderName }} · {{ item.courseName }}</span
              ><span>{{ slideIndex + 1 }} / {{ slides.length }}</span>
            </footer>
            <div class="canvas-decoration canvas-decoration--one" />
            <div class="canvas-decoration canvas-decoration--two" />
          </div>

          <div class="presentation-controls">
            <button
              type="button"
              :disabled="slideIndex === 0"
              @click="previous"
            >
              <IconifyIconOnline icon="ri:arrow-left-line" /> 上一页
            </button>
            <div class="progress-track">
              <span
                :style="{
                  width: ((slideIndex + 1) / slides.length) * 100 + '%'
                }"
              />
            </div>
            <span class="page-number"
              >{{ slideIndex + 1 }} / {{ slides.length }}</span
            >
            <button
              type="button"
              :disabled="slideIndex === slides.length - 1"
              @click="next"
            >
              下一页 <IconifyIconOnline icon="ri:arrow-right-line" />
            </button>
          </div>
          <p class="keyboard-tip">可使用键盘 ← → 翻页，按 F 进入全屏</p>
        </section>
      </main>
    </template>

    <div v-else-if="!loading" class="missing-state">
      <IconifyIconOnline icon="ri:file-warning-line" />
      <h2>课件不存在或已被删除</h2>
      <p>请返回课件云盘重新选择需要授课的文件。</p>
      <el-button data-action="neutral" type="primary" @click="exitPresentation"
        >返回课件云盘</el-button
      >
    </div>
  </div>
</template>

<style scoped lang="scss">
.presentation-page {
  min-height: calc(100vh - 108px);
  overflow: hidden;
  color: #eef4ff;
  background: #0b1423;
  border-radius: 16px;
}

.presentation-page:fullscreen {
  min-height: 100vh;
  border-radius: 0;
}

.presentation-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 72px;
  padding: 0 22px;
  background: rgb(8 16 30 / 96%);
  border-bottom: 1px solid rgb(255 255 255 / 8%);
}

.header-title {
  display: flex;
  gap: 13px;
  align-items: center;
  min-width: 0;
}

.header-title > button {
  display: flex;
  flex: 0 0 38px;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  font-size: 18px;
  color: #dce8fa;
  cursor: pointer;
  background: rgb(255 255 255 / 7%);
  border: 0;
  border-radius: 10px;
}

.header-title > div {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.header-title strong {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.header-title span {
  margin-top: 4px;
  font-size: 12px;
  color: #8090a7;
}

.header-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}

.header-actions button {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  height: 36px;
  padding: 0 12px;
  color: #bdcbe0;
  cursor: pointer;
  background: rgb(255 255 255 / 6%);
  border: 1px solid rgb(255 255 255 / 8%);
  border-radius: 9px;
}

.header-actions .exit-button {
  color: #fff;
  background: #1769df;
  border-color: #1769df;
}

.presentation-body {
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr);
  height: calc(100vh - 180px);
  min-height: 570px;
}

.presentation-body.outline-hidden {
  grid-template-columns: minmax(0, 1fr);
}

.slide-outline {
  padding: 18px 14px;
  overflow-y: auto;
  background: #0e192a;
  border-right: 1px solid rgb(255 255 255 / 7%);
}

.outline-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 5px 13px;
}

.outline-title span {
  font-weight: 650;
}

.outline-title small {
  color: #708198;
}

.outline-item {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  width: 100%;
  padding: 11px;
  margin-bottom: 8px;
  color: #aab9cd;
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 10px;
}

.outline-item:hover {
  background: rgb(255 255 255 / 4%);
}

.outline-item.active {
  color: #fff;
  background: rgb(31 112 225 / 16%);
  border-color: rgb(62 139 248 / 45%);
}

.thumbnail-number {
  display: inline-flex;
  flex: 0 0 30px;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 24px;
  font-size: 10px;
  color: #6f829c;
  background: rgb(255 255 255 / 6%);
  border-radius: 6px;
}

.thumbnail-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.thumbnail-copy small {
  margin-bottom: 4px;
  font-size: 10px;
  color: #698098;
}

.thumbnail-copy strong {
  display: -webkit-box;
  overflow: hidden;
  -webkit-line-clamp: 2;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.45;
  -webkit-box-orient: vertical;
}

.slide-workspace {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-width: 0;
  padding: 24px 34px 17px;
  background: radial-gradient(circle at center, #1a2a42, #0c1625 68%);
}

.slide-canvas {
  position: relative;
  width: min(1080px, 100%);
  aspect-ratio: 16 / 9;
  overflow: hidden;
  color: #18304d;
  background: linear-gradient(135deg, #fff 0%, #f4f8ff 100%);
  border-radius: 5px;
  box-shadow: 0 30px 80px rgb(0 0 0 / 40%);
}

.slide-canvas--1 {
  background: linear-gradient(135deg, #fffdfa, #fff6e9);
}

.slide-canvas--2 {
  background: linear-gradient(135deg, #fbfffe, #eaf8f3);
}

.slide-content {
  position: relative;
  z-index: 2;
  display: flex;
  flex-direction: column;
  justify-content: center;
  width: 78%;
  height: 100%;
  padding: 7% 0 7% 8%;
}

.slide-eyebrow {
  font-size: clamp(12px, 1.1vw, 18px);
  font-weight: 700;
  color: #1769df;
  letter-spacing: 1.5px;
}

.slide-content h1 {
  max-width: 900px;
  margin: 2.2% 0;
  font-size: clamp(28px, 4vw, 62px);
  line-height: 1.2;
  color: #142a45;
}

.slide-content > p {
  max-width: 850px;
  margin: 0;
  font-size: clamp(13px, 1.45vw, 23px);
  line-height: 1.8;
  color: #5b6d83;
}

.slide-points {
  display: flex;
  gap: 2%;
  margin-top: 5%;
}

.slide-points > div {
  display: flex;
  flex: 1;
  gap: 9px;
  align-items: center;
  min-width: 0;
  padding: 2.2%;
  background: rgb(255 255 255 / 70%);
  border: 1px solid rgb(23 105 223 / 13%);
  border-radius: 12px;
  box-shadow: 0 8px 22px rgb(35 77 128 / 6%);
}

.slide-points span {
  display: inline-flex;
  flex: 0 0 26px;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  font-size: 11px;
  color: #fff;
  background: #1769df;
  border-radius: 8px;
}

.slide-points strong {
  font-size: clamp(10px, 1vw, 16px);
}

.slide-mark {
  position: absolute;
  top: 5%;
  right: 5%;
  z-index: 2;
  font-size: clamp(10px, 0.9vw, 14px);
  font-weight: 700;
  color: #8fa1b8;
  letter-spacing: 3px;
}

.slide-canvas footer {
  position: absolute;
  right: 5%;
  bottom: 4%;
  left: 8%;
  z-index: 2;
  display: flex;
  justify-content: space-between;
  font-size: clamp(9px, 0.85vw, 13px);
  color: #8291a3;
}

.canvas-decoration {
  position: absolute;
  border-radius: 50%;
}

.canvas-decoration--one {
  top: -34%;
  right: -12%;
  width: 46%;
  aspect-ratio: 1;
  background: rgb(38 122 235 / 8%);
}

.canvas-decoration--two {
  right: 12%;
  bottom: -30%;
  width: 34%;
  aspect-ratio: 1;
  border: 2px solid rgb(38 122 235 / 8%);
}

.presentation-controls {
  display: flex;
  gap: 16px;
  align-items: center;
  width: min(1080px, 100%);
  margin-top: 18px;
}

.presentation-controls button {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  height: 36px;
  padding: 0 13px;
  color: #dbe6f6;
  cursor: pointer;
  background: rgb(255 255 255 / 8%);
  border: 1px solid rgb(255 255 255 / 8%);
  border-radius: 9px;
}

.presentation-controls button:disabled {
  cursor: not-allowed;
  opacity: 0.35;
}

.progress-track {
  flex: 1;
  height: 4px;
  overflow: hidden;
  background: rgb(255 255 255 / 9%);
  border-radius: 999px;
}

.progress-track span {
  display: block;
  height: 100%;
  background: linear-gradient(90deg, #2d84f4, #65b9ff);
  border-radius: inherit;
  transition: width 0.25s ease;
}

.page-number {
  font-size: 12px;
  color: #8ea0b7;
}

.keyboard-tip {
  margin: 9px 0 0;
  font-size: 11px;
  color: #62748c;
}

.missing-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: calc(100vh - 108px);
}

.missing-state > svg {
  font-size: 64px;
  color: #6f829e;
}

.missing-state h2 {
  margin: 18px 0 8px;
}

.missing-state p {
  margin: 0 0 24px;
  color: #7c8da4;
}

@media (width <= 900px) {
  .presentation-body {
    grid-template-columns: 190px minmax(0, 1fr);
  }

  .header-actions button:not(.exit-button) {
    font-size: 0;
  }

  .header-actions button svg {
    font-size: 16px;
  }

  .slide-workspace {
    padding: 18px;
  }
}
</style>
