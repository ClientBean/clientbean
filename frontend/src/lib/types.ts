export type Stage = "new" | "contacted" | "talking" | "won" | "lost";
export const STAGES: Stage[] = ["new", "contacted", "talking", "won", "lost"];
export const STAGE_NAME: Record<Stage, string> = { new: "New", contacted: "Contacted", talking: "Talking", won: "Won", lost: "Lost" };

export interface Lead {
  id: number; name: string; website?: string; industry?: string; location?: string; country?: string; city?: string;
  lead_score: number; contact_email?: string; contact_phone?: string; emails?: string[]; phones?: string[];
  social_links?: Record<string, string>; fit_reason?: string; business_summary?: string; outreach_angle?: string;
  pipeline_stage?: Stage; starred?: boolean; notes?: string; source?: string; address?: string; created_at?: string;
  opportunity_services?: string[]; taste?: number | null; site_check?: SiteCheck | null;
}
export interface SiteCheck { score: number; seconds: number; checked_at: string; checks: { id: string; ok: boolean; title: string; why: string; fix: string }[] }
export interface FollowUp { draft_id: number; company_id?: number; company_name?: string; recipient_email?: string; subject?: string; sent_at?: string; days: number; number: number }
export interface LeadDetail extends Lead {
  services_offered: string[]; website_observations: string[]; research_limitations: string[];
  latest_score?: { reasoning: Record<string, unknown> };
  opportunities: { id: number; service_type: string; problem_identified?: string; proposed_solution?: string; evidence_url?: string }[];
  buying_signals: { id: number; description: string; evidence_url?: string }[];
  research_sources: { id: number; title?: string; source_url?: string }[];
  leads: { id: number; full_name?: string; job_title?: string; email?: string; phone?: string; linkedin_url?: string; source?: string; priority?: string }[];
  email_drafts: { id: number; subject?: string; status?: string }[];
}
export interface Hunt {
  id: number; campaign_name: string; offer?: string; audience?: string; target_countries?: string[]; target_locations?: string[];
  target_industries?: string[]; custom_keywords?: string[]; client_needs?: string[]; exclude_keywords?: string[];
  must_have?: string[]; hunt_modes?: string[]; prospect_limit: number; minimum_score: number; continuous?: boolean;
  interval_minutes?: number; next_run_at?: string; run_count?: number; status: string; current_stage?: string;
  progress_percent?: number; companies_discovered?: number; companies_qualified?: number; posts_found?: number;
  processed_candidates?: number; total_candidates?: number; rejected_candidates?: number;
  error_message?: string; created_at?: string; completed_at?: string;
}
export interface FeedEvent { id: number; run_id?: number; agent?: string; level?: string; message?: string; created_at?: string }
export interface Post {
  id: number; source?: string; url: string; title?: string; body?: string; author?: string; budget?: string; location?: string;
  posted_at?: string; match_score?: number; match_reason?: string; status?: string; created_at?: string;
}
export interface Draft {
  id: number; company_id?: number; company_name?: string; recipient_email?: string; recipient_name?: string; subject?: string;
  body?: string; status?: string; created_at?: string; sent_at?: string;
  kind?: string; replied_at?: string; no_followup?: boolean; translation?: string;
}
export interface Provider {
  id: string; name: string; key_url?: string; tag?: string; group?: string; local?: boolean; needs_base_url?: boolean; is_url?: boolean;
  connected: boolean; key_hint?: string; model?: string; base_url?: string; active: boolean; order?: number | null; error?: string | null;
}
export interface Providers {
  llm: Provider[]; search: Provider[]; ai_ready: boolean; search_ready: boolean; webhook_set: boolean; telegram_set: boolean;
  inbox: { on: boolean; host?: string; error?: string };
  email: { mode: string; host?: string; port?: number; user?: string; from_email?: string; from_name?: string; has_password: boolean; has_resend_key: boolean };
}
export interface Overview {
  total_companies: number; qualified_prospects: number; grade_a_count: number; new_today: number; new_this_week: number; with_contact: number;
  demand_posts: number; active_campaigns: number; total_campaigns: number; pending_drafts: number; sent_emails: number;
  daily: { day: string; count: number }[]; pipeline: Record<string, number>; sources: { source: string; count: number }[];
  top_leads: (Lead & { grade?: string })[];
}
export interface Sys { version: string; uptime_seconds: number; runs_on: string; running: number; always_on_hunts: number; ai_ready: boolean; search_ready: boolean }
