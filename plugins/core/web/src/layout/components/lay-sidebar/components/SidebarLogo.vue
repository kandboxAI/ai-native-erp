<script setup lang="ts">
import { computed } from "vue";
import { getTopMenu } from "@/router/utils";
import { useNav } from "@/layout/hooks/useNav";
import { brandingAssetUrl } from "@/utils/branding";

defineProps({
  collapse: Boolean
});

const { title, getLogo, onLogoError } = useNav();
const logo = computed(getLogo);
const branding = __PRODUCT_BRANDING__;
const isWordmark = computed(
  () =>
    branding.sidebar_logo_style === "wordmark" &&
    logo.value === brandingAssetUrl(branding.logo)
);
</script>

<template>
  <div
    class="sidebar-logo-container"
    :class="{ collapses: collapse, 'has-wordmark': isWordmark }"
  >
    <transition name="sidebarLogoFade">
      <router-link
        v-if="collapse"
        key="collapse"
        :title="title"
        class="sidebar-logo-link"
        :to="getTopMenu()?.path ?? '/'"
      >
        <span class="sidebar-logo-mark">
          <img :src="logo" alt="" @error="onLogoError" />
        </span>
        <span class="sidebar-title">{{ title }}</span>
      </router-link>
      <router-link
        v-else
        key="expand"
        :title="title"
        class="sidebar-logo-link"
        :to="getTopMenu()?.path ?? '/'"
      >
        <span class="sidebar-logo-mark">
          <img :src="logo" alt="" @error="onLogoError" />
        </span>
        <span class="sidebar-title">{{ title }}</span>
      </router-link>
    </transition>
  </div>
</template>

<style lang="scss" scoped>
.sidebar-logo-container {
  position: relative;
  width: 100%;
  height: 48px;
  overflow: hidden;

  .sidebar-logo-link {
    display: flex;
    flex-wrap: nowrap;
    align-items: center;
    height: 100%;
    padding-left: 10px;

    img {
      display: inline-block;
      height: 32px;
    }

    .sidebar-title {
      display: inline-block;
      height: 32px;
      margin: 2px 0 0 12px;
      overflow: hidden;
      text-overflow: ellipsis;
      font-size: 18px;
      font-weight: 600;
      line-height: 32px;
      color: var(--pure-theme-sub-menu-active-text);
      white-space: nowrap;
    }
  }

  &.has-wordmark {
    .sidebar-logo-link {
      padding-inline: 6px;
    }

    .sidebar-logo-mark {
      position: relative;
      flex: 0 0 52px;
      height: 28px;
      overflow: hidden;

      img {
        position: absolute;
        top: 50%;
        left: 50%;
        width: 60px;
        max-width: none;
        height: 60px;
        object-fit: contain;
        transform: translate(-47%, -53%);
      }
    }

    .sidebar-title {
      margin-inline-start: 6px;
      font-size: 17px;
    }

    &.collapses .sidebar-logo-link {
      justify-content: center;
      padding-inline: 0;
    }

    &.collapses .sidebar-title {
      position: absolute;
      width: 1px;
      height: 1px;
      padding: 0;
      margin: -1px;
      clip-path: inset(50%);
    }
  }
}
</style>
