'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { startLiveBrowserSpeech, transcribe } from '@/lib/audio/transcribe'
import { startWavMicRecording, type MicRecorderSession } from '@/lib/audio/wavEncoder'
import type { Language } from '@/types/care'

export type VoicePipelineStatus =
  | 'Idle'
  | 'Listening...'
  | 'Transcribing 16kHz WAV...'
  | 'Browser Speech Fallback...'
  | 'Agent Speaking...'

export function useVoiceCapture(language: Language) {
  const [isListening, setIsListening] = useState(false)
  const [liveText, setLiveText] = useState('')
  const [status, setStatus] = useState<VoicePipelineStatus>('Idle')
  const [lastSource, setLastSource] = useState<'wispr' | 'browser_fallback' | null>(null)
  const [error, setError] = useState<string | null>(null)

  const recorderRef = useRef<MicRecorderSession | null>(null)
  const speechRef = useRef<{ stop: () => void } | null>(null)
  const liveTextRef = useRef('')

  useEffect(() => {
    liveTextRef.current = liveText
  }, [liveText])

  useEffect(() => {
    return () => {
      speechRef.current?.stop()
      void recorderRef.current?.stop()
    }
  }, [])

  const start = useCallback(async () => {
    setError(null)
    setLiveText('')
    liveTextRef.current = ''
    setIsListening(true)
    setStatus('Listening...')

    speechRef.current = startLiveBrowserSpeech(language, (text) => {
      liveTextRef.current = text
      setLiveText(text)
    })

    try {
      recorderRef.current = await startWavMicRecording()
    } catch (err) {
      recorderRef.current = null
      if (!speechRef.current) {
        setIsListening(false)
        setStatus('Idle')
        setError(err instanceof Error ? err.message : 'Microphone access is unavailable.')
      }
    }
  }, [language])

  const stop = useCallback(async (): Promise<{ text: string; source: 'wispr' | 'browser_fallback' }> => {
    setIsListening(false)
    speechRef.current?.stop()
    speechRef.current = null

    let wavBase64: string | null = null
    if (recorderRef.current) {
      setStatus('Transcribing 16kHz WAV...')
      try {
        const recorded = await recorderRef.current.stop()
        wavBase64 = recorded?.base64Wav ?? null
      } catch {
        wavBase64 = null
      }
      recorderRef.current = null
    } else {
      setStatus('Browser Speech Fallback...')
    }

    const result = await transcribe(wavBase64, {
      language,
      browserTranscriptFallback: liveTextRef.current,
    })

    setLastSource(result.source)
    setStatus('Idle')
    return result
  }, [language])

  return {
    isListening,
    liveText,
    setLiveText,
    status,
    setStatus,
    lastSource,
    error,
    start,
    stop,
  }
}
