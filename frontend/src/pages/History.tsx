import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ApiError, getHistory } from '../api'
import type { HistoryItem } from '../types'

function formatDate(value: string) {
  return new Date(value).toLocaleString()
}

export default function History() {
  const navigate = useNavigate()
  const [analyses, setAnalyses] = useState<HistoryItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    async function loadHistory() {
      try {
        const items = await getHistory()
        setAnalyses(items)
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          navigate('/login')
          return
        }
        setError(err instanceof ApiError ? err.message : 'Failed to load history')
      } finally {
        setLoading(false)
      }
    }

    loadHistory()
  }, [navigate])

  function openReport(item: HistoryItem) {
    if (!item.analysis_result) {
      return
    }

    navigate('/report', { state: { result: item.analysis_result } })
  }

  return (
    <div className="mx-auto max-w-5xl px-4 py-8">
      <div className="mb-8">
        <h1 className="text-3xl font-bold text-white">Analysis History</h1>
        <p className="mt-2 text-slate-400">Review past cost analyses and open full reports.</p>
      </div>

      {loading && <p className="text-slate-400">Loading history...</p>}
      {error && (
        <p className="rounded-lg bg-red-500/10 px-3 py-2 text-sm text-red-300">{error}</p>
      )}

      {!loading && !error && analyses.length === 0 && (
        <p className="text-slate-400">No analyses yet. Run one from the dashboard.</p>
      )}

      <div className="space-y-3">
        {analyses.map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => openReport(item)}
            disabled={!item.analysis_result}
            className="w-full rounded-xl border border-surface-border bg-surface-raised p-5 text-left transition hover:border-accent/50 hover:bg-surface-raised/80 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="font-semibold text-white">{item.resource_group}</h2>
                <p className="mt-1 text-sm text-slate-400">{formatDate(item.created_at)}</p>
              </div>
              <div className="flex flex-wrap gap-4 text-sm">
                <span className="text-slate-300">{item.issues_found} issues</span>
                <span className="text-emerald-300">{item.estimated_savings || 'N/A'}</span>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                    item.status === 'completed'
                      ? 'bg-emerald-500/20 text-emerald-300'
                      : 'bg-amber-500/20 text-amber-300'
                  }`}
                >
                  {item.status}
                </span>
              </div>
            </div>
          </button>
        ))}
      </div>
    </div>
  )
}
