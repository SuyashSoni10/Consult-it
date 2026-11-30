'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { startLiveBrowserSpeech } from '@/lib/audio/transcribe'
import { startWavMicRecording, type MicRecorderSession } from '@/lib/audio/wavEncoder'
import type { SpeechMode } from '@/types/care'

export type VoicePipelineStatus =
  | 'Idle'
  | 'Listening...'
  | 'Sending to Gnani STT...'
  | 'Browser Speech...'
  | 'Agent Speaking...'

export interface VoiceStopResult {
  text: string
  confidence: number | null
  wavBlob: Blob | null
  durationMs: number
  peak: number
  source: 'gnani' | 'browser'
}

export function useVoiceCapture(language: string, speechMode: SpeechMode = 'browser') {
  const [isListening, setIsListening] = useState(false)
  const [liveText, setLiveText] = useState('')
  const [status, setStatus] = useState<VoicePipelineStatus>('Idle')
  const [lastSource, setLastSource] = useState<'gnani' | 'browser' | null>(null)
  const [error, setError] = useState<string | null>(null)

  const recorderRef = useRef<MicRecorderSession | null>(null)
  const speechRef = useRef<{ stop: () => void } | null>(null)
  const liveTextRef = useRef('')
  const confidenceRef = useRef<number | null>(null)
  const modeAtStartRef = useRef<SpeechMode>(speechMode)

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
    confidenceRef.current = null
    const activeMode: SpeechMode = speechMode === 'gnani' ? 'gnani' : 'browser'
    modeAtStartRef.current = activeMode

    if (activeMode === 'gnani') {
      try {
        recorderRef.current = await startWavMicRecording()
        setIsListening(true)
        setStatus('Listening...')
      } catch (err) {
        recorderRef.current = null
        setIsListening(false)
        setStatus('Idle')
        setError(err instanceof Error ? err.message : 'Microphone access is unavailable.')
      }
      return
    }

    const recognition = startLiveBrowserSpeech(language, (text, confidence) => {
      liveTextRef.current = text
      confidenceRef.current = confidence
      setLiveText(text)
    })

    if (!recognition) {
      setError('Browser speech recognition is unavailable here (use Chrome or type your message).')
      setIsListening(false)
      setStatus('Idle')
      return
    }

    speechRef.current = recognition
    setIsListening(true)
    setStatus('Listening...')
  }, [language, speechMode])

  const stop = useCallback(async (): Promise<VoiceStopResult> => {
    setIsListening(false)
    speechRef.current?.stop()
    speechRef.current = null

    if (recorderRef.current) {
      setStatus('Sending to Gnani STT...')
      try {
        const recorded = await recorderRef.current.stop()
        recorderRef.current = null
        setLastSource('gnani')
        setStatus('Idle')
        return {
          text: '',
          confidence: null,
          wavBlob: recorded?.wavBlob ?? null,
          durationMs: recorded?.durationMs ?? 0,
          peak: recorded?.peak ?? 0,
          source: 'gnani',
        }
      } catch (err) {
        recorderRef.current = null
        setStatus('Idle')
        setError(err instanceof Error ? err.message : 'Failed to stop microphone.')
      }
    }

    setStatus('Browser Speech...')
    const text = liveTextRef.current.trim()
    const confidence = confidenceRef.current
    setLastSource('browser')
    setStatus('Idle')
    return {
      text,
      confidence,
      wavBlob: null,
      durationMs: 0,
      peak: 0,
      source: 'browser',
    }
  }, [])

  return {
    isListening,
    liveText,
    setLiveText,
    status,
    setStatus,
    lastSource,
    error,
    setError,
    start,
    stop,
  }
}
