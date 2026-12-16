<template>
  <router-link
    v-if="active && to"
    :aria-label="ariaLabel"
    :class="shellClasses"
    :style="shellStyle"
    :to="to"
  >
    <span aria-hidden="true" class="user-avatar-pulse" />
    <span aria-hidden="true" class="user-avatar-ring" />
    <m3e-avatar class="user-avatar-core">{{ initials }}</m3e-avatar>
  </router-link>

  <span v-else :class="shellClasses" :style="shellStyle">
    <span v-if="active" aria-hidden="true" class="user-avatar-pulse" />
    <span v-if="active" aria-hidden="true" class="user-avatar-ring" />
    <m3e-avatar class="user-avatar-core">{{ initials }}</m3e-avatar>
  </span>
</template>

<script setup lang="ts">
import type { RouteLocationRaw } from 'vue-router'
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    initials: string
    active?: boolean
    size?: string
    to?: RouteLocationRaw | null
    ariaLabel?: string
  }>(),
  {
    active: false,
    size: undefined,
    to: null,
    ariaLabel: undefined,
  },
)

const shellClasses = computed(() => ({
  'user-avatar-shell': true,
  'user-avatar-shell--active': props.active,
  'user-avatar-shell--link': Boolean(props.active && props.to),
}))

const shellStyle = computed(() =>
  props.size ? { '--user-avatar-size': props.size } : undefined,
)
</script>

<style scoped>
.user-avatar-shell {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--user-avatar-size, 2.5rem);
  height: var(--user-avatar-size, 2.5rem);
  border-radius: 50%;
  flex: none;
  color: inherit;
  text-decoration: none;
}

.user-avatar-core {
  position: relative;
  z-index: 1;
  --m3e-avatar-size: var(--user-avatar-size, 2.5rem);
  --m3e-avatar-color: var(--md-sys-color-primary-container);
  --m3e-avatar-label-color: var(--md-sys-color-on-primary-container);
  transition: transform var(--md-sys-motion-duration-short3) var(--md-sys-motion-easing-standard);
}

.user-avatar-shell--link:hover .user-avatar-core {
  transform: scale(1.03);
}

.user-avatar-shell--link:focus-visible {
  outline: 2px solid var(--md-sys-color-primary);
  outline-offset: 5px;
}

.user-avatar-ring,
.user-avatar-pulse {
  position: absolute;
  inset: -3px;
  border-radius: 50%;
  border: 2px solid var(--md-sys-color-primary);
  pointer-events: none;
}

.user-avatar-pulse {
  animation: user-avatar-pulse 2s ease-out infinite;
}

@keyframes user-avatar-pulse {
  0% {
    transform: scale(1);
    opacity: 0.75;
  }
  100% {
    transform: scale(1.32);
    opacity: 0;
  }
}

@media (prefers-reduced-motion: reduce) {
  .user-avatar-core {
    transition: none;
  }

  .user-avatar-shell--link:hover .user-avatar-core {
    transform: none;
  }

  .user-avatar-pulse {
    animation: none;
    opacity: 0;
  }
}
</style>
