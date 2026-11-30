import { synthesizeSpeech } from '@/lib/api/consult-it'
import type { SpeechMode } from '@/types/care'

let activeAudio: HTMLAudioElement | null = null
let activeObjectUrl: string | null = null

function releaseActiveAudio(): void {
  if (activeAudio) {
    activeAudio.pause()
    activeAudio.onended = null
    activeAudio.onerror = null
    activeAudio = null
  }
  if (activeObjectUrl) {
    URL.revokeObjectURL(activeObjectUrl)
    activeObjectUrl = null
  }
}

export function stopSpeaking(): void {
  releaseActiveAudio()
  if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
    window.speechSynthesis.cancel()
  }
}

function speakWithBrowser(
  text: string,
  language: string,
  options?: { onStart?: () => void; onEnd?: () => void },
): void {
  if (typeof window === 'undefined' || !('speechSynthesis' in window) || !text.trim()) {
    options?.onEnd?.()
    return
  }

  window.speechSynthesis.cancel()
  const utterance = new SpeechSynthesisUtterance(text)
  const langPrefix = language.startsWith('hi') ? 'hi' : 'en'
  const targetLang = langPrefix === 'hi' ? 'hi-IN' : 'en-IN'
  utterance.lang = targetLang
  utterance.rate = 0.96

  const voices = window.speechSynthesis.getVoices()
  const preferredVoice =
    voices.find((v) => v.lang.toLowerCase() === targetLang.toLowerCase()) ||
    voices.find((v) => v.lang.toLowerCase().startsWith(langPrefix)) ||
    voices.find((v) => v.lang.toLowerCase().startsWith('en'))

  if (preferredVoice) {
    utterance.voice = preferredVoice
  }

  utterance.onstart = () => options?.onStart?.()
  utterance.onend = () => options?.onEnd?.()
  utterance.onerror = () => options?.onEnd?.()

  window.speechSynthesis.speak(utterance)
}

function playAudioElement(
  src: string,
  isObjectUrl: boolean,
  options?: { onStart?: () => void; onEnd?: () => void; onFallback?: () => void },
): void {
  releaseActiveAudio()
  const audio = new Audio(src)
  activeAudio = audio
  if (isObjectUrl) {
    activeObjectUrl = src
  }

  audio.onplay = () => options?.onStart?.()
  audio.onended = () => {
    releaseActiveAudio()
    options?.onEnd?.()
  }
  audio.onerror = () => {
    releaseActiveAudio()
    if (options?.onFallback) {
      options.onFallback()
    } else {
      options?.onEnd?.()
    }
  }

  void audio.play().catch(() => {
    releaseActiveAudio()
    if (options?.onFallback) {
      options.onFallback()
    } else {
      options?.onEnd?.()
    }
  })
}

/**
 * Speak `text` using the selected speech mode:
 * - 'off': silent
 * - 'gnani': plays `audioB64` if supplied or fetches WAV from POST /voice/speak, falling back to browser TTS
 * - 'browser': uses window.speechSynthesis
 */
export async function speakReply(
  text: string,
  language: string,
  options?: {
    speechMode?: SpeechMode
    audioB64?: string | null
    onStart?: () => void
    onEnd?: () => void
  },
): Promise<void> {
  const mode = options?.speechMode ?? 'browser'
  if (mode === 'off' || !text.trim()) {
    options?.onEnd?.()
    return
  }

  stopSpeaking()

  if (mode === 'gnani') {
    if (options?.audioB64) {
      playAudioElement(`data:audio/wav;base64,${options.audioB64}`, false, {
        onStart: options.onStart,
        onEnd: options.onEnd,
        onFallback: () => speakWithBrowser(text, language, options),
      })
      return
    }

    try {
      const wavBlob = await synthesizeSpeech(text, language)
      const url = URL.createObjectURL(wavBlob)
      playAudioElement(url, true, {
        onStart: options?.onStart,
        onEnd: options?.onEnd,
        onFallback: () => speakWithBrowser(text, language, options),
      })
      return
    } catch {
      // Fall back to browser speech if Gnani TTS is unavailable
    }
  }

  speakWithBrowser(text, language, options)
}

export function speakText(
  text: string,
  language: string,
  options?: { onStart?: () => void; onEnd?: () => void },
): void {
  speakWithBrowser(text, language, options)
}
