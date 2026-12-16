import { ensureOggOpus } from '@/utils/oggOpus'

export const MAX_AUDIO_DURATION_SECONDS = 30
export const MIN_AUDIO_DURATION_SECONDS = 0.5
export const MAX_AUDIO_FILE_SIZE_BYTES = 500 * 1024

export interface RecordedAudioResult {
  blob: Blob
  durationSeconds: number
  previewUrl: string
  sizeBytes: number
}

export type RecorderState = 'inactive' | 'recording' | 'processing' | 'ready' | 'error'

const OPUS_MIME_TYPES = [
  'audio/ogg; codecs=opus',
  'audio/ogg;codecs=opus',
  'audio/webm; codecs=opus',
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/ogg',
]

function findSupportedMimeType(): string | undefined {
  if (typeof MediaRecorder === 'undefined' || typeof MediaRecorder.isTypeSupported !== 'function') {
    return undefined
  }
  return OPUS_MIME_TYPES.find((mime) => MediaRecorder.isTypeSupported(mime))
}

export function isAudioRecordingSupported(): boolean {
  return (
    typeof navigator !== 'undefined' &&
    Boolean(navigator.mediaDevices?.getUserMedia) &&
    typeof MediaRecorder !== 'undefined' &&
    findSupportedMimeType() !== undefined
  )
}

function formatRecordingError(error: unknown): string {
  if (error instanceof DOMException) {
    switch (error.name) {
      case 'NotAllowedError':
      case 'PermissionDeniedError':
        return 'Microphone permission was denied. Please allow microphone access to record.'
      case 'NotFoundError':
      case 'DevicesNotFoundError':
        return 'No microphone was found on this device.'
      case 'NotReadableError':
      case 'TrackStartError':
        return 'Microphone is busy or unavailable in another application.'
    }
  }
  if (error instanceof Error && error.message) {
    return error.message
  }
  return 'Could not start audio recording.'
}

export interface AudioRecorderLimits {
  maxDurationSeconds?: number
  maxFileSizeBytes?: number
}

export class AudioCheerRecorder {
  public state: RecorderState = 'inactive'
  public duration = 0
  public result: RecordedAudioResult | null = null
  public error: string | null = null

  public onStateChange?: (state: RecorderState) => void
  public onDurationUpdate?: (seconds: number) => void
  public onVisualizerData?: (data: Uint8Array) => void

  private maxDurationSeconds = MAX_AUDIO_DURATION_SECONDS
  private maxFileSizeBytes = MAX_AUDIO_FILE_SIZE_BYTES

  private mediaStream: MediaStream | null = null
  private audioContext: AudioContext | null = null
  private analyserNode: AnalyserNode | null = null
  private mediaRecorder: MediaRecorder | null = null
  private recordedChunks: Blob[] = []
  private sampleRate = 24_000

  private startTime = 0
  private timerInterval: number | null = null
  private visualizerInterval: number | null = null

  async startRecording(limits: AudioRecorderLimits = {}): Promise<void> {
    this.cleanup()
    this.error = null
    this.duration = 0
    this.result = null
    this.maxDurationSeconds =
      limits.maxDurationSeconds && limits.maxDurationSeconds > 0
        ? limits.maxDurationSeconds
        : MAX_AUDIO_DURATION_SECONDS
    this.maxFileSizeBytes =
      limits.maxFileSizeBytes && limits.maxFileSizeBytes >= 1024
        ? limits.maxFileSizeBytes
        : MAX_AUDIO_FILE_SIZE_BYTES

    try {
      if (!isAudioRecordingSupported()) {
        throw new Error('Voice recording is not supported in this browser. Send a text cheer instead.')
      }

      this.mediaStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: { ideal: 1 },
          sampleRate: { ideal: 24_000 },
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      })

      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext

      try {
        this.audioContext = new AudioCtx({ sampleRate: 24_000 })
      } catch {
        this.audioContext = new AudioCtx()
      }
      this.sampleRate = this.audioContext.sampleRate

      const micSource = this.audioContext.createMediaStreamSource(this.mediaStream)

      this.analyserNode = this.audioContext.createAnalyser()
      this.analyserNode.fftSize = 64
      micSource.connect(this.analyserNode)

      const destination = this.audioContext.createMediaStreamDestination()
      destination.channelCount = 1
      micSource.connect(destination)

      const chosenMimeType = findSupportedMimeType()
      this.mediaRecorder = new MediaRecorder(destination.stream, {
        mimeType: chosenMimeType,
        audioBitsPerSecond: 20_000,
      })

