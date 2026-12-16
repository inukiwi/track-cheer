<template>
  <svg
    class="brand-mark"
    xmlns="http://www.w3.org/2000/svg"
    viewBox="0 0 512 512"
    fill="none"
    :width="size"
    :height="size"
    :aria-hidden="decorative ? 'true' : undefined"
    :role="decorative ? undefined : 'img'"
    :aria-label="decorative ? undefined : 'Track & Cheer'"
  >
    <template v-if="variant === 'color'">
      <defs>
        <linearGradient :id="bgId" x1="48" y1="32" x2="464" y2="480" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#3B794C" />
          <stop offset="52%" stop-color="#326941" />
          <stop offset="100%" stop-color="#244E30" />
        </linearGradient>
        <linearGradient
          :id="highlightId"
          x1="16"
          y1="16"
          x2="256"
          y2="256"
          gradientUnits="userSpaceOnUse"
        >
          <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.10" />
          <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0" />
        </linearGradient>
      </defs>

      <rect x="16" y="16" width="480" height="480" rx="112" :fill="`url(#${bgId})`" />
      <rect x="16" y="16" width="480" height="480" rx="112" :fill="`url(#${highlightId})`" />

      <g transform="translate(264 256) rotate(-18) translate(-250 -248)">
        <g fill="#FFFFFF">
          <path
            d="M 108 232 Q 108 214 126 214 L 266 160 Q 286 153 286 174 L 286 314 Q 286 335 266 328 L 126 274 Q 108 274 108 256 Z"
          />
          <path d="M 150 274 L 184 286 L 166 346 A 17 17 0 0 1 134 336 Z" />
        </g>

        <path
          d="M 322 206 A 54 54 0 0 1 322 282"
          stroke="#D4F7DC"
          stroke-width="24"
          stroke-linecap="round"
        />
        <path
          d="M 354 176 A 96 96 0 0 1 354 312"
          stroke="#9CE3AD"
          stroke-width="24"
          stroke-linecap="round"
        />
      </g>
    </template>

    <g v-else transform="translate(266 256) scale(1.22) rotate(-18) translate(-250 -248)">
      <g fill="currentColor">
        <path
          d="M 108 232 Q 108 214 126 214 L 266 160 Q 286 153 286 174 L 286 314 Q 286 335 266 328 L 126 274 Q 108 274 108 256 Z"
        />
        <path d="M 150 274 L 184 286 L 166 346 A 17 17 0 0 1 134 336 Z" />
      </g>

      <path
        d="M 322 206 A 54 54 0 0 1 322 282"
        stroke="currentColor"
        stroke-width="24"
        stroke-linecap="round"
      />
      <path
        d="M 354 176 A 96 96 0 0 1 354 312"
        stroke="currentColor"
        stroke-width="24"
        stroke-linecap="round"
      />
    </g>
  </svg>
</template>

<script setup lang="ts">
import { useId } from 'vue'

withDefaults(
  defineProps<{
    size?: number | string
    variant?: 'color' | 'monochrome'
    decorative?: boolean
  }>(),
  {
    size: 28,
    variant: 'color',
    decorative: true,
  },
)

const instanceId = useId()
const bgId = `brand-mark-bg-${instanceId}`
const highlightId = `brand-mark-hl-${instanceId}`
</script>

<style scoped>
.brand-mark {
  display: block;
  flex-shrink: 0;
}
</style>
