export interface User {
  id: number
  email: string
  created_at?: string
}

export interface AuthResponse {
  user: User
  access_token: string
  token_type: string
}

export type IssueType = 'over-provisioned' | 'unused' | 'misconfigured'

export interface Issue {
  title: string
  description: string
  severity: 'high' | 'medium' | 'low'
  issue_type: IssueType
  resource_name: string
  resource_type: string
  estimated_monthly_savings: number
  fix_command: string
}

export interface EstimatedSavings {
  monthly: number
  annual: number
  currency: string
}

export interface FixCommand {
  description: string
  command: string
}

export interface UnusedService {
  resource_name: string
  resource_type: string
  service: string
  idle_days: number
  reason: string
  severity: 'high' | 'medium' | 'low'
  estimated_monthly_savings: number
  delete_command: string
}

export interface AnalysisPayload {
  summary: string
  unused_services: UnusedService[]
  issues: Issue[]
  estimated_savings: EstimatedSavings
  fix_commands: FixCommand[]
}

export interface AnalysisResult {
  resource_group: string
  resource_count: number
  resources: Array<Record<string, unknown>>
  analysis: AnalysisPayload
  unused_candidates?: Array<Record<string, unknown>>
  unused_count?: number
  services_detected?: string[]
  supported_services?: string[]
  regions_scanned?: string[]
}

export interface HistoryItem {
  id: string
  resource_group: string
  resources_scanned: number
  issues_found: number
  estimated_savings: string
  analysis_result: AnalysisResult | null
  status: string
  created_at: string
}
