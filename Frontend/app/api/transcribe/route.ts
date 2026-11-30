import { NextResponse } from 'next/server'

interface WisprRequestBody {
  audio?: string
  language?: string[]
  context?: {
    app?: { name: string; type: string }
  }
}

export async function POST(request: Request) {
  const apiKey = process.env.WISPR_API_KEY
  if (!apiKey) {
    return NextResponse.json({
      fallbackRequired: true,
      source: 'browser_fallback',
      text: '',
    })
  }

  try {
    const body = (await request.json()) as WisprRequestBody
    if (!body.audio) {
      return NextResponse.json({ error: 'Missing base64 16kHz WAV audio payload.' }, { status: 400 })
    }

    const response = await fetch('https://platform-api.wisprflow.ai/api/v1/dash/api', {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${apiKey}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        audio: body.audio,
        language: body.language,
        context: body.context ?? {
          app: { name: 'Voice Care Companion', type: 'other' },
        },
      }),
    })

    if (!response.ok) {
      const details = await response.text()
      return NextResponse.json(
        { error: `Wispr Flow request failed (${response.status}): ${details}`, fallbackRequired: true },
        { status: 502 },
      )
    }

    const data = (await response.json()) as { text?: string; detected_language?: string }
    return NextResponse.json({
      text: data.text ?? '',
      detectedLanguage: data.detected_language,
      source: 'wispr',
      fallbackRequired: false,
    })
  } catch (error) {
    return NextResponse.json(
      { error: error instanceof Error ? error.message : 'Transcription error', fallbackRequired: true },
      { status: 500 },
    )
  }
}
