export interface RecordedWavAudio {
  wavBlob: Blob
  durationMs: number
  peak: number
}

const TARGET_SAMPLE_RATE = 16000

function downsampleBuffer(buffer: Float32Array, inputRate: number, outputRate: number): Float32Array {
  if (inputRate === outputRate) return buffer
  const ratio = inputRate / outputRate
  const newLength = Math.floor(buffer.length / ratio)
  const result = new Float32Array(newLength)
  for (let i = 0; i < newLength; i++) {
    result[i] = buffer[Math.floor(i * ratio)]
  }
  return result
}

function writeAscii(view: DataView, offset: number, value: string): void {
  for (let i = 0; i < value.length; i++) {
    view.setUint8(offset + i, value.charCodeAt(i))
  }
}

export function encodePcm16WavBuffer(samples: Float32Array, sampleRate = TARGET_SAMPLE_RATE): ArrayBuffer {
  const buffer = new ArrayBuffer(44 + samples.length * 2)
  const view = new DataView(buffer)

  writeAscii(view, 0, 'RIFF')
  view.setUint32(4, 36 + samples.length * 2, true)
  writeAscii(view, 8, 'WAVE')
  writeAscii(view, 12, 'fmt ')
  view.setUint32(16, 16, true) // PCM chunk size
  view.setUint16(20, 1, true) // PCM format
  view.setUint16(22, 1, true) // Mono
  view.setUint32(24, sampleRate, true)
  view.setUint32(28, sampleRate * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  writeAscii(view, 36, 'data')
  view.setUint32(40, samples.length * 2, true)

  const pcm = new Int16Array(buffer, 44)
  for (let i = 0; i < samples.length; i++) {
    const clamped = Math.max(-1, Math.min(1, samples[i]))
    pcm[i] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff
  }

  return buffer
}

export function encodePcm16WavBlob(samples: Float32Array, sampleRate = TARGET_SAMPLE_RATE): Blob {
  return new Blob([encodePcm16WavBuffer(samples, sampleRate)], { type: 'audio/wav' })
}

export interface MicRecorderSession {
  stop: () => Promise<RecordedWavAudio | null>
}

export async function startWavMicRecording(): Promise<MicRecorderSession> {
  if (typeof window === 'undefined' || !window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    throw new Error('Microphone recording requires HTTPS or http://localhost in this browser.')
  }

  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
  })
  const AudioCtx =
    window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
  const audioCtx = new AudioCtx()
  if (audioCtx.state === 'suspended') {
    await audioCtx.resume()
  }

  const source = audioCtx.createMediaStreamSource(stream)
  const processor = audioCtx.createScriptProcessor(4096, 1, 1)
  const chunks: Float32Array[] = []
  let peak = 0
  const startedAt = Date.now()

  processor.onaudioprocess = (event) => {
    const input = event.inputBuffer.getChannelData(0)
    chunks.push(new Float32Array(input))
    let sum = 0
    for (let i = 0; i < input.length; i++) {
      sum += input[i] * input[i]
    }
    const rms = Math.sqrt(sum / Math.max(1, input.length))
    if (rms > peak) peak = rms
  }

  source.connect(processor)
  processor.connect(audioCtx.destination)

  return {
    stop: async () => {
      processor.disconnect()
      source.disconnect()
      stream.getTracks().forEach((track) => track.stop())
      const inputRate = audioCtx.sampleRate
      await audioCtx.close()

      const totalLength = chunks.reduce((sum, chunk) => sum + chunk.length, 0)
      if (totalLength === 0) return null

      const merged = new Float32Array(totalLength)
      let offset = 0
      for (const chunk of chunks) {
        merged.set(chunk, offset)
        offset += chunk.length
      }

      const downsampled = downsampleBuffer(merged, inputRate, TARGET_SAMPLE_RATE)
      return {
        wavBlob: encodePcm16WavBlob(downsampled, TARGET_SAMPLE_RATE),
        durationMs: Date.now() - startedAt,
        peak,
      }
    },
  }
}
