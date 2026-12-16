<template>
  <span :id="anchorId" class="env-tooltip-host" :class="{ 'env-tooltip-host--block': block }">
    <slot />
  </span>
  <m3e-tooltip v-if="locked" :for="anchorId" :position="position">
    {{ message || `Overridden by ${envVar} environment variable` }}
  </m3e-tooltip>
</template>

<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    envVar: string
    locked: boolean
    block?: boolean
    position?: 'above' | 'below' | 'before' | 'after'
    message?: string
    id?: string
  }>(),
  {
    block: true,
    position: 'above',
    message: undefined,
    id: undefined,
  },
)

const anchorId = computed(() => props.id || `env-tip-${props.envVar.toLowerCase()}`)
</script>

<style scoped>
.env-tooltip-host {
  display: inline-flex;
}

.env-tooltip-host--block {
  display: block;
  width: 100%;
}

.env-tooltip-host--block :deep(m3e-form-field) {
  width: 100%;
}

m3e-tooltip {
  --m3e-tooltip-max-width: 18rem;
}
</style>
