import type {
  AdminSettingsResponse,
  AdminSettingsUpdate,
  AdminUser,
  AdminUserListResponse,
  AdminUserUpdate,
  GenerateVapidResponse,
  SettingsSection,
  TestEmailPayload,
} from '@/types/admin'
import type { MessageResponse } from '@/types/auth'
import { authFetch } from '@/services/api'

export const adminService = {
  async getSettings(): Promise<AdminSettingsResponse> {
    return authFetch<AdminSettingsResponse>('/api/admin/settings')
  },

  async updateSettings(payload: AdminSettingsUpdate): Promise<AdminSettingsResponse> {
    return authFetch<AdminSettingsResponse>('/api/admin/settings', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },

  async resetSection(section: SettingsSection): Promise<AdminSettingsResponse> {
    return authFetch<AdminSettingsResponse>(`/api/admin/settings/${section}/reset`, {
      method: 'POST',
    })
  },

  async sendTestEmail(payload: TestEmailPayload): Promise<MessageResponse> {
    return authFetch<MessageResponse>('/api/admin/settings/email/test', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },

  async generateVapidKeys(): Promise<GenerateVapidResponse> {
    return authFetch<GenerateVapidResponse>('/api/admin/settings/webpush/generate-vapid', {
      method: 'POST',
    })
  },

  async listUsers(search?: string): Promise<AdminUserListResponse> {
    const query = search?.trim() ? `?search=${encodeURIComponent(search.trim())}` : ''
    return authFetch<AdminUserListResponse>(`/api/admin/users${query}`)
  },

  async updateUser(userUid: string, payload: AdminUserUpdate): Promise<AdminUser> {
    return authFetch<AdminUser>(`/api/admin/users/${encodeURIComponent(userUid)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },
}
