import type { AppConfig } from '@/types/auth'
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { handleResponse } from '@/services/api'

export const useConfigStore = defineStore('config', () => {
  const config = ref<AppConfig | null>(null)
  let configPromise: Promise<AppConfig> | null = null

  const registrationEnabled = computed<boolean | null>(
    () => config.value?.allow_registration ?? null,
  )
  const emailEnabled = computed<boolean | null>(() => config.value?.email_enabled ?? null)
  const requireEmailVerification = computed<boolean | null>(
    () => config.value?.require_email_verification ?? null,
  )
  const webpushEnabled = computed<boolean | null>(() => config.value?.webpush_enabled ?? null)
  const vapidPublicKey = computed<string | null>(() => config.value?.vapid_public_key ?? null)
  const preraceNotificationMinutes = computed<number>(
    () => config.value?.prerace_notification_minutes ?? 15,
  )
  const practiceRetentionHours = computed<number>(
    () => config.value?.practice_retention_hours ?? 24,
  )

  async function loadConfig(force = false): Promise<AppConfig> {
    if (!force && config.value !== null) {
      return config.value
    }
    if (configPromise) {
      return configPromise
    }

    configPromise = (async () => {
      try {
        const response = await fetch('/api/config')
        const data = await handleResponse<AppConfig>(response)
        config.value = data
        return data
      } finally {
        configPromise = null
      }
    })()

    return configPromise
  }

  return {
    config,
    registrationEnabled,
    emailEnabled,
    requireEmailVerification,
    webpushEnabled,
    vapidPublicKey,
    preraceNotificationMinutes,
    practiceRetentionHours,
    loadConfig,
  }
})
