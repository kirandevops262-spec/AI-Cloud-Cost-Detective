import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import type { AnalysisResult } from '../types'

function severityClass(severity: string) {
  switch (severity) {
    case 'high':
      return 'bg-red-500/20 text-red-300'
    case 'medium':
      return 'bg-amber-500/20 text-amber-300'
    default:
      return 'bg-emerald-500/20 text-emerald-300'
  }
}

function CopyableCommand({ command }: { command: string }) {
  const [copied, setCopied] = useState(false)

  async function handleCopy() {
    await navigator.clipboard.writeText(command)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  return (
    <div className="rounded-lg border border-surface-border bg-surface">
      <div className="flex items-center justify-between border-b border-surface-border px-3 py-2">
        <span className="text-xs uppercase tracking-wide text-slate-400">AWS CLI</span>
        <button
          type="button"
          onClick={handleCopy}
          className="text-xs font-medium text-accent hover:underline"
        >
          {copied ? 'Copied!' : 'Copy'}
        </button>
      </div>
      <pre className="overflow-x-auto p-3 text-sm text-slate-200">
        <code>{command}</code>
      </pre>
    </div>
  )
}

export default function Report() {
  const location = useLocation()
  const navigate = useNavigate()
  const result = location.state?.result as AnalysisResult | undefined

  if (!result) {
    return (
      <div className="mx-auto max-w-4xl px-4 py-16 text-center">
        <p className="mb-4 text-slate-400">No analysis report available.</p>
        <Link to="/dashboard" className="text-accent hover:underline">
          Go to Dashboard
        </Link>
      </div>
    )
  }

  const { analysis } = result

  return (
    <div className="mx-auto max-w-5xl px-4 py-8">
      <div className="mb-8 flex flex-wrap items-center justify-between gap-4">
        <div>
          <button
            type="button"
            onClick={() => navigate(-1)}
            className="mb-2 text-sm text-accent hover:underline"
          >
            Back
          </button>
          <h1 className="text-3xl font-bold text-white">Analysis Report</h1>
          <p className="mt-2 text-slate-400">
            Resource group: <span className="text-slate-200">{result.resource_group}</span> ·{' '}
            {result.resource_count} resources scanned
          </p>
        </div>

        <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-5 py-4 text-right">
          <p className="text-xs uppercase tracking-wide text-emerald-300">Estimated Savings</p>
          <p className="text-2xl font-bold text-white">
            {analysis.estimated_savings.currency} {analysis.estimated_savings.monthly}
            <span className="text-base font-normal text-slate-300">/mo</span>
          </p>
          <p className="text-sm text-slate-400">
            {analysis.estimated_savings.currency} {analysis.estimated_savings.annual}/yr
          </p>
        </div>
      </div>

      <section className="mb-8 rounded-xl border border-surface-border bg-surface-raised p-6">
        <h2 className="mb-3 text-lg font-semibold text-white">Summary</h2>
        <p className="leading-relaxed text-slate-300">{analysis.summary}</p>
      </section>

      <section className="mb-8">
        <h2 className="mb-4 text-lg font-semibold text-white">
          Issues Found ({analysis.issues.length})
        </h2>
        <div className="space-y-4">
          {analysis.issues.length === 0 ? (
            <p className="text-slate-400">No issues detected.</p>
          ) : (
            analysis.issues.map((issue, index) => (
              <article
                key={`${issue.title}-${index}`}
                className="rounded-xl border border-surface-border bg-surface-raised p-5"
              >
                <div className="mb-2 flex flex-wrap items-center gap-2">
                  <h3 className="font-semibold text-white">{issue.title}</h3>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-xs font-medium uppercase ${severityClass(issue.severity)}`}
                  >
                    {issue.severity}
                  </span>
                </div>
                <p className="mb-3 text-sm text-slate-300">{issue.description}</p>
                <div className="flex flex-wrap gap-4 text-xs text-slate-400">
                  <span>Resource: {issue.resource_name || 'N/A'}</span>
                  <span>Type: {issue.resource_type || 'N/A'}</span>
                  <span>
                    Savings: {analysis.estimated_savings.currency}{' '}
                    {issue.estimated_monthly_savings}/mo
                  </span>
                </div>
              </article>
            ))
          )}
        </div>
      </section>

      <section>
        <h2 className="mb-4 text-lg font-semibold text-white">Fix Commands</h2>
        {analysis.fix_commands.length === 0 ? (
          <p className="text-slate-400">No fix commands suggested.</p>
        ) : (
          <div className="space-y-4">
            {analysis.fix_commands.map((fix, index) => (
              <div key={`${fix.command}-${index}`}>
                <p className="mb-2 text-sm text-slate-300">{fix.description}</p>
                <CopyableCommand command={fix.command} />
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
