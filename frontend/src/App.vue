<template>
  <router-view v-slot="{ Component, route }">
    <component :is="resolveLayout(route.meta.layout)" v-if="Component">
      <component :is="Component" />
    </component>
  </router-view>
</template>

<script setup lang="ts">
import type { Component as VueComponent } from 'vue'
import type { LayoutName } from '@/router'
import EmptyLayout from '@/layouts/EmptyLayout.vue'
import MainLayout from '@/layouts/MainLayout.vue'

const layouts: Record<LayoutName, VueComponent> = {
  main: MainLayout,
  empty: EmptyLayout,
}

function resolveLayout(layout?: LayoutName): VueComponent {
  return layouts[layout ?? 'main']
}
</script>
