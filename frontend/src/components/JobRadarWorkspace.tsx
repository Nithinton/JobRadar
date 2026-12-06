"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  Bell,
  Bookmark,
  Briefcase,
  Building2,
  Calendar,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  ExternalLink,
  EyeOff,
  KeyRound,
  Loader2,
  LogOut,
  MapPin,
  Menu,
  Moon,
  MoreHorizontal,
  MoreVertical,
  Radar,
  RotateCcw,
  Search,
  ShieldCheck,
  Sparkles,
  Sun,
  Trash2,
  User as UserIcon,
  X,
} from "lucide-react";
import { JobCardSkeleton } from "@/components/ui/skeleton";
import {
  changePassword,
  clearTokens,
  createSavedSearch,
  deleteMyAlert,
  deleteSavedSearch,
  fetchAlertLogs,
  fetchCompanies,
  fetchCurrentUser,
  fetchJobStates,
  fetchLocations,
  fetchMyAlerts,
  fetchSavedSearches,
  filterJobs,
  getAccessToken,
  previewAlertDigest,
  runSavedSearch,
  searchJobsSemantic,
  sendAlertNow,
  updateProfile,
  updateSavedSearch,
  upsertJobState,
  upsertMyAlert,
} from "@/lib/api";
import type {
  AlertDeliveryLogItem,
  Company,
  DayOfWeek,
  DigestPreviewResponse,
  EmploymentType,
  JobAlert,
  JobFilterPayload,
  JobSearchResult,
  LocationItem,
  SavedSearch,
  SeniorityLevel,
  SortOption,
  User,
  WorkMode,
} from "@/types/jobradar";

const WORK_MODES: WorkMode[] = ["REMOTE", "HYBRID", "ONSITE"];
const SENIORITY_LEVELS: SeniorityLevel[] = [
  "INTERN",
  "ENTRY_LEVEL",
  "JUNIOR",
  "MID_LEVEL",
  "SENIOR",
  "LEAD",
  "MANAGER",
  "DIRECTOR",
];
const EMPLOYMENT_TYPES: EmploymentType[] = ["FULL_TIME", "PART_TIME", "CONTRACT", "INTERNSHIP"];
const DAYS_OF_WEEK: { value: DayOfWeek; label: string }[] = [
  { value: "MON", label: "Mon" },
  { value: "TUE", label: "Tue" },
  { value: "WED", label: "Wed" },
  { value: "THU", label: "Thu" },
  { value: "FRI", label: "Fri" },
  { value: "SAT", label: "Sat" },
  { value: "SUN", label: "Sun" },
];
const ALL_DAYS: DayOfWeek[] = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"];
const WEEKDAYS: DayOfWeek[] = ["MON", "TUE", "WED", "THU", "FRI"];
const SORT_OPTIONS: { value: SortOption; field: string; direction: "asc" | "desc"; shortLabel: string }[] = [
  { value: "relevance", field: "Match Score", direction: "desc", shortLabel: "Match ↓" },
  { value: "newest", field: "Posted Date", direction: "desc", shortLabel: "Date ↓" },
  { value: "oldest", field: "Posted Date", direction: "asc", shortLabel: "Date ↑" },
  { value: "experience_asc", field: "Experience", direction: "asc", shortLabel: "Exp ↑" },
  { value: "experience_desc", field: "Experience", direction: "desc", shortLabel: "Exp ↓" },
];
const DATE_PRESETS: { key: "3d" | "7d" | "30d"; label: string; days: number }[] = [
  { key: "3d", label: "Last 3 days", days: 3 },
  { key: "7d", label: "Last 7 days", days: 7 },
  { key: "30d", label: "Last month", days: 30 },
];

const PAGE_SIZE = 20;
const THEME_KEY = "jobradar_theme";

function getUserStorageKey(kind: "saved_later" | "applied" | "hidden", userId?: string): string {
  return `jobradar_${kind}_v1_${userId || "guest"}`;
}

type FilterMenuKey =
  | "work_mode"
  | "seniority"
  | "employment"
  | "company"
  | "location"
  | "experience"
  | "date"
  | "sort"
  | null;

