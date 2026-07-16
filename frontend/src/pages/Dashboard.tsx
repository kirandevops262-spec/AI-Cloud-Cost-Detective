import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ApiError,
  createProgressSocket,
  getResourceGroups,
  runAnalysis,
  waitForSocketOpen,
} from '../api'
import ProgressTracker from '../components/ProgressTracker'

export default function Dashboard() {
  const navigate = useNavigate()
  const socketRef = useRef<WebSocket | null>(null)
  const [resourceGroups, setResourceGroups] = useState<string[]>([])
  const [selectedGroup, setSelectedGroup] = useState('')
  const [loadingGroups, setLoadingGroups] = useState(true)
  const [running, setRunning] = useState(false)
  const [analysisId, setAnalysisId] = useState<string | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    async function loadGroups() {
      try {
        const groups = await getResourceGroups()
        setResourceGroups(groups)
        if (groups.length > 0) {
          setSelectedGroup(groups[0])
        }
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          navigate('/login')
          return
        }
        setError(err instanceof ApiError ? err.message : 'Failed to load resource groups')
      } finally {
        setLoadingGroups(false)
      }
    }

    loadGroups()
  }, [navigate])

  useEffect(() => {
    return () => {
      socketRef.current?.close()
    }
  }, [])

  async function handleRunAnalysis() {
    if (!selectedGroup) {
      setError('Select a resource group first')
      return
    }

    setError('')
    setRunning(true)

    const id = crypto.randomUUID()
    setAnalysisId(id)

    try {
      const socket = createProgressSocket(id)
      socketRef.current = socket
      await waitForSocketOpen(socket)

      const result = await runAnalysis(selectedGroup, id)
      navigate('/report', { state: { result } })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Analysis failed')
      setRunning(false)
      setAnalysisId(null)
      socketRef.current?.close()
      socketRef.current = null
    }
  }

  return (
    <div className="mx-auto max-w-4xl px-4 py-8">
      <div className="mb-8">
        <h1 className="text-3xl font-bold text-white">Dashboard</h1>
        <p className="mt-2 text-slate-400">
          Select an AWS resource group and run an AI-powered cost analysis.
        </p>
      </div>

      <div className="mb-6 rounded-xl border border-surface-border bg-surface-raised p-6">
        <label className="mb-4 block">
          <span className="mb-2 block text-sm font-medium text-slate-300">
            AWS Resource Group
          </span>
          <select
            value={selectedGroup}
            disabled={loadingGroups || running}
            onChange={(event) => setSelectedGroup(event.target.value)}
            className="w-full rounded-lg border border-surface-border bg-surface px-3 py-2.5 text-white outline-none focus:border-accent disabled:opacity-60"
          >
            {loadingGroups ? (
              <option>Loading resource groups...</option>
            ) : resourceGroups.length === 0 ? (
              <option value="">No resource groups found</option>
            ) : (
              resourceGroups.map((group) => (
                <option key={group} value={group}>
                  {group}
                </option>
              ))
            )}
          </select>
        </label>

        <button
          type="button"
          onClick={handleRunAnalysis}
          disabled={running || loadingGroups || !selectedGroup}
          className="rounded-lg bg-accent px-5 py-2.5 font-medium text-slate-950 transition hover:bg-accent-muted disabled:opacity-60"
        >
          {running ? 'Running Analysis...' : 'Run Analysis'}
        </button>

        {error && (
          <p className="mt-4 rounded-lg bg-red-500/10 px-3 py-2 text-sm text-red-300">{error}</p>
        )}
      </div>

      <ProgressTracker analysisId={analysisId} active={running} />
    </div>
  )
}
