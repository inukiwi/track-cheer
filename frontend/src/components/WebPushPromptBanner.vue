<template>
  <div
    v-if="pushPromptStore.showBanner"
    class="push-banner-container"
    role="region"
    aria-label="Enable push notifications"
  >
    <m3e-card class="push-banner-card" variant="elevated">
      <div slot="content" class="push-banner-content">
        <m3e-icon class="push-banner-icon" name="notifications_active" aria-hidden="true" />
        <div class="push-banner-text">
          <span class="push-banner-title">Enable notifications on this browser</span>
          <span class="push-banner-subtitle">{{ subtitle }}</span>
        </div>
        <div class="push-banner-actions">
          <m3e-button
            :disabled="pushPromptStore.enabling"
            variant="filled"
            @click="handleEnable"
          >
            {{ pushPromptStore.enabling ? 'Enabling…' : 'Enable' }}
          </m3e-button>
          <m3e-icon-button
            aria-label="Dismiss notification prompt"
            :disabled="pushPromptStore.enabling"
            @click="handleDismiss"
          >
            <m3e-icon name="close" />
          </m3e-icon-button>
        </div>
      </div>
    </m3e-card>
  </div>
</template>

<script setup lang="ts">
import { M3eSnackbar } from '@m3e/web/snackbar'
import { computed } from 'vue'
import { usePushPromptStore } from '@/stores/pushPrompt'

const pushPromptStore = usePushPromptStore()

const subtitle = computed(() => {
  const target = pushPromptStore.postSubscribeTarget
  if (!target) {
    return 'Get instant alerts here for athletes you follow.'
  }
  const scopeText =
    target.scope === 'practice'
      ? 'practice sessions go live'
      : 'races are about to start or go live'
  return `Get instant alerts when ${target.displayName}'s ${scopeText}.`
})

async function handleEnable(): Promise<void> {
  if (pushPromptStore.enabling) return
  try {
    await pushPromptStore.enableOnCurrentBrowser()
    M3eSnackbar.open('Push notifications enabled on this browser', { duration: 3500 })
  } catch (err) {
    M3eSnackbar.open(
      err instanceof Error ? err.message : 'Unable to enable push notificationson this browser',
      { duration: 4500 },
    )
  }
}

function handleDismiss(): void {
  if (pushPromptStore.enabling) return
  pushPromptStore.dismissPrompt()
}
</script>

<style scoped>
.push-banner-card {
  width: 100%;
}

.push-banner-content {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  flex-wrap: wrap;
}

.push-banner-icon {
  color: var(--md-sys-color-primary);
  flex: none;
}

.push-banner-text {
  display: flex;
  flex-direction: column;
  gap: 0.125rem;
  flex: 1 1 12rem;
  min-width: 0;
}

.push-banner-title {
  font-weight: 500;
  font-size: var(--md-sys-typescale-title-small-font-size);
}

.push-banner-subtitle {
  color: var(--md-sys-color-on-surface-variant);
  font-size: var(--md-sys-typescale-body-small-font-size);
}

.push-banner-actions {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
  flex: none;
  margin-inline-start: auto;
}
</style>