      this.recordedChunks = []
      this.mediaRecorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) {
          this.recordedChunks.push(event.data)
        }
      }

      this.mediaRecorder.start(200)
      this.startTime = performance.now()
      this.setState('recording')

      this.timerInterval = window.setInterval(() => {
        const elapsed = (performance.now() - this.startTime) / 1000
        this.duration = Math.min(elapsed, this.maxDurationSeconds)
        this.onDurationUpdate?.(this.duration)

        if (elapsed >= this.maxDurationSeconds) {
          void this.stopRecording()
        }
      }, 50)

      if (this.analyserNode) {
        const dataArray = new Uint8Array(this.analyserNode.frequencyBinCount)
        this.visualizerInterval = window.setInterval(() => {
          if (this.analyserNode && this.state === 'recording') {
            this.analyserNode.getByteFrequencyData(dataArray)
            this.onVisualizerData?.(dataArray)
          }
        }, 60)
      }
    } catch (error) {
      this.cleanup()
      this.error = formatRecordingError(error)
      this.setState('error')
      throw error
    }
  }

  async stopRecording(): Promise<RecordedAudioResult | null> {
    if (!this.mediaRecorder || this.state !== 'recording') {
      return null
    }

    this.setState('processing')
    this.clearTimers()

    const finalDuration = Math.min(
      (performance.now() - this.startTime) / 1000,
      this.maxDurationSeconds,
    )
    this.duration = finalDuration

    return new Promise((resolve) => {
      const recorder = this.mediaRecorder
      if (!recorder) {
        this.cleanupStreams()
        this.setState('error')
        resolve(null)
        return
      }

      recorder.onstop = async () => {
        try {
          if (finalDuration < MIN_AUDIO_DURATION_SECONDS) {
            throw new Error('Recording was too short. Please speak for at least 1 second.')
          }

          const rawBlob = new Blob(this.recordedChunks, {
            type: recorder.mimeType || 'audio/webm',
          })

          const oggOpusBlob = await ensureOggOpus(rawBlob, finalDuration, this.sampleRate)

          if (finalDuration > this.maxDurationSeconds) {
            throw new Error(
              `Recording duration (${finalDuration.toFixed(1)}s) exceeds limit of ${this.maxDurationSeconds}s.`,
            )
          }

          if (oggOpusBlob.size > this.maxFileSizeBytes) {
            const maxKb = Math.round(this.maxFileSizeBytes / 1024)
            throw new Error(
              `Recording size (${(oggOpusBlob.size / 1024).toFixed(0)} KB) exceeds limit of ${maxKb} KB.`,
            )
          }

          const previewUrl = URL.createObjectURL(oggOpusBlob)
          this.result = {
            blob: oggOpusBlob,
            durationSeconds: finalDuration,
            previewUrl,
            sizeBytes: oggOpusBlob.size,
          }

          this.setState('ready')
          resolve(this.result)
        } catch (error) {
          this.error = formatRecordingError(error)
          this.setState('error')
          resolve(null)
        } finally {
          this.cleanupStreams()
        }
      }

      recorder.stop()
    })
  }

  cancelRecording(): void {
    this.cleanup()
    this.duration = 0
    this.result = null
    this.error = null
    this.setState('inactive')
  }

  reset(): void {
    this.cleanup()
    this.error = null
    this.duration = 0
    this.result = null
    this.setState('inactive')
  }

  private setState(newState: RecorderState): void {
    this.state = newState
    this.onStateChange?.(newState)
  }

  private clearTimers(): void {
    if (this.timerInterval !== null) {
      window.clearInterval(this.timerInterval)
      this.timerInterval = null
    }
    if (this.visualizerInterval !== null) {
      window.clearInterval(this.visualizerInterval)
      this.visualizerInterval = null
    }
  }

  private cleanupStreams(): void {
    if (this.mediaStream) {
      for (const track of this.mediaStream.getTracks()) {
        track.stop()
      }
      this.mediaStream = null
    }
    if (this.audioContext && this.audioContext.state !== 'closed') {
      void this.audioContext.close()
      this.audioContext = null
    }
  }

  private cleanup(): void {
    this.clearTimers()
    if (this.mediaRecorder && this.mediaRecorder.state !== 'inactive') {
      this.mediaRecorder.onstop = null
      try {
        this.mediaRecorder.stop()
      } catch {
        // Ignore stop errors during teardown
      }
    }
    if (this.result?.previewUrl) {
      URL.revokeObjectURL(this.result.previewUrl)
    }
    this.cleanupStreams()
    this.analyserNode = null
    this.mediaRecorder = null
    this.recordedChunks = []
  }
}
