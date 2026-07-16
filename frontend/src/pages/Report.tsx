import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import type { AnalysisResult, IssueType } from '../types'

function severityClass(severity: string) {
  switch (severity) {
    case 'high':
      return 'bg-red-500/20 text-red-300 border-red-500/30'
    case 'medium':
      return 'bg-amber-500/20 text-amber-300 border-amber-500/30'
    default:
      return 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30'
  }
}

function issueTypeClass(issueType: IssueType) {
  switch (issueType) {
    case 'over-provisioned':
      return 'bg-purple-500/20 text-purple-300'
    case 'unused':
      return 'bg-sky-500/20 text-sky-300'
    default:
      return 'bg-orange-500/20 text-orange-300'
  }
}

function formatIssueType(issueType: IssueType) {
  return issueType
    .split('-')
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join('-')
}

function CopyableCommand({ command }: { command: string }) {
  const [copied, setCopied] = useState(false)

  async function handleCopy() {
    await navigator.clipboard.writeText(command)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  if (!command) {
    return null
  }

  return (
    <div className="rounded-lg border border-surface-border bg-surface">
      <div className="flex items-center justify-between border-b border-surface-border px-3 py-2">
        <span className="text-xs uppercase tracking-wide text-slate-400">Fix Command</span>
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
  const unusedServices = analysis.unused_services ?? []

  return (
    <div className="mx-auto max-w-5xl px-4 py-8">
      <div className="mb-8">
        <button
          type="button"
          onClick={() => navigate(-1)}
          className="mb-2 text-sm text-accent hover:underline"
        >
          Back
        </button>
        <h1 className="text-3xl font-bold text-white">Analysis Report</h1>
        <p className="mt-2 text-slate-400">
          Resource group: <span className="text-slate-200">{result.resource_group}</span>
        </p>
      </div>

      <section className="mb-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-surface-border bg-surface-raised p-5">
          <p className="text-xs uppercase tracking-wide text-slate-400">Resources Scanned</p>
          <p className="mt-2 text-3xl font-bold text-white">{result.resource_count}</p>
          {result.services_detected && (
            <p className="mt-2 text-xs text-slate-400">
              {result.services_detected.length} AWS services detected
            </p>
          )}
        </div>
        <div className="rounded-xl border border-surface-border bg-surface-raised p-5">
          <p className="text-xs uppercase tracking-wide text-slate-400">Unused / Idle</p>
          <p className="mt-2 text-3xl font-bold text-red-300">
            {analysis.unused_services?.length ?? result.unused_count ?? 0}
          </p>
          <p className="mt-1 text-xs text-slate-400">Delete candidates</p>
        </div>
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-5">
          <p className="text-xs uppercase tracking-wide text-emerald-300">Estimated Savings</p>
          <p className="mt-2 text-3xl font-bold text-white">
            {analysis.estimated_savings.currency} {analysis.estimated_savings.monthly}
            <span className="text-base font-normal text-slate-300">/mo</span>
          </p>
          <p className="text-sm text-slate-400">
            {analysis.estimated_savings.currency} {analysis.estimated_savings.annual}/yr
          </p>
        </div>
        <div className="rounded-xl border border-surface-border bg-surface-raised p-5">
          <p className="text-xs uppercase tracking-wide text-slate-400">Issues Found</p>
          <p className="mt-2 text-3xl font-bold text-white">{analysis.issues.length}</p>
        </div>
      </section>

      {unusedServices.length > 0 && (
        <section className="mb-8 rounded-xl border border-red-500/40 bg-red-500/5 p-6">
          <h2 className="mb-2 text-lg font-semibold text-red-300">
            Unused Services — Delete Recommended ({unusedServices.length})
          </h2>
          <p className="mb-4 text-sm text-slate-300">
            These AWS resources appear unused or idle for a long time. Review and delete to stop
            unnecessary charges.
          </p>
          <div className="space-y-4">
            {unusedServices.map((item, index) => (
              <article
                key={`${item.resource_name}-${index}`}
                className="rounded-xl border border-red-500/20 bg-surface-raised p-5"
              >
                <div className="mb-2 flex flex-wrap items-center gap-2">
                  <h3 className="font-semibold text-white">{item.resource_name}</h3>
                  <span className="rounded-full bg-sky-500/20 px-2.5 py-0.5 text-xs text-sky-300">
                    {item.service}
                  </span>
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-xs font-medium uppercase ${severityClass(item.severity)}`}
                  >
                    {item.severity}
                  </span>
                  {item.idle_days > 0 && (
                    <span className="text-xs text-amber-300">Idle {item.idle_days}+ days</span>
                  )}
                </div>
                <p className="mb-3 text-sm leading-relaxed text-slate-300">{item.reason}</p>
                <p className="mb-3 text-xs text-emerald-300">
                  Est. savings: USD {item.estimated_monthly_savings}/mo
                </p>
                <CopyableCommand command={item.delete_command} />
              </article>
            ))}
          </div>
        </section>
      )}

      <section className="mb-8 rounded-xl border border-surface-border bg-surface-raised p-6">
        <h2 className="mb-3 text-lg font-semibold text-white">Summary</h2>
        <p className="leading-relaxed text-slate-300">{analysis.summary}</p>
        {result.services_detected && result.services_detected.length > 0 && (
          <div className="mt-4 flex flex-wrap gap-2">
            {result.services_detected.map((service) => (
              <span
                key={service}
                className="rounded-full bg-accent/10 px-2.5 py-1 text-xs text-accent"
              >
                {service}
              </span>
            ))}
          </div>
        )}
      </section>

      <section className="mb-8">
        <h2 className="mb-4 text-lg font-semibold text-white">
          Issues ({analysis.issues.length})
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
                <div className="mb-3 flex flex-wrap items-center gap-2">
                  <h3 className="font-semibold text-white">{issue.resource_name || issue.title}</h3>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${issueTypeClass(issue.issue_type)}`}
                  >
                    {formatIssueType(issue.issue_type)}
                  </span>
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-xs font-medium uppercase ${severityClass(issue.severity)}`}
                  >
                    {issue.severity}
                  </span>
                </div>

                <p className="mb-2 text-sm font-medium text-slate-200">{issue.title}</p>
                <p className="mb-4 text-sm leading-relaxed text-slate-300">{issue.description}</p>

                <div className="mb-4 flex flex-wrap gap-4 text-xs text-slate-400">
                  <span>Type: {issue.resource_type || 'N/A'}</span>
                  <span>
                    Savings: {analysis.estimated_savings.currency}{' '}
                    {issue.estimated_monthly_savings}/mo
                  </span>
                </div>

                <CopyableCommand command={issue.fix_command} />
              </article>
            ))
          )}
        </div>
      </section>

      {analysis.fix_commands.length > 0 && (
        <section>
          <h2 className="mb-4 text-lg font-semibold text-white">Additional Fix Commands</h2>
          <div className="space-y-4">
            {analysis.fix_commands.map((fix, index) => (
              <div key={`${fix.command}-${index}`}>
                <p className="mb-2 text-sm text-slate-300">{fix.description}</p>
                <CopyableCommand command={fix.command} />
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}
