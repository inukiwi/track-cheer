import type { CheerMessageResponse, CheerTextCreate } from '@/types/cheer'
import { handleResponse } from '@/services/api'
import { DEFAULT_SENDER_NAME } from '@/types/cheer'

const BASE_URL = '/api/races'

export const cheerService = {
  async sendTextCheer(
    raceUid: string,
    senderName: string,
    messageText: string,
  ): Promise<CheerMessageResponse> {
    const payload: CheerTextCreate = {
      sender_name: senderName.trim() || DEFAULT_SENDER_NAME,
      message_text: messageText.trim(),
    }

    const response = await fetch(`${BASE_URL}/${encodeURIComponent(raceUid)}/cheers/text`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    return handleResponse<CheerMessageResponse>(response)
  },

  async sendAudioCheer(
    raceUid: string,
    senderName: string,
    audioBlob: Blob,
  ): Promise<CheerMessageResponse> {
    const formData = new FormData()
    formData.append('file', audioBlob, 'cheer.opus')
    formData.append('sender_name', senderName.trim() || DEFAULT_SENDER_NAME)

    const response = await fetch(`${BASE_URL}/${encodeURIComponent(raceUid)}/cheers/audio`, {
      method: 'POST',
      body: formData,
    })
    return handleResponse<CheerMessageResponse>(response)
  },
}
