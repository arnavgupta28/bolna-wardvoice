'use client'

import { BolnaWebCall } from '@bolna/web-call'
import { Loader2, Mic, MicOff, PhoneOff } from 'lucide-react'
import { type ReactNode, useCallback, useEffect, useRef, useState } from 'react'

import { cn } from '@/lib/utils'
import type { TranscriptLine } from './types'

export type VoicePhase = 'idle' | 'starting' | 'live' | 'error'
export type VoiceAgentState = 'listening' | 'speaking'

const ERRORS: Record<string, string> = {
  microphone_denied: 'Microphone blocked. Allow mic access and try again.',
  at_capacity: 'All voice lines are busy. Try again in a moment.',
  mint_failed: 'Could not reach the WardVoice server.',
  autoplay_blocked: 'Tap the screen to allow audio, then retry.',
}

/**
 * Runs one Bolna web call (WardVoice scribe or family explainer)
 * for the round screen. Returns the live transcript, a status label for the VoiceCard,
 * and `slot`: the start/mute/end controls.
 */
export function useVoiceRound({
  disabled,
  persona = 'doctor',
  language = 'en',
  patientId,
  startLabel = 'Start voice round',
}: {
  disabled?: boolean
  persona?: 'doctor' | 'family'
  language?: string
  patientId?: string
  startLabel?: string
} = {}) {
  const [phase, setPhase] = useState<VoicePhase>('idle')
  const [transcript, setTranscript] = useState<TranscriptLine[]>([])
  const [agentState, setAgentState] = useState<VoiceAgentState | null>(null)
  const [agentPresent, setAgentPresent] = useState(false)
  const [muted, setMuted] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const callRef = useRef<BolnaWebCall | null>(null)
  const speakingUntil = useRef(0)

  const start = useCallback(async () => {
    setPhase('starting')
    setError(null)
    setTranscript([])
    const qs = new URLSearchParams({ persona, language, patientId: patientId ?? 'P1' })
    const call = new BolnaWebCall({ sessionUrl: `/api/bolna/session?${qs}`, transcript: 'interim' })
    callRef.current = call
    call.on('call-start', () => {
      setPhase('live')
      setAgentPresent(true)
    })
    call.on('state-change', (st) => {
      if (st === 'active') setPhase('live')
    })
    call.on('transcript', () => {
      setTranscript(
        call
          .getTranscript()
          .filter((l) => l.text?.trim())
          .map((l) => ({ who: l.role === 'assistant' ? 'agent' : 'doctor', text: l.text, ts: String(l.id) })),
      )
    })
    call.on('volume-level', (level) => {
      const now = Date.now()
      if (level > 0.03) speakingUntil.current = now + 400
      setAgentState(now < speakingUntil.current ? 'speaking' : 'listening')
    })
    call.on('error', (e) => {
      setError(ERRORS[e.code] ?? e.message)
      setPhase('error')
    })
    call.on('call-end', ({ reason }) => {
      if (callRef.current !== call) return
      callRef.current = null
      setAgentPresent(false)
      setAgentState(null)
      setMuted(false)
      setPhase((p) => (p === 'error' ? p : 'idle'))
      if (reason === 'failed') setError((e) => e ?? 'The call dropped. Try again.')
    })
    try {
      await call.start()
    } catch (e) {
      callRef.current = null
      setPhase('error')
      setError(e instanceof Error ? e.message : 'Could not start voice')
    }
  }, [persona, language, patientId])

  const stop = useCallback(async () => {
    const call = callRef.current
    callRef.current = null
    setAgentState(null)
    setAgentPresent(false)
    setMuted(false)
    setPhase('idle')
    await call?.stop().catch(() => {})
  }, [])

  useEffect(() => {
    callRef.current?.setMuted(muted)
  }, [muted])

  // Leaving the screen ends the call.
  useEffect(
    () => () => {
      callRef.current?.stop().catch(() => {})
      callRef.current = null
    },
    [],
  )

  const statusLabel =
    phase === 'starting'
      ? 'Connecting to WardVoice…'
      : phase === 'live'
        ? !agentPresent
          ? 'Agent joining…'
          : muted
            ? 'Mic muted'
            : agentState === 'speaking'
              ? 'WardVoice speaking…'
              : 'Listening…'
        : phase === 'error'
          ? 'Voice unavailable'
          : 'Voice off'

  const slot: ReactNode = (
    <div className="mt-3">
      {phase === 'live' ? (
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setMuted((m) => !m)}
            aria-pressed={muted}
            className={cn(
              'flex h-11 flex-1 items-center justify-center gap-2 rounded-full text-sm font-medium',
              muted ? 'bg-white text-wv-blue' : 'bg-white/15 text-white',
            )}
          >
            {muted ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
            {muted ? 'Unmute' : 'Mute'}
          </button>
          <button
            type="button"
            onClick={stop}
            className="flex h-11 flex-1 items-center justify-center gap-2 rounded-full bg-wv-red text-sm font-medium text-white"
          >
            <PhoneOff className="h-4 w-4" /> End voice
          </button>
        </div>
      ) : (
        <button
          type="button"
          onClick={start}
          disabled={disabled || phase === 'starting'}
          className="flex h-12 w-full items-center justify-between rounded-full bg-white pl-5 pr-1.5 text-sm font-medium text-wv-blue disabled:opacity-60"
        >
          {phase === 'starting' ? 'Connecting…' : phase === 'error' ? 'Retry voice' : startLabel}
          <span className="grid h-9 w-9 place-items-center rounded-full bg-wv-blue text-white">
            {phase === 'starting' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Mic className="h-4 w-4" />}
          </span>
        </button>
      )}
      {error && <p className="mt-2 rounded-2xl bg-white/15 px-3 py-2 text-xs leading-snug">{error}</p>}
    </div>
  )

  return { phase, transcript, statusLabel, listening: phase === 'live' && !muted, slot }
}
