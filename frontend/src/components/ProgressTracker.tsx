import { useEffect, useRef, useState } from 'react'
import { createProgressSocket } from '../api'

interface ProgressTrackerProps {
  analysisId: string | null
  active: boolean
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

      <ol className="space-y-3">
        {messages.length === 0 ? (
          <li className="text-sm text-slate-400">Waiting for progress updates...</li>
        ) : (
          messages.map((message, index) => (
            <li key={`${message}-${index}`} className="flex items-start gap-3 text-sm">
              <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-accent" />
              <span className="text-slate-200">{message}</span>
            </li>
          ))
        )}
      </ol>
    </div>
  )
}
