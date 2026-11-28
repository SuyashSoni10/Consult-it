import type { Language } from '@/types/care'

export interface TranscribeOptions {
  language?: Language
  browserTranscriptFallback?: string
}

export interface TranscribeResult {
  text: string
  source: 'wispr' | 'browser_fallback'
}

interface SpeechRecognitionAlternativeLike {
  transcript: string
}

interface SpeechRecognitionResultLike {
  isFinal: boolean
  0: SpeechRecognitionAlternativeLike
}

interface SpeechRecognitionEventLike {
  results: ArrayLike<SpeechRecognitionResultLike>
}

interface SpeechRecognitionInstance {
  lang: string
  interimResults: boolean
  continuous: boolean
  onresult: ((event: SpeechRecognitionEventLike) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
  start: () => void
  stop: () => void
}

type SpeechRecognitionCtor = new () => SpeechRecognitionInstance

export function getBrowserSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === 'undefined') return null
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor
    webkitSpeechRecognition?: SpeechRecognitionCtor
  }
  return w.SpeechRecognition || w.webkitSpeechRecognition || null
}

/**
 * Single transcribe(audio) entry point:
 * Sends base64 16 kHz WAV audio to `/api/transcribe` (Wispr Flow API) and falls back
 * transparently to the browser's SpeechRecognition transcript when WISPR_API_KEY is unset.
 */
export async function transcribe(
  audioBase64Wav: string | null,
  options: TranscribeOptions = {},
): Promise<TranscribeResult> {
  const fallbackText = options.browserTranscriptFallback?.trim() ?? ''

  if (!audioBase64Wav) {
    return { text: fallbackText, source: 'browser_fallback' }
  }

  try {
    const response = await fetch('/api/transcribe', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        audio: audioBase64Wav,
        language: options.language ? [options.language] : undefined,
        context: { app: { name: 'Voice Care Companion', type: 'other' } },
      }),
    })

    if (!response.ok) {
      return { text: fallbackText, source: 'browser_fallback' }
    }

    const data = (await response.json()) as {
      text?: string
      fallbackRequired?: boolean
      source?: 'wispr' | 'browser_fallback'
    }

    if (data.fallbackRequired || !data.text?.trim()) {
      return { text: fallbackText, source: 'browser_fallback' }
    }

    return { text: data.text.trim(), source: 'wispr' }
  } catch {
    return { text: fallbackText, source: 'browser_fallback' }
  }
}

export function startLiveBrowserSpeech(
  language: Language,
  onTranscript: (text: string) => void,
): { stop: () => void } | null {
  const Ctor = getBrowserSpeechRecognitionCtor()
  if (!Ctor) return null

  const recognition = new Ctor()
  recognition.lang = language === 'hi' ? 'hi-IN' : 'en-IN'
  recognition.interimResults = true
  recognition.continuous = true

  recognition.onresult = (event) => {
    let combined = ''
    for (let i = 0; i < event.results.length; i++) {
      combined += `${event.results[i][0].transcript} `
    }
    onTranscript(combined.trim())
  }

  recognition.onerror = () => {
    // Graceful no-op; caller handles audio or manual input
  }

  try {
    recognition.start()
  } catch {
    return null
  }

  return {
    stop: () => {
      try {
        recognition.stop()
      } catch {
        // Ignore already-stopped recognition
      }
    },
  }
}
