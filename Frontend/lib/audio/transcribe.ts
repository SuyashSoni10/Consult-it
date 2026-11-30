import type { Language } from '@/types/care'

interface SpeechRecognitionAlternativeLike {
  transcript: string
  confidence?: number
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

export function startLiveBrowserSpeech(
  language: Language | string,
  onTranscript: (text: string, confidence: number | null) => void,
): { stop: () => void } | null {
  const Ctor = getBrowserSpeechRecognitionCtor()
  if (!Ctor) return null

  const recognition = new Ctor()
  recognition.lang = language.startsWith('hi') ? 'hi-IN' : 'en-IN'
  recognition.interimResults = true
  recognition.continuous = true

  recognition.onresult = (event) => {
    let combined = ''
    let lastConfidence: number | null = null
    for (let i = 0; i < event.results.length; i++) {
      const alt = event.results[i][0]
      combined += `${alt.transcript} `
      if (typeof alt.confidence === 'number' && alt.confidence > 0) {
        lastConfidence = alt.confidence
      }
    }
    onTranscript(combined.trim(), lastConfidence)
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
