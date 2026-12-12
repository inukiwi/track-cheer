export type CheerMode = 'text' | 'voice'

export const MAX_CHEER_TEXT_LENGTH = 140
export const MAX_SENDER_NAME_LENGTH = 50
export const DEFAULT_SENDER_NAME = 'Supporter'

export interface CheerTextCreate {
  sender_name?: string
  message_text: string
}

export interface CheerMessageResponse {
  id: string
  race_uid: string
  sender_name: string
  message_text?: string | null
  audio_url?: string | null
  timestamp: string
  is_delivered: boolean
}
