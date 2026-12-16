<template>
  <section class="admin-page">
    <div class="section-header">
      <m3e-heading level="1" size="small" variant="headline">Admin</m3e-heading>
    </div>

    <div v-if="loading" class="state-center">
      <m3e-loading-indicator />
    </div>

    <m3e-card v-else-if="errorMessage" variant="outlined">
      <div slot="content" class="state-card">
        <p class="state-message">{{ errorMessage }}</p>
        <m3e-button variant="tonal" @click="loadSettings">Retry</m3e-button>
      </div>
    </m3e-card>

    <template v-else-if="adminSettings">
      <m3e-tabs variant="primary" @change="handleTabChange">
        <m3e-tab selected for="admin-general">
          <m3e-icon slot="icon" name="tune" />
          General
        </m3e-tab>
        <m3e-tab for="admin-email">
          <m3e-icon slot="icon" name="mail" />
          Email
        </m3e-tab>
        <m3e-tab for="admin-webpush">
          <m3e-icon slot="icon" name="notifications_active" />
          Web Push
        </m3e-tab>
        <m3e-tab for="admin-limits">
          <m3e-icon slot="icon" name="speed" />
          Limits
        </m3e-tab>
        <m3e-tab for="admin-users">
          <m3e-icon slot="icon" name="group" />
          Users
        </m3e-tab>

        <m3e-tab-panel id="admin-general">
          <AdminGeneralTab
            :env-overrides="adminSettings.env_overrides"
            :settings="adminSettings.general"
            @reset="openResetDialog"
            @updated="handleSettingsUpdated"
          />
        </m3e-tab-panel>

        <m3e-tab-panel id="admin-email">
          <AdminEmailTab
            :env-overrides="adminSettings.env_overrides"
            :settings="adminSettings.email"
            @reset="openResetDialog"
            @updated="handleSettingsUpdated"
          />
        </m3e-tab-panel>

        <m3e-tab-panel id="admin-webpush">
          <AdminWebPushTab
            :env-overrides="adminSettings.env_overrides"
            :push-subscription-count="adminSettings.push_subscription_count"
            :settings="adminSettings.webpush"
            @reset="openResetDialog"
            @updated="handleSettingsUpdated"
          />
        </m3e-tab-panel>

        <m3e-tab-panel id="admin-limits">
          <AdminLimitsTab
            :env-overrides="adminSettings.env_overrides"
            :settings="adminSettings.limits"
            @reset="openResetDialog"
            @updated="handleSettingsUpdated"
          />
        </m3e-tab-panel>

        <m3e-tab-panel id="admin-users">
          <AdminUsersTab ref="usersTabRef" />
        </m3e-tab-panel>
      </m3e-tabs>
    </template>

    <AdminResetDialog ref="resetDialogRef" @reset="handleSettingsUpdated" />
  </section>
</template>

<script setup lang="ts">
import type { M3eTabsElement } from '@m3e/web/tabs'
import type { AdminSettingsResponse, SettingsSection } from '@/types/admin'
import { onMounted, ref } from 'vue'
import AdminEmailTab from '@/components/admin/AdminEmailTab.vue'
import AdminGeneralTab from '@/components/admin/AdminGeneralTab.vue'
import AdminLimitsTab from '@/components/admin/AdminLimitsTab.vue'
import AdminResetDialog from '@/components/admin/AdminResetDialog.vue'
import AdminUsersTab from '@/components/admin/AdminUsersTab.vue'
import AdminWebPushTab from '@/components/admin/AdminWebPushTab.vue'
import { adminService } from '@/services/admin'
import { useConfigStore } from '@/stores/config'

const configStore = useConfigStore()

const adminSettings = ref<AdminSettingsResponse | null>(null)
const loading = ref(true)
const errorMessage = ref('')
const resetDialogRef = ref<InstanceType<typeof AdminResetDialog> | null>(null)
const usersTabRef = ref<InstanceType<typeof AdminUsersTab> | null>(null)

async function loadSettings(): Promise<void> {
  loading.value = true
  errorMessage.value = ''
  try {
    adminSettings.value = await adminService.getSettings()
  } catch (err) {
    errorMessage.value = err instanceof Error ? err.message : 'Unable to load admin settings'
  } finally {
    loading.value = false
  }
}

function handleSettingsUpdated(next: AdminSettingsResponse): void {
  adminSettings.value = next
  void configStore.loadConfig(true).catch(() => {})
}

function openResetDialog(section: SettingsSection): void {
  void resetDialogRef.value?.open(section)
}

function handleTabChange(event: Event): void {
  const tabsEl = event.currentTarget as M3eTabsElement | null
  const panelId = tabsEl?.selectedTab?.getAttribute('for')
  if (panelId === 'admin-users') {
    void usersTabRef.value?.ensureLoaded()
  }
}

onMounted(() => {
  void loadSettings()
})
</script>

<style scoped>
.admin-page {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.section-header {
  margin-top: 0.25rem;
}

.state-center {
  display: flex;
  justify-content: center;
  padding-block: 3rem;
}

.state-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.75rem;
  padding-block: 1.5rem;
  text-align: center;
}

.state-message {
  margin: 0;
  color: var(--md-sys-color-on-surface-variant);
}
</style>
