import type {
  AdminOverviewResponse,
  AlertDeliveryLogItem,
  Company,
  DigestPreviewResponse,
  DigestSendNowResponse,
  Job,
  JobAlert,
  JobAlertPayload,
  JobFilterPayload,
  JobSearchResult,
  LocationItem,
  ParsedResumeProfile,
  SavedSearch,
  ScraperConfig,
  ScraperRun,
  SavedSearchResultsResponse,
  TokenPair,
  User,
  UserJobState,
  UserJobStateIds,
  UserJobStateWithJob,
  UserProfile,
  UserProfilePayload,
} from "@/types/jobradar";

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1").replace(/\/$/, "");
const ACCESS_KEY = "jobradar_access_token";
const REFRESH_KEY = "jobradar_refresh_token";

export function getAccessToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(ACCESS_KEY);
}

export function setTokens(tokens: TokenPair): void {
  localStorage.setItem(ACCESS_KEY, tokens.access_token);
  localStorage.setItem(REFRESH_KEY, tokens.refresh_token);
}

export function clearTokens(): void {
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
}

async function refreshAccessToken(): Promise<string | null> {
  if (typeof window === "undefined") return null;
  const refresh = localStorage.getItem(REFRESH_KEY);
  if (!refresh) return null;
  try {
    const res = await fetch(`${API_BASE}/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refresh }),
    });
    if (!res.ok) {
      clearTokens();
      return null;
    }
    const tokens = (await res.json()) as TokenPair;
    setTokens(tokens);
    return tokens.access_token;
  } catch {
    return null;
  }
}

async function apiFetch<T>(path: string, init: RequestInit = {}, auth = false): Promise<T> {
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }
  if (auth) {
    const token = getAccessToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
  }

  let res = await fetch(`${API_BASE}${path}`, { ...init, headers });

  if (auth && res.status === 401) {
    const nextToken = await refreshAccessToken();
    if (nextToken) {
      headers.set("Authorization", `Bearer ${nextToken}`);
      res = await fetch(`${API_BASE}${path}`, { ...init, headers });
    }
  }

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (err?.detail) detail = typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail);
    } catch {
      // ignore
    }
    throw new Error(detail);
  }

  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

// Auth
export async function registerUser(username: string, email: string, password: string): Promise<User> {
  return apiFetch<User>("/auth/register", {
    method: "POST",
    body: JSON.stringify({ username, email, password }),
  });
}

export async function loginUser(identifier: string, password: string): Promise<TokenPair> {
  const tokens = await apiFetch<TokenPair>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ identifier, password }),
  });
  setTokens(tokens);
  return tokens;
}

export async function fetchCurrentUser(): Promise<User> {
  return apiFetch<User>("/auth/me", {}, true);
}

export async function updateProfile(payload: { username?: string; email?: string }): Promise<User> {
  return apiFetch<User>(
    "/auth/me",
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
    true
  );
}

export async function changePassword(currentPassword: string, newPassword: string): Promise<void> {
  return apiFetch<void>(
    "/auth/change-password",
    {
      method: "POST",
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    },
    true
  );
}

// Jobs & Search
export async function filterJobs(payload: JobFilterPayload): Promise<Job[]> {
  return apiFetch<Job[]>("/jobs/filter", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function searchJobsSemantic(
  payload: JobFilterPayload & { min_similarity?: number }
): Promise<JobSearchResult[]> {
  return apiFetch<JobSearchResult[]>("/jobs/search", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

// Metadata (Companies & Locations)
export async function fetchCompanies(): Promise<Company[]> {
  return apiFetch<Company[]>("/companies/?limit=200");
}

export async function fetchLocations(query?: string): Promise<LocationItem[]> {
  const q = query && query.trim() ? `?q=${encodeURIComponent(query.trim())}&limit=50` : "?limit=50";
  return apiFetch<LocationItem[]>(`/locations/${q}`);
}

// Saved Search Views
export async function fetchSavedSearches(): Promise<SavedSearch[]> {
  return apiFetch<SavedSearch[]>("/saved-searches/", {}, true);
}

export async function createSavedSearch(payload: {
  name: string;
  is_semantic: boolean;
  filters: JobFilterPayload;
  min_similarity?: number;
}): Promise<SavedSearch> {
  return apiFetch<SavedSearch>(
    "/saved-searches/",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    true
  );
}

export async function updateSavedSearch(
  viewId: string,
  payload: {
    name?: string;
    is_semantic?: boolean;
    filters?: JobFilterPayload;
    min_similarity?: number;
  }
): Promise<SavedSearch> {
  return apiFetch<SavedSearch>(
    `/saved-searches/${viewId}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
    true
  );
}

export async function deleteSavedSearch(viewId: string): Promise<void> {
  return apiFetch<void>(`/saved-searches/${viewId}`, { method: "DELETE" }, true);
}

export async function runSavedSearch(viewId: string): Promise<SavedSearchResultsResponse> {
  return apiFetch<SavedSearchResultsResponse>(`/saved-searches/${viewId}/results`, {}, true);
}

// Per-user Job States (Save later, Applied, Hidden)
export async function fetchJobStateIds(): Promise<UserJobStateIds> {
  return apiFetch<UserJobStateIds>("/job-states/ids", {}, true);
}

export async function fetchJobStates(params: {
  is_saved?: boolean;
  is_applied?: boolean;
  is_hidden?: boolean;
}): Promise<UserJobStateWithJob[]> {
  const qs = new URLSearchParams();
  if (params.is_saved !== undefined) qs.set("is_saved", String(params.is_saved));
  if (params.is_applied !== undefined) qs.set("is_applied", String(params.is_applied));
  if (params.is_hidden !== undefined) qs.set("is_hidden", String(params.is_hidden));
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch<UserJobStateWithJob[]>(`/job-states/${suffix}`, {}, true);
}

export async function upsertJobState(
  jobId: string,
  payload: { is_saved?: boolean; is_applied?: boolean; is_hidden?: boolean }
): Promise<UserJobState> {
  return apiFetch<UserJobState>(
    `/job-states/${jobId}`,
    {
      method: "PUT",
      body: JSON.stringify(payload),
    },
    true
  );
}

// Career Onboarding Profile
export async function fetchUserProfile(): Promise<UserProfile | null> {
  return apiFetch<UserProfile | null>("/profile/", {}, true);
}

export async function upsertUserProfile(payload: UserProfilePayload): Promise<UserProfile> {
  return apiFetch<UserProfile>(
    "/profile/",
    {
      method: "PUT",
      body: JSON.stringify(payload),
    },
    true
  );
}

// Scheduled Digest Job Alerts
export async function fetchMyAlerts(): Promise<JobAlert[]> {
  return apiFetch<JobAlert[]>("/alerts/", {}, true);
}

export async function upsertMyAlert(payload: JobAlertPayload): Promise<JobAlert> {
  return apiFetch<JobAlert>(
    "/alerts/",
    {
      method: "PUT",
      body: JSON.stringify(payload),
    },
    true
  );
}

export async function deleteMyAlert(alertId: string): Promise<void> {
  await apiFetch<void>(
    `/alerts/${alertId}`,
    {
      method: "DELETE",
    },
    true
  );
}

export async function fetchAlertLogs(alertId?: string): Promise<AlertDeliveryLogItem[]> {
  const suffix = alertId ? `?alert_id=${encodeURIComponent(alertId)}` : "";
  return apiFetch<AlertDeliveryLogItem[]>(`/alerts/logs${suffix}`, {}, true);
}

export async function previewAlertDigest(alertId: string): Promise<DigestPreviewResponse> {
  return apiFetch<DigestPreviewResponse>(
    `/alerts/${alertId}/preview`,
    { method: "POST" },
    true
  );
}

export async function sendAlertNow(alertId: string): Promise<DigestSendNowResponse> {
  return apiFetch<DigestSendNowResponse>(
    `/alerts/${alertId}/send-now`,
    { method: "POST" },
    true
  );
}

export async function parseResumeProfile(resumeText: string): Promise<ParsedResumeProfile> {
  return apiFetch<ParsedResumeProfile>(
    "/profile/parse-resume",
    {
      method: "POST",
      body: JSON.stringify({ resume_text: resumeText }),
    },
    true
  );
}

// Admin & Scraper Management
export async function fetchAdminOverview(): Promise<AdminOverviewResponse> {
  return apiFetch<AdminOverviewResponse>("/admin/overview", {}, true);
}

export async function updateScraperConfig(
  siteKey: string,
  payload: { is_enabled?: boolean; interval_hours?: number; query?: string; max_pages?: number | null }
): Promise<ScraperConfig> {
  return apiFetch<ScraperConfig>(
    `/admin/scrapers/${encodeURIComponent(siteKey)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
    true
  );
}

export async function triggerScraperRun(siteKey: string): Promise<ScraperConfig> {
  return apiFetch<ScraperConfig>(
    `/admin/scrapers/${encodeURIComponent(siteKey)}/trigger`,
    { method: "POST" },
    true
  );
}

export async function triggerBatchScrapers(siteKeys: string[]): Promise<ScraperConfig[]> {
  return apiFetch<ScraperConfig[]>(
    "/admin/scrapers/trigger-batch",
    {
      method: "POST",
      body: JSON.stringify({ site_keys: siteKeys }),
    },
    true
  );
}

export async function stopScraperRun(runId: string): Promise<ScraperRun> {
  return apiFetch<ScraperRun>(
    `/admin/runs/${encodeURIComponent(runId)}/stop`,
    { method: "POST" },
    true
  );
}

export async function stopAllScraperRuns(): Promise<{ stop_requested_count: number }> {
  return apiFetch<{ stop_requested_count: number }>(
    "/admin/runs/stop-all",
    { method: "POST" },
    true
  );
}

export async function runFixDuplicateLocations(): Promise<{
  remapped_jobs: number;
  deleted_locations: number;
  unresolved_kept: number;
}> {
  return apiFetch(
    "/admin/maintenance/fix-locations",
    { method: "POST" },
    true
  );
}

export async function fetchAdminAlertLogs(alertId: string): Promise<AlertDeliveryLogItem[]> {
  return apiFetch<AlertDeliveryLogItem[]>(`/admin/alerts/${encodeURIComponent(alertId)}/logs`, {}, true);
}

export async function retriggerAdminAlert(alertId: string): Promise<DigestSendNowResponse> {
  return apiFetch<DigestSendNowResponse>(
    `/admin/alerts/${encodeURIComponent(alertId)}/retrigger`,
    { method: "POST" },
    true
  );
}
