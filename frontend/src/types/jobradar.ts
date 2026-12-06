export type EmploymentType =
  | "FULL_TIME"
  | "PART_TIME"
  | "CONTRACT"
  | "INTERNSHIP"
  | "FREELANCE"
  | "TEMPORARY"
  | "PERMANENT"
  | "OTHER"
  | "UNKNOWN";

export type WorkMode = "REMOTE" | "HYBRID" | "ONSITE" | "UNKNOWN";

export type SeniorityLevel =
  | "INTERN"
  | "ENTRY_LEVEL"
  | "JUNIOR"
  | "MID_LEVEL"
  | "SENIOR"
  | "LEAD"
  | "MANAGER"
  | "DIRECTOR"
  | "EXECUTIVE"
  | "UNKNOWN";

export interface Company {
  id: string;
  name: string;
  website?: string | null;
  logo_url?: string | null;
  industry?: string | null;
  company_size?: string | null;
}

export interface LocationItem {
  id: string;
  country?: string | null;
  state?: string | null;
  city?: string | null;
}

export interface Job {
  id: string;
  source_job_id: string;
  url: string;
  title: string;
  description: string;
  employment_type?: EmploymentType | null;
  experience_min?: number | null;
  experience_max?: number | null;
  posted_at?: string | null;
  seniority_level?: SeniorityLevel | null;
  department?: string | null;
  work_mode: WorkMode;
  company_id: string;
  location_id?: string | null;
  location?: LocationItem | null;
  source: string;
  is_active: boolean;
  details_fetched: boolean;
  first_seen_at: string;
  last_seen_at: string;
  created_at: string;
  updated_at: string;
}

export type SortOption = "relevance" | "newest" | "oldest" | "experience_asc" | "experience_desc";

export interface JobFilterPayload {
  query?: string | null;
  company_ids?: string[] | null;
  location_ids?: string[] | null;
  sources?: string[] | null;
  employment_types?: EmploymentType[] | null;
  work_modes?: WorkMode[] | null;
  seniority_levels?: SeniorityLevel[] | null;
  departments?: string[] | null;
  experience_min?: number | null;
  experience_max?: number | null;
  is_active?: boolean | null;
  posted_after?: string | null;
  posted_before?: string | null;
  sort_by?: SortOption;
  skip?: number;
  limit?: number;
}

export interface JobSearchResult {
  job: Job;
  similarity: number | null;
}

export interface User {
  id: string;
  username: string;
  email: string;
  is_active: boolean;
  is_superuser: boolean;
  created_at: string;
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface SavedSearch {
  id: string;
  user_id: string;
  name: string;
  is_semantic: boolean;
  filters: JobFilterPayload;
  min_similarity: number;
  created_at: string;
  updated_at: string;
}

export interface SavedSearchResultsResponse {
  saved_search: SavedSearch;
  results: JobSearchResult[];
}

export interface UserJobState {
  id: string;
  user_id: string;
  job_id: string;
  is_saved: boolean;
  is_applied: boolean;
  is_hidden: boolean;
  created_at: string;
  updated_at: string;
}

export interface UserJobStateWithJob {
  state: UserJobState;
  job: Job;
}

export interface UserJobStateIds {
  saved_ids: string[];
  applied_ids: string[];
  hidden_ids: string[];
}

export interface UserProfilePayload {
  target_roles: string[];
  skills: string[];
  experience_years: number | null;
  preferred_work_modes: WorkMode[];
  preferred_location_ids: string[];
  summary?: string | null;
}

export interface UserProfile extends UserProfilePayload {
  id: string;
  user_id: string;
  onboarding_completed: boolean;
  created_at: string;
  updated_at: string;
}

export type DayOfWeek = "MON" | "TUE" | "WED" | "THU" | "FRI" | "SAT" | "SUN";

export interface JobAlert {
  id: string;
  user_id: string;
  saved_search_id: string;
  days_of_week: DayOfWeek[];
  preferred_time: string;
  timezone: string;
  max_jobs: number;
  is_active: boolean;
  last_sent_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface JobAlertPayload {
  saved_search_id: string;
  days_of_week: DayOfWeek[];
  preferred_time: string;
  timezone: string;
  max_jobs: number;
  is_active: boolean;
}

export interface AlertDeliveryLogItem {
  id: string;
  alert_id: string;
  saved_search_id: string;
  saved_search_name: string;
  job_id: string;
  job_title: string;
  job_url: string;
  work_mode: string;
  sent_at: string;
}

export interface DigestPreviewResponse {
  alert: JobAlert;
  jobs: Job[];
  total_new_matches: number;
  show_more_url: string;
}

export interface ParsedResumeProfile {
  target_roles: string[];
  skills: string[];
  experience_years: number | null;
  preferred_work_modes: WorkMode[];
  summary: string | null;
}

export interface ScraperConfig {
  id: string;
  site_key: string;
  display_name: string;
  is_enabled: boolean;
  interval_hours: number;
  query: string;
  max_pages: number | null;
  trigger_requested: boolean;
  last_run_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ScraperRunErrorLog {
  job_id: string;
  error: string;
  timestamp: string;
}

export interface ScraperRun {
  id: string;
  site_key: string;
  source_name: string;
  status: string;
  triggered_by: string;
  total_listed: number;
  pending_count: number;
  skipped_existing: number;
  processed_new: number;
  skipped_closed: number;
  skipped_by_user: number;
  failed_count: number;
  deactivated_count: number;
  eta_seconds: number | null;
  stop_requested: boolean;
  error_message: string | null;
  error_logs: ScraperRunErrorLog[];
  started_at: string;
  finished_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface WorkerHeartbeat {
  worker_name: string;
  status: string;
  current_task: string | null;
  last_error: string | null;
  meta: Record<string, unknown>;
  last_heartbeat_at: string;
  updated_at: string;
}

export interface AdminStats {
  total_jobs: number;
  active_jobs: number;
  total_companies: number;
  total_users: number;
  active_alerts: number;
  partial_locations: number;
  smtp_configured?: boolean;
}

export interface DigestSendNowResponse {
  sent_jobs: number;
  dry_run: boolean;
  message: string;
  jobs: Job[];
}

export interface AdminAlertSummary {
  id: string;
  user_email: string;
  username: string;
  saved_search_id: string;
  saved_search_name: string;
  days_of_week: string[];
  preferred_time: string;
  timezone: string;
  max_jobs: number;
  is_active: boolean;
  last_sent_at: string | null;
  total_sent_jobs: number;
}

export interface AdminOverviewResponse {
  stats: AdminStats;
  workers: WorkerHeartbeat[];
  scrapers: ScraperConfig[];
  recent_runs: ScraperRun[];
  alerts: AdminAlertSummary[];
}
