<script setup lang="ts">
import { getTopMenu } from "@/router/utils";
import { useNav } from "@/layout/hooks/useNav";

import BrandLogo from "@/assets/brand/logo.svg?component";

defineProps({
  collapse: Boolean
});

const { title } = useNav();
</script>

<template>
  <div class="sidebar-logo-container" :class="{ collapses: collapse }">
    <router-link
      :title="title"
      class="sidebar-logo-link"
      :to="getTopMenu()?.path ?? '/'"
    >
      <BrandLogo class="sidebar-logo-icon" />
      <span class="sidebar-title">{{ title }}</span>
    </router-link>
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
    padding-left: 11px;

    .sidebar-logo-icon {
      flex-shrink: 0;
      width: 32px;
      height: 32px;
    }

    .sidebar-title {
      display: inline-block;
      height: 32px;
      margin-left: 10px;
      overflow: hidden;
      text-overflow: ellipsis;
      font-size: 18px;
      font-weight: 600;
      line-height: 32px;
      color: var(--pure-theme-sub-menu-active-text);
      white-space: nowrap;
    }
  }

  &.collapses {
    .sidebar-logo-link {
      .sidebar-title {
        display: none;
      }
    }
  }
}
</style>