function formatLabel(val: string): string {
  return val
    .toLowerCase()
    .split("_")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

function formatLocation(loc?: LocationItem): string {
  if (!loc) return "";
  return [loc.city, loc.state, loc.country].filter(Boolean).join(", ");
}

function formatRelativeDate(iso?: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function toggleArrayItem<T>(arr: T[], item: T): T[] {
  return arr.includes(item) ? arr.filter((x) => x !== item) : [...arr, item];
}

function daysAgoIso(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() - days);
  return d.toISOString();
}

export function JobRadarWorkspace() {
  const [user, setUser] = useState<User | null>(null);
  const [savedViews, setSavedViews] = useState<SavedSearch[]>([]);
  const [activeViewId, setActiveViewId] = useState<string | null>(null);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  const [companies, setCompanies] = useState<Company[]>([]);
  const [locations, setLocations] = useState<LocationItem[]>([]);
  const [locationResults, setLocationResults] = useState<LocationItem[]>([]);
  const [locationQuery, setLocationQuery] = useState("");
  const [loadingLocations, setLoadingLocations] = useState(false);

  // Shared filter state
  const [isSemantic, setIsSemantic] = useState(true);
  const [query, setQuery] = useState("");
  const [selectedCompanies, setSelectedCompanies] = useState<string[]>([]);
  const [selectedLocations, setSelectedLocations] = useState<LocationItem[]>([]);
  const [selectedWorkModes, setSelectedWorkModes] = useState<WorkMode[]>([]);
  const [selectedSeniorities, setSelectedSeniorities] = useState<SeniorityLevel[]>([]);
  const [selectedEmploymentTypes, setSelectedEmploymentTypes] = useState<EmploymentType[]>([]);
  const [expMin, setExpMin] = useState<string>("");
  const [expMax, setExpMax] = useState<string>("");
  const [datePreset, setDatePreset] = useState<"3d" | "7d" | "30d" | "custom" | null>(null);
  const [dateFrom, setDateFrom] = useState<string>("");
  const [dateTo, setDateTo] = useState<string>("");
  const [sortBy, setSortBy] = useState<SortOption>("relevance");

  // Popover state
  const [openMenu, setOpenMenu] = useState<FilterMenuKey>(null);
  const filterBarRef = useRef<HTMLDivElement>(null);

  // Results, lazy loading & skeleton state
  const [results, setResults] = useState<JobSearchResult[]>([]);
  const [initialLoading, setInitialLoading] = useState(true);
  const [isFetching, setIsFetching] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const loadMoreRef = useRef<HTMLDivElement>(null);

  // Theme
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [adminMode, setAdminMode] = useState(false);
  const [showLogoutConfirm, setShowLogoutConfirm] = useState(false);

  // User-specific Bookmarks ("Save later"), Applied, & Hidden jobs
  const [specialView, setSpecialView] = useState<"bookmarks" | "applied" | "hidden" | null>(null);
  const [bookmarkedJobs, setBookmarkedJobs] = useState<Record<string, JobSearchResult>>({});
  const [appliedJobs, setAppliedJobs] = useState<Record<string, JobSearchResult>>({});
  const [hiddenJobs, setHiddenJobs] = useState<Record<string, JobSearchResult>>({});
  const [mobileCardMenuId, setMobileCardMenuId] = useState<string | null>(null);

  // Save / update view, delete confirmation, and UI-only alert modal
  const [isViewDirty, setIsViewDirty] = useState(false);
  const [showSaveBar, setShowSaveBar] = useState(false);
  const [viewName, setViewName] = useState("");
  const [savingView, setSavingView] = useState(false);
  const [updatingView, setUpdatingView] = useState(false);
  const [viewMenuId, setViewMenuId] = useState<string | null>(null);
  const [viewToDelete, setViewToDelete] = useState<SavedSearch | null>(null);
  const [deletingView, setDeletingView] = useState(false);
  const [alertModalView, setAlertModalView] = useState<SavedSearch | null>(null);
  const [alertsByViewId, setAlertsByViewId] = useState<Record<string, JobAlert>>({});
  const [alertDaysOfWeek, setAlertDaysOfWeek] = useState<DayOfWeek[]>(ALL_DAYS);
  const [alertTime, setAlertTime] = useState("09:00");
  const [alertMaxJobs, setAlertMaxJobs] = useState(5);
  const [savingAlert, setSavingAlert] = useState(false);
  const [deletingAlert, setDeletingAlert] = useState(false);
  const [alertError, setAlertError] = useState<string | null>(null);
  const [showAlertLogsModal, setShowAlertLogsModal] = useState(false);
  const [alertLogs, setAlertLogs] = useState<AlertDeliveryLogItem[]>([]);
  const [loadingAlertLogs, setLoadingAlertLogs] = useState(false);
  const [alertLogsError, setAlertLogsError] = useState<string | null>(null);
  const [alertLogsTitle, setAlertLogsTitle] = useState("Alert delivery logs");
  const [alertPreview, setAlertPreview] = useState<DigestPreviewResponse | null>(null);
  const [loadingAlertPreview, setLoadingAlertPreview] = useState(false);
  const [sendingAlertNow, setSendingAlertNow] = useState(false);
  const [alertSendResult, setAlertSendResult] = useState<string | null>(null);

  // Profile dropdown & modals
  const [profileMenuOpen, setProfileMenuOpen] = useState(false);
  const [showProfileModal, setShowProfileModal] = useState(false);
  const [profileUsername, setProfileUsername] = useState("");
  const [profileEmail, setProfileEmail] = useState("");
  const [profileSaving, setProfileSaving] = useState(false);
  const [profileError, setProfileError] = useState<string | null>(null);

  const [showPasswordModal, setShowPasswordModal] = useState(false);
  const [currentPwd, setCurrentPwd] = useState("");
  const [newPwd, setNewPwd] = useState("");
  const [pwdSaving, setPwdSaving] = useState(false);
  const [pwdError, setPwdError] = useState<string | null>(null);
  const [pwdSuccess, setPwdSuccess] = useState(false);

  const [failedLogos, setFailedLogos] = useState<Set<string>>(new Set());
  const skipNextAutoFilterRef = useRef(true);

  const companyMap = useMemo(() => new Map(companies.map((c) => [c.id, c])), [companies]);
  const locationMap = useMemo(() => new Map(locations.map((l) => [l.id, l])), [locations]);

  const computedPostedAfter = useMemo(() => {
    if (datePreset === "3d") return daysAgoIso(3);
    if (datePreset === "7d") return daysAgoIso(7);
    if (datePreset === "30d") return daysAgoIso(30);
    if (datePreset === "custom" && dateFrom) return new Date(`${dateFrom}T00:00:00`).toISOString();
    return null;
  }, [datePreset, dateFrom]);

  const computedPostedBefore = useMemo(() => {
    if (datePreset === "custom" && dateTo) return new Date(`${dateTo}T23:59:59`).toISOString();
    return null;
  }, [datePreset, dateTo]);

  const currentPayload: JobFilterPayload = useMemo(
    () => ({
      query: query.trim() || null,
      company_ids: selectedCompanies.length ? selectedCompanies : null,
      location_ids: selectedLocations.length ? selectedLocations.map((l) => l.id) : null,
      work_modes: selectedWorkModes.length ? selectedWorkModes : null,
      seniority_levels: selectedSeniorities.length ? selectedSeniorities : null,
      employment_types: selectedEmploymentTypes.length ? selectedEmploymentTypes : null,
      experience_min: expMin !== "" ? Number(expMin) : null,
      experience_max: expMax !== "" ? Number(expMax) : null,
      posted_after: computedPostedAfter,
      posted_before: computedPostedBefore,
      sort_by: sortBy,
      is_active: true,
      limit: PAGE_SIZE,
    }),
    [
      query,
      selectedCompanies,
      selectedLocations,
      selectedWorkModes,
      selectedSeniorities,
      selectedEmploymentTypes,
      expMin,
      expMax,
      computedPostedAfter,
      computedPostedBefore,
      sortBy,
    ]
  );

  const hasActiveFilters = Boolean(
    query.trim() ||
      selectedCompanies.length ||
      selectedLocations.length ||
      selectedWorkModes.length ||
      selectedSeniorities.length ||
      selectedEmploymentTypes.length ||
      expMin !== "" ||
      expMax !== "" ||
      datePreset !== null
  );

  useEffect(() => {
    const id = requestAnimationFrame(() => {
      try {
        const savedTheme = localStorage.getItem(THEME_KEY);
        if (savedTheme === "dark") {
          setTheme("dark");
          document.documentElement.classList.add("dark");
        } else {
          document.documentElement.classList.remove("dark");
        }
        setAdminMode(localStorage.getItem("jobradar_admin_mode") === "true");
      } catch {
        // ignore
      }
    });
    return () => cancelAnimationFrame(id);
  }, []);

  function toggleTheme() {
    setTheme((prev) => {
      const next = prev === "dark" ? "light" : "dark";
      if (next === "dark") document.documentElement.classList.add("dark");
      else document.documentElement.classList.remove("dark");
      try {
        localStorage.setItem(THEME_KEY, next);
      } catch {
        // ignore
      }
      return next;
    });
  }

  function toggleAdminMode() {
    setAdminMode((prev) => {
      const next = !prev;
      try {
        localStorage.setItem("jobradar_admin_mode", String(next));
      } catch {
        // ignore
      }
      return next;
    });
  }

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      const target = e.target as HTMLElement | null;
      if (filterBarRef.current && !filterBarRef.current.contains(target)) {
        setOpenMenu(null);
      }
      if (target && !target.closest("[data-card-menu]")) {
        setMobileCardMenuId(null);
      }
      if (target && !target.closest("[data-profile-menu]")) {
        setProfileMenuOpen(false);
      }
      if (target && !target.closest("[data-view-menu]")) {
        setViewMenuId(null);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const runSearch = useCallback(
    async (payload: JobFilterPayload, semanticMode: boolean, append = false) => {
      if (append) setLoadingMore(true);
      else setIsFetching(true);
      setError(null);
      try {
        const pagedPayload = { ...payload, limit: payload.limit ?? PAGE_SIZE };
        let fetched: JobSearchResult[];
        if (semanticMode && pagedPayload.query) {
          fetched = await searchJobsSemantic({ ...pagedPayload, min_similarity: 0.0 });
        } else {
          const jobs = await filterJobs(pagedPayload);
          fetched = jobs.map((job) => ({ job, similarity: null }));
        }

        if (append) {
          setResults((prev) => {
            const seen = new Set(prev.map((r) => r.job.id));
            const uniqueNext = fetched.filter((r) => !seen.has(r.job.id));
            return [...prev, ...uniqueNext];
          });
        } else {
          setResults(fetched);
        }
        setHasMore(fetched.length === (pagedPayload.limit ?? PAGE_SIZE));
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load jobs.");
      } finally {
        setIsFetching(false);
        setLoadingMore(false);
        setInitialLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    async function init() {
      let resolvedUserId: string | undefined;
      let loadedViews: SavedSearch[] = [];

      if (getAccessToken()) {
        try {
          const [me, views, savedList, appliedList, hiddenList, alertsList] = await Promise.all([
            fetchCurrentUser(),
            fetchSavedSearches(),
            fetchJobStates({ is_saved: true }),
            fetchJobStates({ is_applied: true }),
            fetchJobStates({ is_hidden: true }),
            fetchMyAlerts().catch(() => [] as JobAlert[]),
          ]);
          setUser(me);
          setSavedViews(views);
          loadedViews = views;
          resolvedUserId = me.id;
          const alertsMap: Record<string, JobAlert> = {};
          alertsList.forEach((a) => {
            alertsMap[a.saved_search_id] = a;
          });
          setAlertsByViewId(alertsMap);
          const savedMap: Record<string, JobSearchResult> = {};
          savedList.forEach(({ job }) => {
            savedMap[job.id] = { job, similarity: null };
          });
          setBookmarkedJobs(savedMap);
          const appliedMap: Record<string, JobSearchResult> = {};
          appliedList.forEach(({ job }) => {
            appliedMap[job.id] = { job, similarity: null };
          });
          setAppliedJobs(appliedMap);
          const hiddenMap: Record<string, JobSearchResult> = {};
          hiddenList.forEach(({ job }) => {
            hiddenMap[job.id] = { job, similarity: null };
          });
          setHiddenJobs(hiddenMap);
        } catch {
          clearTokens();
        }
      }

      if (!resolvedUserId) {
        try {
          const rawBookmarks = localStorage.getItem(getUserStorageKey("saved_later"));
          if (rawBookmarks) setBookmarkedJobs(JSON.parse(rawBookmarks) as Record<string, JobSearchResult>);
          const rawApplied = localStorage.getItem(getUserStorageKey("applied"));
          if (rawApplied) setAppliedJobs(JSON.parse(rawApplied) as Record<string, JobSearchResult>);
          const rawHidden = localStorage.getItem(getUserStorageKey("hidden"));
          if (rawHidden) setHiddenJobs(JSON.parse(rawHidden) as Record<string, JobSearchResult>);
        } catch {
          // ignore
        }
      }

      try {
        const [compList, locList] = await Promise.all([fetchCompanies(), fetchLocations()]);
        setCompanies(compList);
        setLocations(locList);
        setLocationResults(locList);
      } catch {
        // non-fatal
      }

      const requestedViewId =
        typeof window !== "undefined" ? new URLSearchParams(window.location.search).get("view") : null;
      const matchedView = requestedViewId ? loadedViews.find((v) => v.id === requestedViewId) : undefined;

      if (matchedView) {
        skipNextAutoFilterRef.current = true;
        setActiveViewId(matchedView.id);
        setIsSemantic(matchedView.is_semantic);
        setQuery(matchedView.filters.query || "");
        setSelectedCompanies(matchedView.filters.company_ids || []);
        setSelectedWorkModes(matchedView.filters.work_modes || []);
        setSelectedSeniorities(matchedView.filters.seniority_levels || []);
        setSelectedEmploymentTypes(matchedView.filters.employment_types || []);
        setExpMin(matchedView.filters.experience_min != null ? String(matchedView.filters.experience_min) : "");
        setExpMax(matchedView.filters.experience_max != null ? String(matchedView.filters.experience_max) : "");
        setSortBy(matchedView.filters.sort_by || "relevance");
        setIsFetching(true);
        try {
          const resp = await runSavedSearch(matchedView.id);
          setResults(resp.results);
        } catch (err) {
          setError(err instanceof Error ? err.message : "Failed to run saved view.");
        } finally {
          setIsFetching(false);
          setInitialLoading(false);
        }
      } else {
        await runSearch({ is_active: true, sort_by: "newest", limit: PAGE_SIZE }, false);
      }
    }
    init();
  }, [runSearch]);

  // Lazy load next page when sentinel enters viewport
  useEffect(() => {
    const el = loadMoreRef.current;
    if (!el || specialView || activeViewId || !hasMore || isFetching || loadingMore || initialLoading) {
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting) {
          runSearch({ ...currentPayload, skip: results.length, limit: PAGE_SIZE }, isSemantic, true);
        }
      },
      { rootMargin: "200px" }
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [
    specialView,
    activeViewId,
    hasMore,
    isFetching,
    loadingMore,
    initialLoading,
    results.length,
    currentPayload,
    isSemantic,
    runSearch,
  ]);

  useEffect(() => {
    const trimmed = locationQuery.trim();
    if (!trimmed) return;
    const timer = setTimeout(async () => {
      setLoadingLocations(true);
      try {
        const found = await fetchLocations(trimmed);
        setLocationResults(found);
        setLocations((prev) => {
          const merged = new Map(prev.map((l) => [l.id, l]));
          found.forEach((l) => merged.set(l.id, l));
          return Array.from(merged.values());
        });
      } catch {
        // ignore
      } finally {
        setLoadingLocations(false);
      }
    }, 250);
    return () => clearTimeout(timer);
  }, [locationQuery]);

  // Auto-apply filter & sort changes smoothly
  useEffect(() => {
    if (skipNextAutoFilterRef.current) {
      skipNextAutoFilterRef.current = false;
      return;
    }
    const timer = setTimeout(() => {
      setSpecialView(null);
      if (activeViewId) setIsViewDirty(true);
      runSearch(currentPayload, isSemantic);
    }, 200);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    selectedCompanies,
    selectedLocations,
    selectedWorkModes,
    selectedSeniorities,
    selectedEmploymentTypes,
    expMin,
    expMax,
    datePreset,
    dateFrom,
    dateTo,
    sortBy,
  ]);

  async function openAlertLogsModal(alertId?: string, viewName?: string) {
    setAlertLogsTitle(viewName ? `Delivery logs · ${viewName}` : "Alert delivery logs");
    setShowAlertLogsModal(true);
    setLoadingAlertLogs(true);
    setAlertLogsError(null);
    try {
      const logs = await fetchAlertLogs(alertId);
      setAlertLogs(logs);
    } catch (err) {
      setAlertLogsError(err instanceof Error ? err.message : "Failed to load delivery logs.");
    } finally {
      setLoadingAlertLogs(false);
    }
  }

  function openAlertModal(view: SavedSearch) {
    const existing = alertsByViewId[view.id];
    if (existing) {
      setAlertDaysOfWeek(existing.days_of_week?.length ? existing.days_of_week : ALL_DAYS);
      setAlertTime(existing.preferred_time || "09:00");
      setAlertMaxJobs(existing.max_jobs || 5);
    } else {
      setAlertDaysOfWeek(ALL_DAYS);
      setAlertTime("09:00");
      setAlertMaxJobs(5);
    }
    setAlertError(null);
    setAlertPreview(null);
    setAlertSendResult(null);
    setAlertModalView(view);
  }

  async function handleSendAlertNow() {
    if (!alertModalView) return;
    const existing = alertsByViewId[alertModalView.id];
    if (!existing) return;
    setSendingAlertNow(true);
    setAlertError(null);
    setAlertSendResult(null);
    try {
      const res = await sendAlertNow(existing.id);
      setAlertSendResult(res.message);
      if (res.sent_jobs > 0) {
        setAlertsByViewId((prev) => ({
          ...prev,
          [alertModalView.id]: { ...existing, last_sent_at: new Date().toISOString() },
        }));
      }
    } catch (err) {
      setAlertError(err instanceof Error ? err.message : "Failed to retrigger alert.");
    } finally {
      setSendingAlertNow(false);
    }
  }

  async function handlePreviewAlert() {
    if (!alertModalView) return;
    const existing = alertsByViewId[alertModalView.id];
    if (!existing) return;
    setLoadingAlertPreview(true);
    setAlertError(null);
    try {
      const preview = await previewAlertDigest(existing.id);
      setAlertPreview(preview);
    } catch (err) {
      setAlertError(err instanceof Error ? err.message : "Failed to preview digest.");
    } finally {
      setLoadingAlertPreview(false);
    }
  }

  function toggleAlertDay(day: DayOfWeek) {
    setAlertDaysOfWeek((prev) => {
      if (prev.includes(day)) {
        return prev.filter((d) => d !== day);
      }
      const nextSet = new Set([...prev, day]);
      return ALL_DAYS.filter((d) => nextSet.has(d));
    });
  }

  async function handleSaveAlert() {
    if (!alertModalView) return;
    if (alertDaysOfWeek.length === 0) {
      setAlertError("Select at least one day of the week.");
      return;
    }
    setSavingAlert(true);
    setAlertError(null);
    try {
      const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
      const saved = await upsertMyAlert({
        saved_search_id: alertModalView.id,
        days_of_week: alertDaysOfWeek,
        preferred_time: alertTime || "09:00",
        timezone: tz,
        max_jobs: alertMaxJobs,
        is_active: true,
      });
      setAlertsByViewId((prev) => ({ ...prev, [alertModalView.id]: saved }));
      setAlertModalView(null);
    } catch (err) {
      setAlertError(err instanceof Error ? err.message : "Failed to save alert schedule.");
    } finally {
      setSavingAlert(false);
    }
  }

  async function handleDeleteAlert() {
    if (!alertModalView) return;
    const existing = alertsByViewId[alertModalView.id];
    if (!existing) return;
    setDeletingAlert(true);
    setAlertError(null);
    try {
      await deleteMyAlert(existing.id);
      setAlertsByViewId((prev) => {
        const next = { ...prev };
        delete next[alertModalView.id];
        return next;
      });
      setAlertModalView(null);
    } catch (err) {
      setAlertError(err instanceof Error ? err.message : "Failed to remove alert.");
    } finally {
      setDeletingAlert(false);
    }
  }

  async function handleSelectSavedView(view: SavedSearch) {
    skipNextAutoFilterRef.current = true;
    setMobileNavOpen(false);
    setSpecialView(null);
    setIsViewDirty(false);
    setShowSaveBar(false);
    setViewMenuId(null);
    setActiveViewId(view.id);
    setIsSemantic(view.is_semantic);
    setQuery(view.filters.query || "");
    setSelectedCompanies(view.filters.company_ids || []);
    setSelectedWorkModes(view.filters.work_modes || []);
    setSelectedSeniorities(view.filters.seniority_levels || []);
    setSelectedEmploymentTypes(view.filters.employment_types || []);
    setExpMin(view.filters.experience_min != null ? String(view.filters.experience_min) : "");
    setExpMax(view.filters.experience_max != null ? String(view.filters.experience_max) : "");
    setSortBy(view.filters.sort_by || "relevance");
    setDatePreset(null);
    setDateFrom("");
    setDateTo("");
    const locIds = view.filters.location_ids || [];
    setSelectedLocations(locIds.map((id) => locationMap.get(id) || { id, country: id.slice(0, 8) }));
    setOpenMenu(null);

    setIsFetching(true);
    setError(null);
    try {
      const resp = await runSavedSearch(view.id);
      setResults(resp.results);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run saved view.");
    } finally {
      setIsFetching(false);
    }
  }

  function handleResetAll() {
    skipNextAutoFilterRef.current = true;
    setMobileNavOpen(false);
    setSpecialView(null);
    setIsViewDirty(false);
    setActiveViewId(null);
    setQuery("");
    setSelectedCompanies([]);
    setSelectedLocations([]);
    setSelectedWorkModes([]);
    setSelectedSeniorities([]);
    setSelectedEmploymentTypes([]);
    setExpMin("");
    setExpMax("");
    setDatePreset(null);
    setDateFrom("");
    setDateTo("");
    setSortBy("relevance");
    setOpenMenu(null);
    setShowSaveBar(false);
    runSearch({ is_active: true, sort_by: "newest", limit: 50 }, false);
  }

  async function handleSaveView() {
    if (!user || !viewName.trim()) return;
    setSavingView(true);
    setError(null);
    try {
      const created = await createSavedSearch({
        name: viewName.trim(),
        is_semantic: isSemantic && Boolean(query.trim()),
        filters: currentPayload,
        min_similarity: 0.0,
      });
      setSavedViews((prev) => [created, ...prev]);
      setActiveViewId(created.id);
      setIsViewDirty(false);
      setViewName("");
      setShowSaveBar(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save view.");
    } finally {
      setSavingView(false);
    }
  }

  async function handleUpdateActiveView() {
    if (!user || !activeViewId) return;
    setUpdatingView(true);
    setError(null);
    try {
      const updated = await updateSavedSearch(activeViewId, {
        is_semantic: isSemantic && Boolean(query.trim()),
        filters: currentPayload,
        min_similarity: 0.0,
      });
      setSavedViews((prev) => prev.map((v) => (v.id === updated.id ? updated : v)));
      setIsViewDirty(false);
      setShowSaveBar(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update view.");
    } finally {
      setUpdatingView(false);
    }
  }

  function handleToggleBookmark(item: JobSearchResult) {
    const nextSaved = !bookmarkedJobs[item.job.id];
    setBookmarkedJobs((prev) => {
      const next = { ...prev };
      if (!nextSaved) delete next[item.job.id];
      else next[item.job.id] = item;
      if (!user) {
        try {
          localStorage.setItem(getUserStorageKey("saved_later"), JSON.stringify(next));
        } catch {
          // ignore
        }
      }
      return next;
    });
    if (user) {
      upsertJobState(item.job.id, { is_saved: nextSaved }).catch(() => {
        setError("Failed to sync 'Save later' state.");
      });
    }
  }

  function handleToggleApplied(item: JobSearchResult) {
    const nextApplied = !appliedJobs[item.job.id];
    setAppliedJobs((prev) => {
      const next = { ...prev };
      if (!nextApplied) delete next[item.job.id];
      else next[item.job.id] = item;
      if (!user) {
        try {
          localStorage.setItem(getUserStorageKey("applied"), JSON.stringify(next));
        } catch {
          // ignore
        }
      }
      return next;
    });
    if (user) {
      upsertJobState(item.job.id, { is_applied: nextApplied }).catch(() => {
        setError("Failed to sync 'Applied' state.");
      });
    }
  }

  function handleToggleHidden(item: JobSearchResult) {
    const nextHidden = !hiddenJobs[item.job.id];
    setHiddenJobs((prev) => {
      const next = { ...prev };
      if (!nextHidden) delete next[item.job.id];
      else next[item.job.id] = item;
      if (!user) {
        try {
          localStorage.setItem(getUserStorageKey("hidden"), JSON.stringify(next));
        } catch {
          // ignore
        }
      }
      return next;
    });
    if (user) {
      upsertJobState(item.job.id, { is_hidden: nextHidden }).catch(() => {
        setError("Failed to sync 'Hide job' state.");
      });
    }
  }

  async function handleConfirmDeleteView() {
    if (!viewToDelete) return;
    setDeletingView(true);
    try {
      await deleteSavedSearch(viewToDelete.id);
      setSavedViews((prev) => prev.filter((v) => v.id !== viewToDelete.id));
      if (activeViewId === viewToDelete.id) handleResetAll();
      setViewToDelete(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete view.");
    } finally {
      setDeletingView(false);
    }
  }

  function handleCopyLink(jobId: string, url: string) {
    navigator.clipboard?.writeText(url);
    setCopiedId(jobId);
    setTimeout(() => setCopiedId(null), 1500);
  }

  function handleSignOut() {
    clearTokens();
    setUser(null);
    setSavedViews([]);
    setBookmarkedJobs({});
    setAppliedJobs({});
    setHiddenJobs({});
    setActiveViewId(null);
    setSpecialView(null);
    setProfileMenuOpen(false);
    setMobileNavOpen(false);
  }

  async function handleSaveProfile(e: React.FormEvent) {
    e.preventDefault();
    setProfileSaving(true);
    setProfileError(null);
    try {
      const updated = await updateProfile({
        username: profileUsername.trim(),
        email: profileEmail.trim(),
      });
      setUser(updated);
      setShowProfileModal(false);
    } catch (err) {
      setProfileError(err instanceof Error ? err.message : "Failed to update profile.");
    } finally {
      setProfileSaving(false);
    }
  }

  async function handleChangePassword(e: React.FormEvent) {
    e.preventDefault();
    setPwdSaving(true);
    setPwdError(null);
    setPwdSuccess(false);
    try {
      await changePassword(currentPwd, newPwd);
      setPwdSuccess(true);
      setCurrentPwd("");
      setNewPwd("");
      setTimeout(() => {
        setShowPasswordModal(false);
        setPwdSuccess(false);
      }, 1000);
    } catch (err) {
      setPwdError(err instanceof Error ? err.message : "Failed to change password.");
    } finally {
      setPwdSaving(false);
    }
  }

  const bookmarkCount = useMemo(
    () => Object.values(bookmarkedJobs).filter(({ job }) => !hiddenJobs[job.id]).length,
    [bookmarkedJobs, hiddenJobs]
  );
  const appliedCount = useMemo(
    () => Object.values(appliedJobs).filter(({ job }) => !hiddenJobs[job.id]).length,
    [appliedJobs, hiddenJobs]
  );
  const hiddenCount = Object.keys(hiddenJobs).length;

  const visibleResults = useMemo(() => {
    if (specialView === "hidden") return Object.values(hiddenJobs);
    const sourceList =
      specialView === "bookmarks"
        ? Object.values(bookmarkedJobs)
        : specialView === "applied"
          ? Object.values(appliedJobs)
          : results;
    return sourceList.filter(({ job }) => !hiddenJobs[job.id]);
  }, [specialView, bookmarkedJobs, appliedJobs, hiddenJobs, results]);

  const dateFilterLabel = useMemo(() => {
    if (datePreset === "3d") return "Last 3 days";
    if (datePreset === "7d") return "Last 7 days";
    if (datePreset === "30d") return "Last month";
    if (datePreset === "custom" && (dateFrom || dateTo)) return "Custom date";
    return "Date";
  }, [datePreset, dateFrom, dateTo]);

  const activeView = savedViews.find((v) => v.id === activeViewId) || null;

  function renderSidebarContent() {
    return (
      <>
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
          <div className="mb-6 flex items-center justify-between px-2">
            <Link href="/" onClick={handleResetAll} className="flex items-center gap-2.5">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900">
                <Radar className="h-4 w-4" />
              </span>
              <span className="text-base font-bold tracking-tight text-slate-900 dark:text-slate-100">JobRadar</span>
              <span className="rounded-full bg-blue-50 px-2 py-0.5 text-[10px] font-semibold text-blue-600 dark:bg-blue-950 dark:text-blue-300">
                AI
              </span>
            </Link>
            <button
              type="button"
              onClick={() => setMobileNavOpen(false)}
              className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800 md:hidden"
              aria-label="Close navigation"
            >
              <X className="h-5 w-5" />
            </button>
          </div>

          {/* Save later & Applied pinned at top */}
          <div className="mb-3 space-y-1">
            <button
              type="button"
              onClick={() => {
                setSpecialView("bookmarks");
                setActiveViewId(null);
                setIsViewDirty(false);
                setOpenMenu(null);
                setMobileNavOpen(false);
              }}
              className={`flex w-full items-center justify-between rounded-xl px-3 py-2 text-sm font-semibold transition ${
                specialView === "bookmarks"
                  ? "bg-amber-50 text-amber-900 ring-1 ring-amber-200 dark:bg-amber-950/50 dark:text-amber-200 dark:ring-amber-800"
                  : "bg-slate-50 text-slate-700 hover:bg-amber-50/60 dark:bg-slate-800/60 dark:text-slate-200 dark:hover:bg-slate-800"
              }`}
            >
              <span className="flex items-center gap-2.5">
                <Bookmark
                  className={`h-4 w-4 ${specialView === "bookmarks" ? "fill-amber-500 text-amber-600" : "text-amber-600"}`}
                />
                Save later
              </span>
              {bookmarkCount > 0 && (
                <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-800 dark:bg-amber-900/60 dark:text-amber-200">
                  {bookmarkCount}
                </span>
              )}
            </button>

            <button
              type="button"
              onClick={() => {
                setSpecialView("applied");
                setActiveViewId(null);
                setIsViewDirty(false);
                setOpenMenu(null);
                setMobileNavOpen(false);
              }}
              className={`flex w-full items-center justify-between rounded-xl px-3 py-2 text-sm font-semibold transition ${
                specialView === "applied"
                  ? "bg-emerald-50 text-emerald-900 ring-1 ring-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-200 dark:ring-emerald-800"
                  : "bg-slate-50 text-slate-700 hover:bg-emerald-50/60 dark:bg-slate-800/60 dark:text-slate-200 dark:hover:bg-slate-800"
              }`}
            >
              <span className="flex items-center gap-2.5">
                <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                Applied
              </span>
              {appliedCount > 0 && (
                <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
                  {appliedCount}
                </span>
              )}
            </button>
          </div>

          <div className="mb-2 px-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Views
          </div>
          <nav className="space-y-1">
            <button
              type="button"
              onClick={handleResetAll}
              className={`flex w-full items-center justify-between rounded-xl px-3 py-2 text-sm font-medium transition ${
                !specialView && activeViewId === null
                  ? "bg-blue-50/80 text-slate-900"
                  : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              <span className="flex items-center gap-2.5">
                <Briefcase className="h-4 w-4" />
                All Jobs
              </span>
            </button>

            {savedViews.map((view) => (
              <div
                key={view.id}
                data-view-menu
                className={`relative flex items-center justify-between rounded-xl px-3 py-2 text-sm font-medium transition ${
                  activeViewId === view.id
                    ? "bg-blue-50/80 text-slate-900 dark:bg-blue-950/60 dark:text-slate-100"
                    : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
                }`}
              >
                <button
                  type="button"
                  onClick={() => handleSelectSavedView(view)}
                  className="flex flex-1 items-center gap-2.5 truncate text-left"
                >
                  {view.is_semantic ? (
                    <Sparkles className="h-4 w-4 shrink-0 text-blue-600" />
                  ) : (
                    <Bookmark className="h-4 w-4 shrink-0 text-slate-400" />
                  )}
                  <span className="truncate">{view.name}</span>
                </button>
                {alertsByViewId[view.id]?.is_active && (
                  <Bell className="mr-1 h-3.5 w-3.5 shrink-0 text-amber-500" />
                )}
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    setViewMenuId((prev) => (prev === view.id ? null : view.id));
                  }}
                  title="View options"
                  className="ml-1 rounded p-1 text-slate-400 hover:bg-slate-200/70 hover:text-slate-700"
                >
                  <MoreHorizontal className="h-4 w-4" />
                </button>

                {viewMenuId === view.id && (
                  <div className="absolute right-2 top-9 z-40 w-44 rounded-xl border border-slate-200 bg-white p-1 shadow-lg">
                    <button
                      type="button"
                      onClick={() => {
                        setViewMenuId(null);
                        openAlertModal(view);
                      }}
                      className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      <Bell className="h-3.5 w-3.5 text-blue-600" /> Create job alert
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setViewMenuId(null);
                        setViewToDelete(view);
                      }}
                      className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs font-medium text-red-600 hover:bg-red-50"
                    >
                      <Trash2 className="h-3.5 w-3.5" /> Delete view
                    </button>
                  </div>
                )}
              </div>
            ))}
          </nav>

          {!user && (
            <div className="mt-6 rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
              Sign in to save your multi-value filters as reusable views.
            </div>
          )}
        </div>

        {/* Bottom Profile & Dropdown Menu (Order: Update profile, Change password, Hidden jobs, Theme, Sign out) */}
        <div data-profile-menu className="relative mt-3 shrink-0 border-t border-slate-100 pt-3 dark:border-slate-800">
          {user ? (
            <>
              {profileMenuOpen && (
                <div className="absolute bottom-16 left-0 right-0 z-40 rounded-2xl border border-slate-200 bg-white p-1.5 shadow-xl dark:border-slate-700 dark:bg-slate-900">
                  <div className="border-b border-slate-100 px-2.5 py-2 dark:border-slate-800">
                    <p className="text-[11px] text-slate-400">Signed in as</p>
                    <p className="truncate text-xs font-semibold text-slate-900 dark:text-slate-100">{user.username}</p>
                  </div>
                  <div className="py-1">
                    <button
                      type="button"
                      onClick={() => {
                        setProfileUsername(user.username);
                        setProfileEmail(user.email);
                        setProfileError(null);
                        setProfileMenuOpen(false);
                        setShowProfileModal(true);
                      }}
                      className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-slate-800"
                    >
                      <UserIcon className="h-3.5 w-3.5 text-slate-500 dark:text-slate-400" />
                      Update profile
                    </button>
                    <Link
                      href="/onboarding"
                      onClick={() => {
                        setProfileMenuOpen(false);
                        setMobileNavOpen(false);
                      }}
                      className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-slate-800"
                    >
                      <Sparkles className="h-3.5 w-3.5 text-blue-500" />
                      Career preferences
                    </Link>
                    <button
                      type="button"
                      onClick={() => {
                        setCurrentPwd("");
                        setNewPwd("");
                        setPwdError(null);
                        setPwdSuccess(false);
                        setProfileMenuOpen(false);
                        setShowPasswordModal(true);
                      }}
                      className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-slate-800"
                    >
                      <KeyRound className="h-3.5 w-3.5 text-slate-500 dark:text-slate-400" />
                      Change password
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setSpecialView("hidden");
                        setActiveViewId(null);
                        setIsViewDirty(false);
                        setOpenMenu(null);
                        setProfileMenuOpen(false);
                        setMobileNavOpen(false);
                      }}
                      className="flex w-full items-center justify-between rounded-xl px-2.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-slate-800"
                    >
                      <span className="flex items-center gap-2">
                        <EyeOff className="h-3.5 w-3.5 text-slate-500 dark:text-slate-400" />
                        Hidden jobs
                      </span>
                      {hiddenCount > 0 && (
                        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-700 dark:bg-slate-800 dark:text-slate-200">
                          {hiddenCount}
                        </span>
                      )}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setProfileMenuOpen(false);
                        setMobileNavOpen(false);
                        openAlertLogsModal();
                      }}
                      className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-slate-800"
                    >
                      <Bell className="h-3.5 w-3.5 text-slate-500 dark:text-slate-400" />
                      Alert delivery logs
                    </button>
                    <button
                      type="button"
                      onClick={toggleTheme}
                      className="flex w-full items-center justify-between rounded-xl px-2.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-slate-800"
                    >
                      <span className="flex items-center gap-2">
                        {theme === "dark" ? (
                          <Sun className="h-3.5 w-3.5 text-amber-500" />
                        ) : (
                          <Moon className="h-3.5 w-3.5 text-slate-500" />
                        )}
                        {theme === "dark" ? "Light theme" : "Dark theme"}
                      </span>
                    </button>
                    {user.is_superuser && (
                      <>
                        <button
                          type="button"
                          onClick={toggleAdminMode}
                          className="flex w-full items-center justify-between rounded-xl px-2.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-slate-800"
                        >
                          <span className="flex items-center gap-2">
                            <ShieldCheck className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
                            Is admin mode on
                          </span>
                          <span
                            className={`inline-flex h-4 w-7 items-center rounded-full p-0.5 transition ${
                              adminMode ? "bg-indigo-600" : "bg-slate-300 dark:bg-slate-700"
                            }`}
                          >
                            <span
                              className={`h-3 w-3 rounded-full bg-white transition ${
                                adminMode ? "translate-x-3" : "translate-x-0"
                              }`}
                            />
                          </span>
                        </button>
                        {adminMode && (
                          <Link
                            href="/admin"
                            onClick={() => {
                              setProfileMenuOpen(false);
                              setMobileNavOpen(false);
                            }}
                            className="flex w-full items-center gap-2 rounded-xl bg-indigo-50/80 px-2.5 py-2 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 dark:bg-indigo-950/60 dark:text-indigo-300 dark:hover:bg-indigo-900/60"
                          >
                            <ShieldCheck className="h-3.5 w-3.5" />
                            Admin &amp; Scraper Dashboard
                          </Link>
                        )}
                      </>
                    )}
                  </div>
                  <div className="border-t border-slate-100 pt-1 dark:border-slate-800">
                    <button
                      type="button"
                      onClick={() => {
                        setProfileMenuOpen(false);
                        setShowLogoutConfirm(true);
                      }}
                      className="flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-xs font-medium text-red-600 hover:bg-red-50 dark:hover:bg-red-950/50"
                    >
                      <LogOut className="h-3.5 w-3.5" />
                      Sign out
                    </button>
                  </div>
                </div>
              )}

              <button
                type="button"
                onClick={() => setProfileMenuOpen((prev) => !prev)}
                className="flex w-full items-center justify-between rounded-xl px-2 py-2 text-left transition hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                <div className="flex items-center gap-2.5 overflow-hidden">
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-slate-900 text-xs font-semibold text-white uppercase dark:bg-slate-100 dark:text-slate-900">
                    {user.username.slice(0, 2)}
                  </span>
                  <div className="truncate">
                    <p className="truncate text-sm font-medium text-slate-900 dark:text-slate-100">{user.username}</p>
                    <p className="truncate text-xs text-slate-500 dark:text-slate-400">{user.email}</p>
                  </div>
                </div>
                <ChevronUp
                  className={`h-4 w-4 shrink-0 text-slate-400 transition-transform ${
                    profileMenuOpen ? "rotate-180" : ""
                  }`}
                />
              </button>
            </>
          ) : (
            <div className="flex flex-col gap-2">
              <button
                type="button"
                onClick={toggleTheme}
                className="flex w-full items-center justify-between rounded-xl px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
              >
                <span className="flex items-center gap-2">
                  {theme === "dark" ? (
                    <Sun className="h-3.5 w-3.5 text-amber-500" />
                  ) : (
                    <Moon className="h-3.5 w-3.5 text-slate-500" />
                  )}
                  {theme === "dark" ? "Light theme" : "Dark theme"}
                </span>
              </button>
              {hiddenCount > 0 && (
                <button
                  type="button"
                  onClick={() => {
                    setSpecialView("hidden");
                    setActiveViewId(null);
                    setIsViewDirty(false);
                    setOpenMenu(null);
                    setMobileNavOpen(false);
                  }}
                  className="flex w-full items-center justify-between rounded-xl px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100"
                >
                  <span className="flex items-center gap-2">
                    <EyeOff className="h-3.5 w-3.5" /> Hidden jobs
                  </span>
                  <span className="rounded-full bg-slate-200 px-2 py-0.5 text-[10px] font-semibold">
                    {hiddenCount}
                  </span>
                </button>
              )}
              <Link
                href="/login"
                className="flex items-center justify-center gap-2 rounded-xl bg-slate-900 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800"
              >
                <UserIcon className="h-4 w-4" /> Sign in
              </Link>
              <Link
                href="/signup"
                className="flex items-center justify-center rounded-xl border border-slate-200 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                Create account
              </Link>
            </div>
          )}
        </div>
      </>
    );
  }

  return (
    <div className="flex h-screen overflow-hidden bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      {/* Desktop Fixed Left Sidebar */}
      <aside className="hidden h-screen w-64 shrink-0 flex-col justify-between border-r border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900 md:flex">
        {renderSidebarContent()}
      </aside>

      {/* Mobile Slide-Over Sidebar Drawer */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div
            className="fixed inset-0 bg-slate-900/40"
            onClick={() => setMobileNavOpen(false)}
          />
          <aside className="relative z-10 flex h-full w-72 max-w-[85vw] flex-col justify-between bg-white p-4 shadow-xl dark:bg-slate-900">
            {renderSidebarContent()}
          </aside>
        </div>
      )}

      {/* Scrollable Right Panel (overflow-y-scroll prevents horizontal shift when 0 jobs vs 50 jobs) */}
      <main className="h-screen flex-1 overflow-y-scroll overflow-x-hidden px-4 pt-0 pb-28 sm:px-8">
        <div className="mx-auto w-full max-w-5xl">
          {/* Mobile Top Navbar */}
          <div className="flex items-center justify-between border-b border-slate-200 py-3 dark:border-slate-800 md:hidden">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-2.5 py-2 text-xs font-medium text-slate-700 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
              aria-label="Open menu"
            >
              <Menu className="h-4 w-4" />
              <span>Menu</span>
            </button>
            <Link href="/" onClick={handleResetAll} className="flex items-center gap-2">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900">
                <Radar className="h-3.5 w-3.5" />
              </span>
              <span className="text-sm font-bold tracking-tight text-slate-900 dark:text-slate-100">JobRadar</span>
            </Link>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={toggleTheme}
                aria-label="Toggle theme"
                className="rounded-xl border border-slate-200 bg-white p-2 text-slate-600 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300"
              >
                {theme === "dark" ? <Sun className="h-3.5 w-3.5 text-amber-400" /> : <Moon className="h-3.5 w-3.5" />}
              </button>
              {user ? (
                <span className="flex h-7 w-7 items-center justify-center rounded-full bg-slate-900 text-[10px] font-semibold text-white uppercase dark:bg-slate-100 dark:text-slate-900">
                  {user.username.slice(0, 2)}
                </span>
              ) : (
                <Link
                  href="/login"
                  className="rounded-xl bg-slate-900 px-3 py-1.5 text-xs font-medium text-white dark:bg-slate-100 dark:text-slate-900"
                >
                  Sign in
                </Link>
              )}
            </div>
          </div>

          {/* Header */}
          <header className="mt-4 mb-2 flex min-h-[44px] flex-wrap items-center justify-between gap-2">
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h1 className="truncate text-xl font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                  {specialView === "bookmarks"
                    ? "Save later"
                    : specialView === "applied"
                      ? "Applied Jobs"
                      : specialView === "hidden"
                        ? "Hidden Jobs"
                        : activeView
                          ? activeView.name
                          : "JobRadar Feed"}
                </h1>
                <Loader2
                  className={`h-4 w-4 shrink-0 text-blue-600 transition-opacity ${
                    isFetching && !initialLoading ? "animate-spin opacity-100" : "opacity-0"
                  }`}
                />
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {visibleResults.length} {visibleResults.length === 1 ? "role" : "roles"} matching your filters
              </p>
            </div>

            {activeView && (
              <button
                type="button"
                onClick={() => openAlertModal(activeView)}
                className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium shadow-xs transition ${
                  alertsByViewId[activeView.id]?.is_active
                    ? "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-800 dark:bg-amber-950/60 dark:text-amber-200"
                    : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
                }`}
              >
                <Bell className="h-3.5 w-3.5" />
                {alertsByViewId[activeView.id]?.is_active ? "Alert scheduled" : "Schedule job alert"}
              </button>
            )}
          </header>

          {/* Sticky Search Bar + Filter Pills (flush at top=0 with zero gap) */}
          <div className="sticky top-0 z-20 -mx-4 mb-4 border-b border-slate-200/70 bg-slate-50/95 px-4 pt-3 pb-3 backdrop-blur-xs dark:border-slate-800 dark:bg-slate-950/95 sm:-mx-8 sm:px-8 sm:pt-4">
          {/* Compact Search Bar + Helper Hint */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setSpecialView(null);
              if (activeViewId) setIsViewDirty(true);
              setOpenMenu(null);
              runSearch(currentPayload, isSemantic);
            }}
            className="mb-3"
          >
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input
                  type="text"
                  value={query}
                  onChange={(e) => {
                    setQuery(e.target.value);
                    if (activeViewId) setIsViewDirty(true);
                  }}
                  placeholder={
                    isSemantic
                      ? "e.g. Backend or fullstack engineer with Java, Python, and cloud microservices"
                      : 'e.g. "Python" or "Cloud FullStack"'
                  }
                  className="w-full rounded-xl border border-slate-200 bg-white py-2.5 pl-10 pr-3 text-sm text-slate-900 placeholder-slate-400 shadow-xs outline-none focus:border-slate-900 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100 dark:focus:border-slate-400"
                />
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setIsSemantic((prev) => !prev);
                    if (activeViewId) setIsViewDirty(true);
                  }}
                  title="Toggle between Semantic AI matching and exact Keyword matching"
                  className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2.5 text-xs font-semibold shadow-xs transition ${
                    isSemantic
                      ? "border-blue-200 bg-blue-50 text-blue-700 dark:border-blue-800 dark:bg-blue-950/60 dark:text-blue-300"
                      : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800"
                  }`}
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  {isSemantic ? "Semantic: ON" : "Keyword"}
                </button>

                <button
                  type="submit"
                  className="rounded-xl bg-slate-900 px-4 py-2.5 text-xs font-semibold text-white shadow-xs transition hover:bg-slate-800 dark:bg-slate-100 dark:text-slate-900 dark:hover:bg-white"
                >
                  Search
                </button>
              </div>
            </div>

            <p className="mt-1.5 px-1 text-[11px] text-slate-500 dark:text-slate-400">
              {isSemantic ? (
                <>
                  <span className="font-medium text-blue-700">Semantic mode:</span> Matches meaning &amp; skills across
                  job descriptions — try{" "}
                  <span className="italic text-slate-600">
                    &ldquo;Backend or fullstack software engineer with Python, Java, and cloud&rdquo;
                  </span>
                  .
                </>
              ) : (
                <>
                  <span className="font-medium text-slate-700">Keyword mode:</span> Matches exact text inside job title
                  or description — try <span className="italic text-slate-600">&ldquo;Python&rdquo;</span> or{" "}
                  <span className="italic text-slate-600">&ldquo;FullStack&rdquo;</span>.
                </>
              )}
            </p>
          </form>

          {/* Stitch-Style Compact Horizontal Filter Pills + Sort + Date */}
          <div ref={filterBarRef} className="relative flex flex-wrap items-start justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              {/* Work Mode Dropdown */}
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setOpenMenu((m) => (m === "work_mode" ? null : "work_mode"))}
                  className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium shadow-xs transition ${
                    selectedWorkModes.length
                      ? "border-slate-900 bg-slate-900 text-white dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
                  }`}
                >
                  Work Mode {selectedWorkModes.length > 0 && `(${selectedWorkModes.length})`}
                  <ChevronDown className="h-3.5 w-3.5 opacity-70" />
                </button>
                {openMenu === "work_mode" && (
                  <div className="absolute left-0 z-30 mt-1.5 w-48 rounded-xl border border-slate-200 bg-white p-2 shadow-lg dark:border-slate-700 dark:bg-slate-900">
                    {WORK_MODES.map((mode) => (
                      <label
                        key={mode}
                        className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-xs hover:bg-slate-50 dark:hover:bg-slate-800"
                      >
                        <input
                          type="checkbox"
                          checked={selectedWorkModes.includes(mode)}
                          onChange={() => setSelectedWorkModes((prev) => toggleArrayItem(prev, mode))}
                          className="rounded border-slate-300"
                        />
                        <span>{formatLabel(mode)}</span>
                      </label>
                    ))}
                  </div>
                )}
              </div>

              {/* Seniority Dropdown */}
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setOpenMenu((m) => (m === "seniority" ? null : "seniority"))}
                  className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium shadow-xs transition ${
                    selectedSeniorities.length
                      ? "border-slate-900 bg-slate-900 text-white dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
                  }`}
                >
                  Seniority {selectedSeniorities.length > 0 && `(${selectedSeniorities.length})`}
                  <ChevronDown className="h-3.5 w-3.5 opacity-70" />
                </button>
                {openMenu === "seniority" && (
                  <div className="absolute left-0 z-30 mt-1.5 w-48 rounded-xl border border-slate-200 bg-white p-2 shadow-lg dark:border-slate-700 dark:bg-slate-900">
                    {SENIORITY_LEVELS.map((lvl) => (
                      <label
                        key={lvl}
                        className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-xs hover:bg-slate-50 dark:hover:bg-slate-800"
                      >
                        <input
                          type="checkbox"
                          checked={selectedSeniorities.includes(lvl)}
                          onChange={() => setSelectedSeniorities((prev) => toggleArrayItem(prev, lvl))}
                          className="rounded border-slate-300"
                        />
                        <span>{formatLabel(lvl)}</span>
                      </label>
                    ))}
                  </div>
                )}
              </div>

              {/* Employment Type Dropdown */}
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setOpenMenu((m) => (m === "employment" ? null : "employment"))}
                  className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium shadow-xs transition ${
                    selectedEmploymentTypes.length
                      ? "border-slate-900 bg-slate-900 text-white dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
                  }`}
                >
                  Employment {selectedEmploymentTypes.length > 0 && `(${selectedEmploymentTypes.length})`}
                  <ChevronDown className="h-3.5 w-3.5 opacity-70" />
                </button>
                {openMenu === "employment" && (
                  <div className="absolute left-0 z-30 mt-1.5 w-48 rounded-xl border border-slate-200 bg-white p-2 shadow-lg dark:border-slate-700 dark:bg-slate-900">
                    {EMPLOYMENT_TYPES.map((emp) => (
                      <label
                        key={emp}
                        className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-xs hover:bg-slate-50 dark:hover:bg-slate-800"
                      >
                        <input
                          type="checkbox"
                          checked={selectedEmploymentTypes.includes(emp)}
                          onChange={() => setSelectedEmploymentTypes((prev) => toggleArrayItem(prev, emp))}
                          className="rounded border-slate-300"
                        />
                        <span>{formatLabel(emp)}</span>
                      </label>
                    ))}
                  </div>
                )}
              </div>

              {/* Company Dropdown */}
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setOpenMenu((m) => (m === "company" ? null : "company"))}
                  className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium shadow-xs transition ${
                    selectedCompanies.length
                      ? "border-slate-900 bg-slate-900 text-white dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
                  }`}
                >
                  Company {selectedCompanies.length > 0 && `(${selectedCompanies.length})`}
                  <ChevronDown className="h-3.5 w-3.5 opacity-70" />
                </button>
                {openMenu === "company" && (
                  <div className="absolute left-0 z-30 mt-1.5 max-h-60 w-56 overflow-y-auto rounded-xl border border-slate-200 bg-white p-2 shadow-lg dark:border-slate-700 dark:bg-slate-900">
                    {companies.length === 0 ? (
                      <p className="px-2 py-1.5 text-xs text-slate-400">No companies</p>
                    ) : (
                      companies.map((c) => (
                        <label
                          key={c.id}
                          className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-xs hover:bg-slate-50 dark:hover:bg-slate-800"
                        >
                          <input
                            type="checkbox"
                            checked={selectedCompanies.includes(c.id)}
                            onChange={() => setSelectedCompanies((prev) => toggleArrayItem(prev, c.id))}
                            className="rounded border-slate-300"
                          />
                          <span className="truncate">{c.name}</span>
                        </label>
                      ))
                    )}
                  </div>
                )}
              </div>

              {/* Location Searchable Dropdown */}
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setOpenMenu((m) => (m === "location" ? null : "location"))}
                  className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium shadow-xs transition ${
                    selectedLocations.length
                      ? "border-slate-900 bg-slate-900 text-white dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
                  }`}
                >
                  Location {selectedLocations.length > 0 && `(${selectedLocations.length})`}
                  <ChevronDown className="h-3.5 w-3.5 opacity-70" />
                </button>
                {openMenu === "location" && (
                  <div className="absolute left-0 z-30 mt-1.5 w-72 rounded-xl border border-slate-200 bg-white p-2.5 shadow-lg">
                    <input
                      type="text"
                      autoFocus
                      value={locationQuery}
                      onChange={(e) => setLocationQuery(e.target.value)}
                      placeholder="Search country, state, or city..."
                      className="mb-2 w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs outline-none focus:border-slate-900"
                    />
                    {selectedLocations.length > 0 && (
                      <div className="mb-2 flex flex-wrap gap-1">
                        {selectedLocations.map((loc) => (
                          <span
                            key={loc.id}
                            className="inline-flex items-center gap-1 rounded-md bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-blue-700"
                          >
                            {formatLocation(loc)}
                            <button
                              type="button"
                              onClick={() => setSelectedLocations((prev) => prev.filter((x) => x.id !== loc.id))}
                            >
                              <X className="h-3 w-3" />
                            </button>
                          </span>
                        ))}
                      </div>
                    )}
                    <div className="h-48 overflow-y-auto">
                      {loadingLocations ? (
                        <p className="px-2 py-2 text-xs text-slate-400">Searching...</p>
                      ) : (locationQuery.trim() ? locationResults : locations).length === 0 ? (
                        <p className="px-2 py-2 text-xs text-slate-400">No matching locations</p>
                      ) : (
                        (locationQuery.trim() ? locationResults : locations)
                          .filter((l) => !selectedLocations.some((s) => s.id === l.id))
                          .slice(0, 25)
                          .map((loc) => (
                            <button
                              key={loc.id}
                              type="button"
                              onClick={() => setSelectedLocations((prev) => [...prev, loc])}
                              className="block w-full rounded-lg px-2 py-1.5 text-left text-xs hover:bg-slate-50"
                            >
                              {formatLocation(loc)}
                            </button>
                          ))
                      )}
                    </div>
                  </div>
                )}
              </div>

              {/* Experience Dropdown */}
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setOpenMenu((m) => (m === "experience" ? null : "experience"))}
                  className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium shadow-xs transition ${
                    expMin !== "" || expMax !== ""
                      ? "border-slate-900 bg-slate-900 text-white dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
                  }`}
                >
                  Experience
                  <ChevronDown className="h-3.5 w-3.5 opacity-70" />
                </button>
                {openMenu === "experience" && (
                  <div className="absolute left-0 z-30 mt-1.5 w-56 rounded-xl border border-slate-200 bg-white p-3 shadow-lg">
                    <span className="mb-2 block text-[11px] font-semibold text-slate-500">Years of Experience</span>
                    <div className="flex items-center gap-2">
                      <input
                        type="number"
                        min={0}
                        value={expMin}
                        onChange={(e) => setExpMin(e.target.value)}
                        placeholder="Min"
                        className="w-20 rounded-lg border border-slate-200 px-2 py-1 text-xs outline-none focus:border-slate-900"
                      />
                      <span className="text-xs text-slate-400">–</span>
                      <input
                        type="number"
                        min={0}
                        value={expMax}
                        onChange={(e) => setExpMax(e.target.value)}
                        placeholder="Max"
                        className="w-20 rounded-lg border border-slate-200 px-2 py-1 text-xs outline-none focus:border-slate-900"
                      />
                    </div>
                  </div>
                )}
              </div>

              {/* Date Filter Dropdown (Presets + Custom Range) */}
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setOpenMenu((m) => (m === "date" ? null : "date"))}
                  className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium shadow-xs transition ${
                    datePreset !== null
                      ? "border-slate-900 bg-slate-900 text-white dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
                  }`}
                >
                  <Calendar className="h-3.5 w-3.5 opacity-75" />
                  {dateFilterLabel}
                  <ChevronDown className="h-3.5 w-3.5 opacity-70" />
                </button>
                {openMenu === "date" && (
                  <div className="absolute left-0 z-30 mt-1.5 w-64 rounded-xl border border-slate-200 bg-white p-2.5 shadow-lg">
                    <div className="space-y-1">
                      {DATE_PRESETS.map((preset) => (
                        <button
                          key={preset.key}
                          type="button"
                          onClick={() => {
                            setDatePreset((prev) => (prev === preset.key ? null : preset.key));
                            setDateFrom("");
                            setDateTo("");
                            setOpenMenu(null);
                          }}
                          className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs font-medium ${
                            datePreset === preset.key
                              ? "bg-slate-900 text-white"
                              : "text-slate-700 hover:bg-slate-50"
                          }`}
                        >
                          <span>{preset.label}</span>
                          {datePreset === preset.key && <Check className="h-3.5 w-3.5" />}
                        </button>
                      ))}
                    </div>

                    <div className="mt-2.5 border-t border-slate-100 pt-2.5">
                      <span className="mb-1.5 block text-[11px] font-semibold text-slate-500">Custom date range</span>
                      <div className="space-y-1.5">
                        <input
                          type="date"
                          value={dateFrom}
                          onChange={(e) => {
                            const val = e.target.value;
                            setDateFrom(val);
                            setDatePreset(val || dateTo ? "custom" : null);
                          }}
                          className="w-full rounded-lg border border-slate-200 px-2 py-1 text-xs outline-none focus:border-slate-900"
                        />
                        <input
                          type="date"
                          value={dateTo}
                          onChange={(e) => {
                            const val = e.target.value;
                            setDateTo(val);
                            setDatePreset(dateFrom || val ? "custom" : null);
                          }}
                          className="w-full rounded-lg border border-slate-200 px-2 py-1 text-xs outline-none focus:border-slate-900"
                        />
                      </div>
                      {datePreset && (
                        <button
                          type="button"
                          onClick={() => {
                            setDatePreset(null);
                            setDateFrom("");
                            setDateTo("");
                            setOpenMenu(null);
                          }}
                          className="mt-2 text-[11px] font-medium text-slate-500 hover:text-slate-800"
                        >
                          Clear date filter
                        </button>
                      )}
                    </div>
                  </div>
                )}
              </div>

              {hasActiveFilters && (
                <button
                  type="button"
                  onClick={handleResetAll}
                  className="rounded-xl px-2.5 py-1.5 text-xs font-medium text-slate-500 hover:bg-slate-200/60"
                >
                  Clear
                </button>
              )}
            </div>

            {/* Sort Dropdown with Field & Direction */}
            <div className="relative shrink-0">
              <button
                type="button"
                onClick={() => setOpenMenu((m) => (m === "sort" ? null : "sort"))}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 shadow-xs hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
              >
                <ArrowUpDown className="h-3.5 w-3.5 text-slate-500" />
                Sort: {SORT_OPTIONS.find((s) => s.value === sortBy)?.shortLabel}
                <ChevronDown className="h-3.5 w-3.5 opacity-70" />
              </button>
              {openMenu === "sort" && (
                <div className="absolute right-0 z-30 mt-1.5 w-52 rounded-xl border border-slate-200 bg-white p-1.5 shadow-lg dark:border-slate-700 dark:bg-slate-900">
                  {SORT_OPTIONS.map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => {
                        setSortBy(opt.value);
                        setOpenMenu(null);
                      }}
                      className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs ${
                        sortBy === opt.value
                          ? "bg-slate-900 font-medium text-white"
                          : "text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      <span className="flex items-center gap-1.5">
                        {opt.direction === "asc" ? (
                          <ArrowUp className="h-3 w-3 opacity-80" />
                        ) : (
                          <ArrowDown className="h-3 w-3 opacity-80" />
                        )}
                        {opt.field}
                        <span className="opacity-70">({opt.direction.toUpperCase()})</span>
                      </span>
                      {sortBy === opt.value && <Check className="h-3.5 w-3.5" />}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
          </div>

          {error && (
            <div className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
              {error}
            </div>
          )}

          {/* Job Feed Rows (Shadcn Skeletons on initial/filter load + Lazy Loading sentinel) */}
          {initialLoading || isFetching ? (
            <div className="space-y-3">
              {[1, 2, 3, 4].map((n) => (
                <JobCardSkeleton key={n} />
              ))}
            </div>
          ) : visibleResults.length === 0 ? (
            <div className="rounded-2xl border border-slate-200 bg-white p-12 text-center dark:border-slate-800 dark:bg-slate-900">
              <p className="text-sm font-medium text-slate-700">
                {specialView === "bookmarks"
                  ? "No jobs saved for later yet."
                  : specialView === "applied"
                    ? "No applied jobs tracked yet."
                    : specialView === "hidden"
                      ? "No hidden jobs."
                      : "No jobs matched these filters."}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {specialView === "bookmarks"
                  ? "Click 'Save later' on any job card to bookmark it here."
                  : specialView === "applied"
                    ? "Click 'Mark applied' on any job card to track applications here."
                    : specialView === "hidden"
                      ? "Jobs you hide will appear here so you can restore them anytime."
                      : "Try broadening your query or clearing some filters."}
              </p>
            </div>
          ) : (
            <div className={`space-y-3 transition-opacity duration-150 ${isFetching ? "opacity-60" : "opacity-100"}`}>
              {visibleResults.map((item) => {
                const { job, similarity } = item;
                const company = companyMap.get(job.company_id);
                const loc = job.location || (job.location_id ? locationMap.get(job.location_id) : undefined);
                const companyName = company?.name || job.source;
                const matchPct = similarity !== null ? Math.round(similarity * 100) : null;
                const isSavedLater = Boolean(bookmarkedJobs[job.id]);
                const isApplied = Boolean(appliedJobs[job.id]);
                const isHidden = Boolean(hiddenJobs[job.id]);

                return (
                  <div key={job.id} className="flex flex-col gap-3 sm:flex-row sm:items-start">
                    {/* Job Card (no overflow-hidden so mobile 3-dots dropdown isn't clipped) */}
                    <article
                      className={`relative min-w-0 flex-1 rounded-2xl border bg-white p-5 shadow-xs transition hover:border-slate-300 dark:bg-slate-900 dark:hover:border-slate-700 ${
                        isSavedLater
                          ? "border-amber-400 ring-2 ring-amber-200/80 dark:ring-amber-500/30"
                          : "border-slate-200 dark:border-slate-800"
                      }`}
                    >
                      <div className="mb-2 flex items-start justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2 text-xs">
                          {company?.logo_url && !failedLogos.has(company.id) ? (
                            // eslint-disable-next-line @next/next/no-img-element
                            <img
                              src={company.logo_url}
                              alt={companyName}
                              onError={() => setFailedLogos((prev) => new Set(prev).add(company.id))}
                              className="h-7 w-7 rounded-full border border-slate-200 bg-white object-contain p-0.5"
                            />
                          ) : (
                            <span className="flex h-7 w-7 items-center justify-center rounded-full bg-slate-900 text-[11px] font-bold text-white">
                              {companyName.slice(0, 2).toUpperCase()}
                            </span>
                          )}
                          <span className="font-semibold text-slate-900 dark:text-slate-100">{companyName}</span>
                          {job.posted_at && (
                            <span className="text-slate-400">• {formatRelativeDate(job.posted_at)}</span>
                          )}

                          {isSavedLater && (
                            <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 font-medium text-amber-800 dark:bg-amber-950/70 dark:text-amber-300">
                              <Bookmark className="h-3 w-3 fill-amber-600 text-amber-600" /> Saved
                            </span>
                          )}

                          {isApplied && (
                            <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-0.5 font-medium text-emerald-800 dark:bg-emerald-950/70 dark:text-emerald-300">
                              <CheckCircle2 className="h-3 w-3 text-emerald-600" /> Applied
                            </span>
                          )}

                          {matchPct !== null && (
                            <span className="rounded-full bg-amber-50 px-2.5 py-0.5 font-semibold text-amber-700 dark:bg-amber-950/60 dark:text-amber-300">
                              ★ {matchPct}% Match
                            </span>
                          )}

                          <span className="rounded-full bg-blue-50 px-2.5 py-0.5 font-medium text-blue-700 dark:bg-blue-950/60 dark:text-blue-300">
                            {formatLabel(job.work_mode)}
                          </span>

                          {(job.experience_min != null || job.experience_max != null) && (
                            <span className="rounded-full bg-slate-100 px-2.5 py-0.5 font-medium text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                              {job.experience_min ?? 0}
                              {job.experience_max ? `–${job.experience_max}` : "+"} yrs exp
                            </span>
                          )}
                        </div>

                        {/* Mobile Three-Dots Action Menu */}
                        <div data-card-menu className="relative shrink-0 sm:hidden">
                          <button
                            type="button"
                            onClick={() =>
                              setMobileCardMenuId((prev) => (prev === job.id ? null : job.id))
                            }
                            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
                            aria-label="Job actions"
                          >
                            <MoreVertical className="h-4 w-4" />
                          </button>
                          {mobileCardMenuId === job.id && (
                            <div className="absolute right-0 top-8 z-30 w-44 rounded-xl border border-slate-200 bg-white p-1.5 shadow-lg dark:border-slate-700 dark:bg-slate-900 dark:border-slate-700 dark:bg-slate-900">
                              <a
                                href={job.url}
                                target="_blank"
                                rel="noopener noreferrer"
                                onClick={() => setMobileCardMenuId(null)}
                                className="flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-slate-800"
                              >
                                <ExternalLink className="h-3.5 w-3.5" /> Open
                              </a>
                              <button
                                type="button"
                                onClick={() => {
                                  handleCopyLink(job.id, job.url);
                                  setMobileCardMenuId(null);
                                }}
                                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs font-medium text-slate-700 hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-slate-800"
                              >
                                <Copy className="h-3.5 w-3.5" /> Copy link
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  handleToggleBookmark(item);
                                  setMobileCardMenuId(null);
                                }}
                                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs font-medium text-slate-700 hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-slate-800"
                              >
                                <Bookmark className={`h-3.5 w-3.5 ${isSavedLater ? "fill-amber-500 text-amber-600" : ""}`} />
                                {isSavedLater ? "Saved" : "Save later"}
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  handleToggleApplied(item);
                                  setMobileCardMenuId(null);
                                }}
                                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs font-medium text-slate-700 hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-slate-800"
                              >
                                <CheckCircle2 className={`h-3.5 w-3.5 ${isApplied ? "text-emerald-600" : ""}`} />
                                {isApplied ? "Applied" : "Mark applied"}
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  handleToggleHidden(item);
                                  setMobileCardMenuId(null);
                                }}
                                className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs font-medium ${
                                  isHidden
                                    ? "text-blue-600 hover:bg-blue-50 dark:text-blue-400 dark:hover:bg-blue-950/50"
                                    : "text-red-600 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950/50"
                                }`}
                              >
                                {isHidden ? (
                                  <>
                                    <RotateCcw className="h-3.5 w-3.5" /> Restore job
                                  </>
                                ) : (
                                  <>
                                    <EyeOff className="h-3.5 w-3.5" /> Hide job
                                  </>
                                )}
                              </button>
                            </div>
                          )}
                        </div>
                      </div>

                      <h2 className="break-words text-base font-semibold text-slate-900 dark:text-slate-100">
                        <a
                          href={job.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="hover:text-blue-600 hover:underline dark:hover:text-blue-400"
                        >
                          {job.title}
                        </a>
                      </h2>

                      <p className="mt-1.5 line-clamp-2 text-sm text-slate-600 dark:text-slate-300">{job.description}</p>

                      <div className="mt-3 flex flex-wrap items-center gap-4 text-xs text-slate-500 dark:text-slate-400">
                        <span className="inline-flex items-center gap-1">
                          <Building2 className="h-3.5 w-3.5" /> {job.department || job.source}
                        </span>
                        {job.employment_type && job.employment_type !== "UNKNOWN" && (
                          <span>{formatLabel(job.employment_type)}</span>
                        )}
                        {loc && (
                          <span className="inline-flex items-center gap-1">
                            <MapPin className="h-3.5 w-3.5" /> {formatLocation(loc)}
                          </span>
                        )}
                      </div>
                    </article>

                    {/* Desktop Right-Side Action List Outside the Card */}
                    <div className="hidden shrink-0 pt-1 sm:flex sm:w-28 sm:flex-col sm:gap-1">
                      <a
                        href={job.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-200/60 dark:text-slate-200 dark:hover:bg-slate-800"
                      >
                        <ExternalLink className="h-3.5 w-3.5" /> Open
                      </a>
                      <button
                        type="button"
                        onClick={() => handleCopyLink(job.id, job.url)}
                        className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-left text-xs font-medium text-slate-600 hover:bg-slate-200/60 dark:text-slate-300 dark:hover:bg-slate-800"
                      >
                        {copiedId === job.id ? (
                          <>
                            <Check className="h-3.5 w-3.5 text-emerald-600" /> Copied
                          </>
                        ) : (
                          <>
                            <Copy className="h-3.5 w-3.5" /> Copy link
                          </>
                        )}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleToggleBookmark(item)}
                        className={`inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-left text-xs font-medium transition ${
                          isSavedLater
                            ? "bg-amber-50 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300"
                            : "text-slate-600 hover:bg-slate-200/60 dark:text-slate-300 dark:hover:bg-slate-800"
                        }`}
                      >
                        <Bookmark className={`h-3.5 w-3.5 ${isSavedLater ? "fill-amber-500 text-amber-600" : ""}`} />
                        {isSavedLater ? "Saved" : "Save later"}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleToggleApplied(item)}
                        className={`inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-left text-xs font-medium transition ${
                          isApplied
                            ? "bg-emerald-50 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
                            : "text-slate-600 hover:bg-slate-200/60 dark:text-slate-300 dark:hover:bg-slate-800"
                        }`}
                      >
                        <CheckCircle2 className={`h-3.5 w-3.5 ${isApplied ? "text-emerald-600" : ""}`} />
                        {isApplied ? "Applied" : "Mark applied"}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleToggleHidden(item)}
                        className={`inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-left text-xs font-medium ${
                          isHidden
                            ? "text-blue-600 hover:bg-blue-50 dark:text-blue-400 dark:hover:bg-blue-950/50"
                            : "text-red-600 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950/50"
                        }`}
                      >
                        {isHidden ? (
                          <>
                            <RotateCcw className="h-3.5 w-3.5" /> Restore
                          </>
                        ) : (
                          <>
                            <EyeOff className="h-3.5 w-3.5" /> Hide job
                          </>
                        )}
                      </button>
                    </div>
                  </div>
                );
              })}

              {/* Lazy Loading Sentinel & Load More */}
              {!specialView && !activeViewId && hasMore && (
                <div ref={loadMoreRef} className="flex flex-col items-center py-4">
                  {loadingMore ? (
                    <div className="w-full space-y-3">
                      <JobCardSkeleton />
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() =>
                        runSearch({ ...currentPayload, skip: results.length, limit: PAGE_SIZE }, isSemantic, true)
                      }
                      className="rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-medium text-slate-700 shadow-xs hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
                    >
                      Load more jobs
                    </button>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </main>

      {/* Floating Bottom Bar: Single-line on mobile & desktop */}
      {!specialView && ((hasActiveFilters && !activeViewId) || (activeViewId && isViewDirty)) && (
        <div className="fixed bottom-4 left-1/2 z-20 w-[calc(100%-2rem)] max-w-md -translate-x-1/2 sm:w-auto sm:max-w-none">
          <div className="flex flex-nowrap items-center justify-between gap-2 rounded-2xl border border-slate-200 bg-white px-3.5 py-2.5 shadow-lg dark:border-slate-700 dark:bg-slate-900 sm:justify-start sm:gap-2.5 sm:px-4">
            <Bookmark className="h-4 w-4 shrink-0 text-slate-700 dark:text-slate-300" />
            {!showSaveBar ? (
              activeViewId && isViewDirty ? (
                <>
                  <span className="hidden whitespace-nowrap text-xs font-medium text-slate-600 dark:text-slate-300 sm:inline">
                    View filters changed
                  </span>
                  <span className="truncate text-xs font-medium text-slate-600 dark:text-slate-300 sm:hidden">
                    Modified
                  </span>
                  <div className="flex shrink-0 items-center gap-2">
                    {user && (
                      <button
                        type="button"
                        disabled={updatingView}
                        onClick={handleUpdateActiveView}
                        className="whitespace-nowrap rounded-xl bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60 dark:bg-slate-100 dark:text-slate-900 dark:hover:bg-white"
                      >
                        {updatingView ? "Updating..." : "Update view"}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => setShowSaveBar(true)}
                      className="whitespace-nowrap rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
                    >
                      Save as new
                    </button>
                  </div>
                </>
              ) : (
                <>
                  <span className="truncate whitespace-nowrap text-xs font-medium text-slate-700 dark:text-slate-200">
                    Save filters as view
                  </span>
                  {user ? (
                    <button
                      type="button"
                      onClick={() => setShowSaveBar(true)}
                      className="shrink-0 whitespace-nowrap rounded-xl bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 dark:bg-slate-100 dark:text-slate-900 dark:hover:bg-white"
                    >
                      Save as view
                    </button>
                  ) : (
                    <Link
                      href="/login"
                      className="shrink-0 whitespace-nowrap rounded-xl bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 dark:bg-slate-100 dark:text-slate-900 dark:hover:bg-white"
                    >
                      Sign in to save
                    </Link>
                  )}
                </>
              )
            ) : (
              <div className="flex flex-1 items-center gap-2">
                <input
                  type="text"
                  value={viewName}
                  onChange={(e) => setViewName(e.target.value)}
                  placeholder="View name (e.g. Remote Python)"
                  className="min-w-0 flex-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs text-slate-900 outline-none focus:border-slate-900 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 sm:w-48"
                />
                <button
                  type="button"
                  disabled={savingView || !viewName.trim()}
                  onClick={handleSaveView}
                  className="shrink-0 whitespace-nowrap rounded-lg bg-slate-900 px-3 py-1 text-xs font-semibold text-white disabled:opacity-50 dark:bg-slate-100 dark:text-slate-900"
                >
                  {savingView ? "Saving..." : "Save"}
                </button>
                <button
                  type="button"
                  onClick={() => setShowSaveBar(false)}
                  className="shrink-0 rounded p-1 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Delete Saved View Confirmation Modal */}
      {viewToDelete && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 px-4">
          <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-xl">
            <h2 className="text-base font-semibold text-slate-900">Delete saved view?</h2>
            <p className="mt-1.5 text-sm text-slate-600">
              Are you sure you want to delete{" "}
              <span className="font-medium text-slate-900">&ldquo;{viewToDelete.name}&rdquo;</span>? This action
              cannot be undone.
            </p>
            <div className="mt-5 flex items-center justify-end gap-2">
              <button
                type="button"
                disabled={deletingView}
                onClick={() => setViewToDelete(null)}
                className="rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deletingView}
                onClick={handleConfirmDeleteView}
                className="rounded-xl bg-red-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-red-700 disabled:opacity-60"
              >
                {deletingView ? "Deleting..." : "Delete view"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Scheduled Digest Job Alert Modal */}
      {alertModalView && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 px-4">
          <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-xl dark:border-slate-800 dark:bg-slate-900">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-blue-50 text-blue-600 dark:bg-blue-950 dark:text-blue-300">
                  <Bell className="h-4 w-4" />
                </span>
                <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                  {alertsByViewId[alertModalView.id] ? "Edit digest alert" : "Schedule job digest"}
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setAlertModalView(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="mt-4 space-y-3 text-xs">
              {alertError && (
                <div className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-red-700 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300">
                  {alertError}
                </div>
              )}

              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-800/60">
                <span className="text-slate-500 dark:text-slate-400">Linked view</span>
                <p className="mt-0.5 text-sm font-semibold text-slate-900 dark:text-slate-100">{alertModalView.name}</p>
              </div>

              <div>
                <span className="mb-1 block font-medium text-slate-700 dark:text-slate-300">Send digest to</span>
                <div className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-slate-700 dark:border-slate-800 dark:bg-slate-800/60 dark:text-slate-200">
                  {user?.email || "Your configured account email"}
                </div>
              </div>

              <div>
                <div className="mb-1.5 flex items-center justify-between">
                  <span className="font-medium text-slate-700 dark:text-slate-300">Days of week</span>
                  <div className="flex items-center gap-2 text-[11px]">
                    <button
                      type="button"
                      onClick={() => setAlertDaysOfWeek(ALL_DAYS)}
                      className="font-medium text-blue-600 hover:underline dark:text-blue-400"
                    >
                      Every day
                    </button>
                    <span className="text-slate-300 dark:text-slate-600">·</span>
                    <button
                      type="button"
                      onClick={() => setAlertDaysOfWeek(WEEKDAYS)}
                      className="font-medium text-blue-600 hover:underline dark:text-blue-400"
                    >
                      Weekdays
                    </button>
                    <span className="text-slate-300 dark:text-slate-600">·</span>
                    <button
                      type="button"
                      onClick={() => setAlertDaysOfWeek(["MON"])}
                      className="font-medium text-blue-600 hover:underline dark:text-blue-400"
                    >
                      Weekly
                    </button>
                  </div>
                </div>
                <div className="grid grid-cols-7 gap-1">
                  {DAYS_OF_WEEK.map((d) => {
                    const selected = alertDaysOfWeek.includes(d.value);
                    return (
                      <button
                        key={d.value}
                        type="button"
                        onClick={() => toggleAlertDay(d.value)}
                        className={`rounded-lg border py-1.5 text-[11px] font-medium transition ${
                          selected
                            ? "border-slate-900 bg-slate-900 text-white dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900"
                            : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
                        }`}
                      >
                        {d.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block font-medium text-slate-700 dark:text-slate-300">
                    Preferred time
                  </label>
                  <input
                    type="time"
                    value={alertTime}
                    onChange={(e) => setAlertTime(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-900 outline-none focus:border-slate-900 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-medium text-slate-700 dark:text-slate-300">
                    Max jobs per email
                  </label>
                  <div className="flex gap-1">
                    {[3, 4, 5, 6].map((n) => (
                      <button
                        key={n}
                        type="button"
                        onClick={() => setAlertMaxJobs(n)}
                        className={`flex-1 rounded-xl border py-2 font-medium transition ${
                          alertMaxJobs === n
                            ? "border-slate-900 bg-slate-900 text-white dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900"
                            : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
                        }`}
                      >
                        {n}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              <p className="rounded-xl bg-blue-50/70 px-3 py-2 text-[11px] text-blue-700 dark:bg-blue-950/50 dark:text-blue-300">
                Top {alertMaxJobs} unseen jobs matched to your profile will be sent{" "}
                {alertDaysOfWeek.length === 7
                  ? "every day"
                  : alertDaysOfWeek.length === 0
                  ? "(pick at least 1 day)"
                  : alertDaysOfWeek.length === 1
                  ? `weekly on ${DAYS_OF_WEEK.find((d) => d.value === alertDaysOfWeek[0])?.label}`
                  : `on ${alertDaysOfWeek
                      .map((code) => DAYS_OF_WEEK.find((d) => d.value === code)?.label || code)
                      .join(", ")}`}{" "}
                at {alertTime || "09:00"} (
                {typeof Intl !== "undefined" ? Intl.DateTimeFormat().resolvedOptions().timeZone : "UTC"}) with a
                &ldquo;Show More&rdquo; link to this view.
              </p>

              {alertsByViewId[alertModalView.id] && (
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-[11px] text-slate-600 dark:border-slate-800 dark:bg-slate-800/50 dark:text-slate-300">
                    <span>
                      Last sent:{" "}
                      {alertsByViewId[alertModalView.id].last_sent_at
                        ? new Date(alertsByViewId[alertModalView.id].last_sent_at!).toLocaleString()
                        : "Not sent yet"}
                    </span>
                    <div className="flex items-center gap-3">
                      <button
                        type="button"
                        disabled={loadingAlertPreview}
                        onClick={handlePreviewAlert}
                        className="inline-flex items-center gap-1 font-semibold text-blue-600 hover:underline disabled:opacity-60 dark:text-blue-400"
                      >
                        {loadingAlertPreview ? "Checking..." : "Preview next digest"}
                      </button>
                      <button
                        type="button"
                        disabled={sendingAlertNow}
                        onClick={handleSendAlertNow}
                        className="inline-flex items-center gap-1 font-semibold text-emerald-600 hover:underline disabled:opacity-60 dark:text-emerald-400"
                      >
                        {sendingAlertNow ? "Sending..." : "Send now"}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          const existing = alertsByViewId[alertModalView.id];
                          const name = alertModalView.name;
                          setAlertModalView(null);
                          openAlertLogsModal(existing.id, name);
                        }}
                        className="font-semibold text-slate-700 hover:underline dark:text-slate-200"
                      >
                        View logs
                      </button>
                    </div>
                  </div>

                  {alertSendResult && (
                    <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-[11px] text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-200">
                      {alertSendResult}
                    </div>
                  )}

                  {alertPreview && (
                    <div className="max-h-44 space-y-1.5 overflow-y-auto rounded-xl border border-slate-200 bg-white p-2.5 text-[11px] dark:border-slate-700 dark:bg-slate-950/60">
                      <div className="flex items-center justify-between font-semibold text-slate-700 dark:text-slate-200">
                        <span>Next digest preview ({alertPreview.jobs.length})</span>
                        <span className="text-[10px] font-normal text-slate-500 dark:text-slate-400">
                          {alertPreview.total_new_matches} total unseen matches
                        </span>
                      </div>
                      {alertPreview.jobs.length === 0 ? (
                        <p className="text-slate-500 dark:text-slate-400">
                          No new relevant, unapplied matches in the current window.
                        </p>
                      ) : (
                        alertPreview.jobs.map((job) => (
                          <a
                            key={job.id}
                            href={job.url}
                            target="_blank"
                            rel="noreferrer"
                            className="flex items-center justify-between gap-2 rounded-lg px-2 py-1 hover:bg-slate-50 dark:hover:bg-slate-800/70"
                          >
                            <span className="truncate font-medium text-slate-900 dark:text-slate-100">
                              {job.title}
                            </span>
                            <span className="shrink-0 text-[10px] text-slate-500 dark:text-slate-400">
                              {job.work_mode}
                            </span>
                          </a>
                        ))
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>

            <div className="mt-5 flex items-center justify-between gap-2">
              {alertsByViewId[alertModalView.id] ? (
                <button
                  type="button"
                  disabled={savingAlert || deletingAlert}
                  onClick={handleDeleteAlert}
                  className="rounded-xl border border-red-200 px-3 py-2 text-xs font-medium text-red-600 hover:bg-red-50 disabled:opacity-60 dark:border-red-900 dark:text-red-400 dark:hover:bg-red-950/40"
                >
                  {deletingAlert ? "Removing..." : "Remove alert"}
                </button>
              ) : (
                <span />
              )}
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={savingAlert || deletingAlert}
                  onClick={() => setAlertModalView(null)}
                  className="rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={savingAlert || deletingAlert}
                  onClick={handleSaveAlert}
                  className="rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60 dark:bg-slate-100 dark:text-slate-900 dark:hover:bg-slate-200"
                >
                  {savingAlert ? "Saving..." : "Save schedule"}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Alert Delivery Logs Modal */}
      {showAlertLogsModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 px-4">
          <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-6 shadow-xl dark:border-slate-800 dark:bg-slate-900">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-blue-50 text-blue-600 dark:bg-blue-950 dark:text-blue-300">
                  <Bell className="h-4 w-4" />
                </span>
                <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">{alertLogsTitle}</h2>
              </div>
              <button
                type="button"
                onClick={() => setShowAlertLogsModal(false)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="mt-4 max-h-96 space-y-2 overflow-y-auto pr-1 text-xs">
              {loadingAlertLogs ? (
                <div className="flex items-center justify-center py-8 text-slate-500 dark:text-slate-400">
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Loading delivery logs...
                </div>
              ) : alertLogsError ? (
                <div className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-red-700 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300">
                  {alertLogsError}
                </div>
              ) : alertLogs.length === 0 ? (
                <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-6 text-center text-slate-500 dark:border-slate-800 dark:bg-slate-800/50 dark:text-slate-400">
                  No digest emails have been sent yet. Sent jobs will appear here with timestamps so you never get duplicates.
                </div>
              ) : (
                alertLogs.map((log) => (
                  <div
                    key={log.id}
                    className="flex items-start justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3 dark:border-slate-800 dark:bg-slate-800/50"
                  >
                    <div className="min-w-0 flex-1">
                      <a
                        href={log.job_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 font-semibold text-slate-900 hover:text-blue-600 hover:underline dark:text-slate-100 dark:hover:text-blue-400"
                      >
                        <span className="truncate">{log.job_title}</span>
                        <ExternalLink className="h-3 w-3 shrink-0" />
                      </a>
                      <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-slate-500 dark:text-slate-400">
                        <span>View: {log.saved_search_name}</span>
                        <span>·</span>
                        <span>{log.work_mode}</span>
                      </div>
                    </div>
                    <span className="shrink-0 text-[11px] text-slate-400 dark:text-slate-500">
                      {new Date(log.sent_at).toLocaleString()}
                    </span>
                  </div>
                ))
              )}
            </div>

            <div className="mt-4 flex justify-end">
              <button
                type="button"
                onClick={() => setShowAlertLogsModal(false)}
                className="rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Update Profile Modal */}
      {showProfileModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 px-4">
          <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900">Update profile</h2>
              <button
                type="button"
                onClick={() => setShowProfileModal(false)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={handleSaveProfile} className="mt-4 space-y-3 text-xs">
              {profileError && (
                <div className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-red-700">
                  {profileError}
                </div>
              )}
              <div>
                <label className="mb-1 block font-medium text-slate-700">Username</label>
                <input
                  type="text"
                  required
                  minLength={3}
                  value={profileUsername}
                  onChange={(e) => setProfileUsername(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-slate-900"
                />
              </div>
              <div>
                <label className="mb-1 block font-medium text-slate-700">Email</label>
                <input
                  type="email"
                  required
                  value={profileEmail}
                  onChange={(e) => setProfileEmail(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-slate-900"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowProfileModal(false)}
                  className="rounded-xl border border-slate-200 px-3.5 py-2 font-medium text-slate-700 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={profileSaving}
                  className="rounded-xl bg-slate-900 px-3.5 py-2 font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
                >
                  {profileSaving ? "Saving..." : "Save changes"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Change Password Modal */}
      {showPasswordModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 px-4">
          <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-xl">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900">Change password</h2>
              <button
                type="button"
                onClick={() => setShowPasswordModal(false)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={handleChangePassword} className="mt-4 space-y-3 text-xs">
              {pwdError && (
                <div className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-red-700">
                  {pwdError}
                </div>
              )}
              {pwdSuccess && (
                <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-emerald-700">
                  Password updated successfully.
                </div>
              )}
              <div>
                <label className="mb-1 block font-medium text-slate-700">Current password</label>
                <input
                  type="password"
                  required
                  value={currentPwd}
                  onChange={(e) => setCurrentPwd(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-slate-900"
                />
              </div>
              <div>
                <label className="mb-1 block font-medium text-slate-700">New password</label>
                <input
                  type="password"
                  required
                  minLength={8}
                  value={newPwd}
                  onChange={(e) => setNewPwd(e.target.value)}
                  placeholder="Minimum 8 characters"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-slate-900"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowPasswordModal(false)}
                  className="rounded-xl border border-slate-200 px-3.5 py-2 font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={pwdSaving}
                  className="rounded-xl bg-slate-900 px-3.5 py-2 font-semibold text-white hover:bg-slate-800 disabled:opacity-60 dark:bg-slate-100 dark:text-slate-900"
                >
                  {pwdSaving ? "Updating..." : "Update password"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Logout Confirmation Modal */}
      {showLogoutConfirm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 px-4">
          <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-xl dark:border-slate-700 dark:bg-slate-900">
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">Sign out of JobRadar?</h2>
            <p className="mt-1.5 text-sm text-slate-600 dark:text-slate-400">
              You will need to sign in again to access your saved views and tracked jobs.
            </p>
            <div className="mt-5 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowLogoutConfirm(false)}
                className="rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => {
                  setShowLogoutConfirm(false);
                  handleSignOut();
                }}
                className="rounded-xl bg-red-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-red-700"
              >
                Sign out
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
