import { NextRequest, NextResponse } from 'next/server'

const ALLOWED_PREFIXES = new Set(['api', 'voice'])

function backendBaseUrl(): string {
  return (process.env.BACKEND_URL || process.env.NEXT_PUBLIC_BACKEND_URL || 'http://127.0.0.1:8000').replace(
    /\/+$/,
    '',
  )
}

async function proxy(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params
  if (!path || path.length === 0 || !ALLOWED_PREFIXES.has(path[0])) {
    return NextResponse.json({ detail: 'Unsupported backend path' }, { status: 400 })
  }

  const target = new URL(`${backendBaseUrl()}/${path.join('/')}`)
  request.nextUrl.searchParams.forEach((value, key) => {
    target.searchParams.append(key, value)
  })

  const headers = new Headers()
  const contentType = request.headers.get('content-type')
  if (contentType) {
    headers.set('content-type', contentType)
  }
  const accept = request.headers.get('accept')
  if (accept) {
    headers.set('accept', accept)
  }
  if (path[0] === 'voice' && process.env.VOICE_API_TOKEN) {
    headers.set('x-voice-token', process.env.VOICE_API_TOKEN)
  }

  const hasBody = request.method !== 'GET' && request.method !== 'HEAD'
  const body = hasBody ? await request.arrayBuffer() : undefined

  try {
    const upstream = await fetch(target.toString(), {
      method: request.method,
      headers,
      body,
      cache: 'no-store',
    })

    const resHeaders = new Headers()
    const upstreamType = upstream.headers.get('content-type')
    if (upstreamType) {
      resHeaders.set('content-type', upstreamType)
    }

    return new NextResponse(await upstream.arrayBuffer(), {
      status: upstream.status,
      headers: resHeaders,
    })
  } catch (err) {
    const message = err instanceof Error ? err.message : 'Unable to connect to Consult-it backend'
    return NextResponse.json(
      { detail: `Backend unreachable at ${backendBaseUrl()}: ${message}` },
      { status: 502 },
    )
  }
}

export async function GET(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  return proxy(request, context)
}

export async function POST(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  return proxy(request, context)
}

export async function PUT(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  return proxy(request, context)
}

export async function PATCH(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  return proxy(request, context)
}

export async function DELETE(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  return proxy(request, context)
}
