import { useEffect, useRef, useState } from 'react'
import { createProgressSocket } from '../api'

interface ProgressTrackerProps {
  analysisId: string | null
  active: boolean
}

const EXPECTED_STEPS = [
  'Fetching resource groups...',
  'Scanning resources',
  'Detecting unused and idle services...',
  'Analyzing costs with AI...',
  'Storing results...',
  'Analysis complete',
]

function matchesStep(message: string, step: string) {
  return message === step || (step === 'Scanning resources' && message.startsWith('Scanning resources'))
}

export default function ProgressTracker({ analysisId, active }: ProgressTrackerProps) {
  const [messages, setMessages] = useState<string[]>([])
  const [connected, setConnected] = useState(false)
  const socketRef = useRef<WebSocket | null>(null)

  useEffect(() => {
    if (!active || !analysisId) {
      return
    }

    setMessages([])
    const socket = createProgressSocket(analysisId)
    socketRef.current = socket

    socket.onopen = () => setConnected(true)
    socket.onclose = () => setConnected(false)
    socket.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data) as { message?: string }
        if (payload.message) {
          setMessages((current) => [...current, payload.message as string])
        }
      } catch {
        setMessages((current) => [...current, event.data])
      }
    }

    return () => {
      socket.close()
      socketRef.current = null
    }
  }, [analysisId, active])

  if (!active) {
    return null
  }

  return (
    <div className="rounded-xl border border-surface-border bg-surface-raised p-5">
      <div className="mb-4 flex items-center justify-between">
        <h2 className="text-lg font-semibold text-white">Analysis Progress</h2>
        <span
          className={`rounded-full px-2.5 py-1 text-xs font-medium ${
            connected ? 'bg-emerald-500/20 text-emerald-300' : 'bg-amber-500/20 text-amber-300'
          }`}
        >
          {connected ? 'Connected' : 'Connecting...'}
        </span>
      </div>

      <ol className="space-y-4">
        {EXPECTED_STEPS.map((step, index) => {
          const receivedMessage = messages.find((message) => matchesStep(message, step))
          const isComplete = receivedMessage !== undefined
          const firstIncomplete = EXPECTED_STEPS.findIndex(
            (candidate) => !messages.some((message) => matchesStep(message, candidate)),
          )
          const isActive = !isComplete && index === firstIncomplete

          return (
            <li
              key={step}
              className={`flex items-start gap-3 rounded-lg border px-3 py-3 transition-all duration-500 ${
                isComplete
                  ? 'border-emerald-500/30 bg-emerald-500/10'
                  : isActive
                    ? 'border-accent/40 bg-accent/10 animate-pulse'
                    : 'border-surface-border bg-surface/40 opacity-60'
              }`}
            >
              <span
                className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
                  isComplete
                    ? 'bg-emerald-500 text-slate-950'
                    : isActive
                      ? 'bg-accent text-slate-950'
                      : 'bg-surface-border text-slate-400'
                }`}
              >
                {isComplete ? '✓' : index + 1}
              </span>
              <div>
                <p className="text-sm font-medium text-slate-100">
                  {receivedMessage ?? step}
                </p>
                {isActive && (
                  <p className="mt-1 text-xs text-accent">In progress...</p>
                )}
              </div>
            </li>
          )
        })}
      </ol>
    </div>
  )
}
