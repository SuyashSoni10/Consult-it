import type { Language } from '@/types/care'

export function stopSpeaking(): void {
  if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
    window.speechSynthesis.cancel()
  }
}

export function speakText(
  text: string,
  language: Language,
  options?: { onStart?: () => void; onEnd?: () => void },
): void {
  if (typeof window === 'undefined' || !('speechSynthesis' in window) || !text.trim()) {
    options?.onEnd?.()
    return
  }

  window.speechSynthesis.cancel()
  const utterance = new SpeechSynthesisUtterance(text)
  const targetLang = language === 'hi' ? 'hi-IN' : 'en-IN'
  utterance.lang = targetLang
  utterance.rate = 0.96

  const voices = window.speechSynthesis.getVoices()
  const preferredVoice =
    voices.find((v) => v.lang.toLowerCase() === targetLang.toLowerCase()) ||
    voices.find((v) => v.lang.toLowerCase().startsWith(language)) ||
    voices.find((v) => v.lang.toLowerCase().startsWith('en'))

  if (preferredVoice) {
    utterance.voice = preferredVoice
  }

  utterance.onstart = () => options?.onStart?.()
  utterance.onend = () => options?.onEnd?.()
  utterance.onerror = () => options?.onEnd?.()

  window.speechSynthesis.speak(utterance)
}
