import { request, type Enterprise } from './client'
import type { Profile, Score } from './scoring'

export interface Segment {
  segment: string; definition: string | null; candidate_count: number; plan_done_count: number
}
export type Candidate = Enterprise & Pick<Score, 'total_score' | 'score_upper_bound' | 'coverage'>
export interface Plan {
  plan_id: string; enterprise_id: number; target_segment: string
  status: string; generator: string; created_at: string; template_id: string
  context_ref: { enterprise_name?: string; target_segment?: string }
  review: { reviewer?: string; reviewed_at?: string; comment?: string }
  plan: {
    highlights: string[]; negotiation_points: string[]
    matched_policies: { policy_id: number; name: string; clause: string; match_reason: string; source?: string }[]
    action_steps: { stage: string; actions: string[]; owner_suggest: string; timeline: string }[]
  }
}
export interface Policy {
  id: number; title: string; region: string; industry: string; policy_type: string
  issuer: string; publish_date: string; eligibility: string; content: string; source_url: string
}
export const getSegments = (signal?: AbortSignal) => request<Segment[]>('/planning/segments', { signal })
export const getPolicies = (signal?: AbortSignal) => request<{ total: number; items: Policy[] }>('/policies', { signal })
// Retrieve the ranked set so filtering and batch generation span every display page.
export const getCandidates = (segment: string, signal?: AbortSignal) => request<{ total: number; items: Candidate[] }>('/planning/candidates?segment=' + encodeURIComponent(segment), { signal })
export const getPlans = (signal?: AbortSignal) => request<{ items: Plan[] }>('/plans', { signal })
export const getCandidateDetail = async (id: number, segment: string, signal?: AbortSignal) => {
  const [profile, score] = await Promise.all([
    request<Profile>(`/enterprises/${id}/profile`, { signal }),
    request<Score>(`/enterprises/${id}/score?target_segment=${encodeURIComponent(segment)}`, { signal }),
  ])
  return { profile, score }
}
export const generatePlan = (id: number, segment: string) => request<Plan>('/plans/generate', {
  method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ enterprise_id: id, target_segment: segment, mode: 'template' }),
})
export const reviewPlan = (id: string, action: string, comment: string) => request<Plan>(`/plans/${encodeURIComponent(id)}/status`, {
  method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action, comment }),
})
export const exportPlan = (id: string) => request<{ markdown: string }>(`/plans/${encodeURIComponent(id)}/export`)
