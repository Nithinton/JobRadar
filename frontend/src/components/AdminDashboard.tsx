"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  Bell,
  CheckCircle2,
  Clock,
  Database,
  ExternalLink,
  Loader2,
  Pause,
  Play,
  RefreshCw,
  ShieldCheck,
  Square,
  Wrench,
  XCircle,
} from "lucide-react";
import {
  fetchAdminAlertLogs,
  fetchAdminOverview,
  fetchCurrentUser,
  getAccessToken,
  retriggerAdminAlert,
  runFixDuplicateLocations,
  stopAllScraperRuns,
  stopScraperRun,
  triggerBatchScrapers,
  triggerScraperRun,
  updateScraperConfig,
} from "@/lib/api";
import type {
  AdminAlertSummary,
  AdminOverviewResponse,
  AlertDeliveryLogItem,
  ScraperRun,
  WorkerHeartbeat,
} from "@/types/jobradar";

function formatDuration(startIso: string, endIso: string | null): string {
  const start = new Date(startIso).getTime();
  const end = endIso ? new Date(endIso).getTime() : Date.now();
  const secs = Math.max(0, Math.round((end - start) / 1000));
  if (secs < 60) return `${secs}s`;
  const mins = Math.floor(secs / 60);
  const rem = secs % 60;
  return `${mins}m ${rem}s`;
}

function formatEta(etaSeconds: number | null): string {
  if (etaSeconds == null) return "—";
  if (etaSeconds <= 0) return "Finishing...";
  if (etaSeconds < 60) return `~${etaSeconds}s left`;
  const mins = Math.floor(etaSeconds / 60);
  const secs = etaSeconds % 60;
  if (mins < 60) return `~${mins}m ${secs}s left`;
  const hrs = Math.floor(mins / 60);
  return `~${hrs}h ${mins % 60}m left`;
}

function getWorkerHealth(hb: WorkerHeartbeat | undefined, staleMinutes: number): {
  label: string;
  tone: string;
} {
  if (!hb) {
    return {
      label: "Offline (no heartbeat)",
      tone: "border-slate-200 bg-slate-100 text-slate-600 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300",
    };
  }
  const ageMins = (Date.now() - new Date(hb.last_heartbeat_at).getTime()) / 60000;
  if (ageMins > staleMinutes) {
    return {
      label: `Offline (${Math.round(ageMins)}m ago)`,
      tone: "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-800 dark:bg-amber-950/60 dark:text-amber-300",
    };
  }
  if (hb.status === "ERROR") {
    return {
      label: "Error",
      tone: "border-red-200 bg-red-50 text-red-700 dark:border-red-900 dark:bg-red-950/60 dark:text-red-300",
    };
  }
  return {
    label: hb.status === "ONLINE" ? "Running" : "Online (Idle)",
    tone: "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300",
  };
}

export function AdminDashboard() {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [data, setData] = useState<AdminOverviewResponse | null>(null);
  const [nowMs, setNowMs] = useState<number>(0);
  const [selectedRun, setSelectedRun] = useState<ScraperRun | null>(null);
  const [selectedSites, setSelectedSites] = useState<string[]>([]);
  const [actionBusy, setActionBusy] = useState<string | null>(null);
  const [maintenanceResult, setMaintenanceResult] = useState<string | null>(null);
  const [selectedAlert, setSelectedAlert] = useState<AdminAlertSummary | null>(null);
  const [selectedAlertLogs, setSelectedAlertLogs] = useState<AlertDeliveryLogItem[]>([]);
  const [loadingAlertLogs, setLoadingAlertLogs] = useState(false);
  const [alertActionMessage, setAlertActionMessage] = useState<string | null>(null);

  const loadOverview = useCallback(async (silent = false) => {
    if (!silent) setRefreshing(true);
    try {
      const overview = await fetchAdminOverview();
      setData(overview);
      setNowMs(Date.now());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load admin overview.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    if (!getAccessToken()) {
      router.replace("/login");
      return;
    }
    async function checkAuthAndLoad() {
      try {
        const me = await fetchCurrentUser();
        if (!me.is_superuser) {
          setError("Admin privileges are required to view this dashboard.");
          setLoading(false);
          return;
        }
        await loadOverview(true);
      } catch {
        router.replace("/login");
      }
    }
    checkAuthAndLoad();
  }, [loadOverview, router]);

  useEffect(() => {
    if (!autoRefresh) return;
    const id = setInterval(() => {
      loadOverview(true);
    }, 10000);
    return () => clearInterval(id);
  }, [autoRefresh, loadOverview]);

  async function handleToggleScraper(siteKey: string, currentEnabled: boolean) {
    setActionBusy(`toggle-${siteKey}`);
    try {
      await updateScraperConfig(siteKey, { is_enabled: !currentEnabled });
      await loadOverview(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update scraper.");
    } finally {
      setActionBusy(null);
    }
  }


  async function handleIntervalChange(siteKey: string, intervalHours: number) {
    setActionBusy(`interval-${siteKey}`);
    try {
      await updateScraperConfig(siteKey, { interval_hours: intervalHours });
      await loadOverview(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update interval.");
    } finally {
      setActionBusy(null);
    }
  }


  async function handleTriggerRun(siteKey: string) {
    setActionBusy(`trigger-${siteKey}`);
    try {
      await triggerScraperRun(siteKey);
      await loadOverview(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to trigger scraper.");
    } finally {
      setActionBusy(null);
    }
  }


  async function handleStopRun(runId: string) {
    setActionBusy(`stop-${runId}`);
    try {
      await stopScraperRun(runId);
      await loadOverview(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to request stop.");
    } finally {
      setActionBusy(null);
    }
  }


  function toggleSiteSelection(siteKey: string) {
    setSelectedSites((prev) =>
      prev.includes(siteKey) ? prev.filter((k) => k !== siteKey) : [...prev, siteKey]
    );
  }

  async function handleRunSelected() {
    if (selectedSites.length === 0) return;
    setActionBusy("trigger-batch");
    try {
      await triggerBatchScrapers(selectedSites);
      setSelectedSites([]);
      await loadOverview(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to queue selected scrapers.");
    } finally {
      setActionBusy(null);
    }
  }


  async function handleStopAllRunning() {
    setActionBusy("stop-all");
    try {
      await stopAllScraperRuns();
      await loadOverview(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to abort running scrapers.");
    } finally {
      setActionBusy(null);
    }
  }


  async function handleFixLocations() {
    setActionBusy("fix-locations");
    setMaintenanceResult(null);
    try {
      const res = await runFixDuplicateLocations();
      setMaintenanceResult(
        `Remapped ${res.remapped_jobs} jobs, deleted ${res.deleted_locations} duplicate locations (${res.unresolved_kept} unresolved kept).`
      );
      await loadOverview(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to clean duplicate locations.");
    } finally {
      setActionBusy(null);
    }
  }

  async function handleInspectAlertLogs(alert: AdminAlertSummary) {
    setSelectedAlert(alert);
    setLoadingAlertLogs(true);
    try {
      const logs = await fetchAdminAlertLogs(alert.id);
      setSelectedAlertLogs(logs);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load alert delivery logs.");
    } finally {
      setLoadingAlertLogs(false);
    }
  }

  async function handleRetriggerAlert(alert: AdminAlertSummary) {
    setActionBusy(`retrigger-${alert.id}`);
    setAlertActionMessage(null);
    try {
      const res = await retriggerAdminAlert(alert.id);
      setAlertActionMessage(`${alert.saved_search_name} (${alert.user_email}): ${res.message}`);
      await loadOverview(true);
      if (selectedAlert?.id === alert.id) {
        await handleInspectAlertLogs(alert);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to retrigger alert.");
    } finally {
      setActionBusy(null);
    }
  }


  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-slate-600 dark:bg-slate-950 dark:text-slate-300">
        <Loader2 className="mr-2 h-5 w-5 animate-spin" /> Loading Admin Dashboard...
      </div>
    );
  }

  const schedulerHb = data?.workers.find((w) => w.worker_name === "digest_scheduler");
  const scraperHb = data?.workers.find((w) => w.worker_name === "scraper_worker");
  const scraperOffline =
    !scraperHb || (nowMs - new Date(scraperHb.last_heartbeat_at).getTime()) / 60000 > 3;

  return (
    <main className="min-h-screen bg-slate-50 px-4 py-6 text-slate-900 dark:bg-slate-950 dark:text-slate-100 sm:px-8">
      <div className="mx-auto max-w-6xl space-y-6">
        {/* Header */}
        <header className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> Back to JobRadar
            </Link>
            <div>
              <h1 className="flex items-center gap-2 text-lg font-semibold">
                <ShieldCheck className="h-5 w-5 text-indigo-600 dark:text-indigo-400" />
                Admin &amp; Scraper Control Center
              </h1>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Monitor background workers, trigger/stop scrapers, inspect errors, and manage data.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setAutoRefresh((prev) => !prev)}
              className={`rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                autoRefresh
                  ? "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
                  : "border-slate-200 bg-white text-slate-600 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300"
              }`}
            >
              Auto-refresh: {autoRefresh ? "ON (10s)" : "OFF"}
            </button>
            <button
              type="button"
              disabled={refreshing}
              onClick={() => loadOverview(false)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60 dark:bg-slate-100 dark:text-slate-900"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </header>

        {error && (
          <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300">
            {error}
          </div>
        )}

        {data && (
          <>
            {/* Stats Strip */}
            <section className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
              {[
                { label: "Active Jobs", value: data.stats.active_jobs },
                { label: "Total Jobs", value: data.stats.total_jobs },
                { label: "Companies", value: data.stats.total_companies },
                { label: "Users", value: data.stats.total_users },
                { label: "Active Alerts", value: data.stats.active_alerts },
                { label: "Partial Locations", value: data.stats.partial_locations },
              ].map((item) => (
                <div
                  key={item.label}
                  className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-xs dark:border-slate-800 dark:bg-slate-900"
                >
                  <p className="text-[11px] font-medium text-slate-500 dark:text-slate-400">{item.label}</p>
                  <p className="mt-1 text-xl font-bold">{item.value.toLocaleString()}</p>
                </div>
              ))}
            </section>

            {/* Background Worker Health */}
            <section className="grid gap-4 md:grid-cols-2">
              {[
                {
                  title: "Scraper Worker",
                  subtitle: "uv run python worker.py (in scraper/)",
                  hb: scraperHb,
                  staleMins: 3,
                },
                {
                  title: "Digest Scheduler",
                  subtitle: "uv run python -m scripts.run_scheduler (in backend/)",
                  hb: schedulerHb,
                  staleMins: 20,
                },
              ].map((w) => {
                const health = getWorkerHealth(w.hb, w.staleMins);
                return (
                  <div
                    key={w.title}
                    className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs dark:border-slate-800 dark:bg-slate-900"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <h2 className="flex items-center gap-2 text-sm font-semibold">
                          <Activity className="h-4 w-4 text-blue-600 dark:text-blue-400" />
                          {w.title}
                        </h2>
                        <p className="mt-0.5 font-mono text-[11px] text-slate-500 dark:text-slate-400">
                          {w.subtitle}
                        </p>
                      </div>
                      <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${health.tone}`}>
                        {health.label}
                      </span>
                    </div>
                    <div className="mt-3 space-y-1 text-xs text-slate-600 dark:text-slate-300">
                      <p>
                        <span className="font-medium text-slate-500 dark:text-slate-400">Current task:</span>{" "}
                        {w.hb?.current_task || "—"}
                      </p>
                      <p>
                        <span className="font-medium text-slate-500 dark:text-slate-400">Last heartbeat:</span>{" "}
                        {w.hb ? new Date(w.hb.last_heartbeat_at).toLocaleString() : "Never"}
                      </p>
                      {w.hb?.last_error && (
                        <p className="rounded-lg bg-red-50 px-2.5 py-1.5 text-[11px] text-red-700 dark:bg-red-950/40 dark:text-red-300">
                          Last error: {w.hb.last_error}
                        </p>
                      )}
                    </div>
                  </div>
                );
              })}
            </section>

            {/* Scraper Site Controls */}
            <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs dark:border-slate-800 dark:bg-slate-900">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h2 className="flex items-center gap-2 text-sm font-semibold">
                  <Clock className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
                  Scraper Schedules &amp; Parallel Controls
                </h2>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={selectedSites.length === 0 || actionBusy === "trigger-batch"}
                    onClick={handleRunSelected}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
                  >
                    <Play className="h-3.5 w-3.5" />
                    Run Selected ({selectedSites.length})
                  </button>
                  {data.recent_runs.some((r) => r.status === "RUNNING") && (
                    <button
                      type="button"
                      disabled={actionBusy === "stop-all"}
                      onClick={handleStopAllRunning}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-red-200 bg-red-50 px-3 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-100 disabled:opacity-50 dark:border-red-900 dark:bg-red-950/60 dark:text-red-300"
                    >
                      <Square className="h-3.5 w-3.5" />
                      Abort All Running
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={actionBusy === "fix-locations"}
                    onClick={handleFixLocations}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
                  >
                    <Wrench className="h-3.5 w-3.5" />
                    {actionBusy === "fix-locations" ? "Cleaning..." : "Clean Duplicate Locations"}
                  </button>
                </div>
              </div>

              {maintenanceResult && (
                <div className="mb-3 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-300">
                  {maintenanceResult}
                </div>
              )}

              {scraperOffline && data.scrapers.some((s) => s.trigger_requested) && (
                <div className="mb-3 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-800 dark:bg-amber-950/50 dark:text-amber-200">
                  Scraper Worker is offline, so queued runs are waiting. Start it with{" "}
                  <code className="rounded bg-amber-100 px-1.5 py-0.5 font-mono text-[11px] dark:bg-amber-900/60">
                    cd scraper &amp;&amp; uv run python worker.py
                  </code>{" "}
                  to run queued &amp; scheduled scrapers in parallel.
                </div>
              )}

              <div className="grid gap-3 md:grid-cols-2">
                {data.scrapers.map((cfg) => {
                  const activeRun = data.recent_runs.find(
                    (r) => r.site_key === cfg.site_key && r.status === "RUNNING"
                  );
                  const isChecked = selectedSites.includes(cfg.site_key);
                  return (
                  <div
                    key={cfg.id}
                    className={`rounded-xl border p-3.5 transition ${
                      isChecked
                        ? "border-indigo-400 bg-indigo-50/40 dark:border-indigo-700 dark:bg-indigo-950/20"
                        : "border-slate-200 bg-slate-50/70 dark:border-slate-800 dark:bg-slate-800/40"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <label className="flex cursor-pointer items-start gap-2.5">
                        <input
                          type="checkbox"
                          checked={isChecked}
                          onChange={() => toggleSiteSelection(cfg.site_key)}
                          className="mt-1 h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                        />
                        <div>
                          <p className="text-sm font-semibold">{cfg.display_name}</p>
                          <p className="text-[11px] text-slate-500 dark:text-slate-400">
                            Last run: {cfg.last_run_at ? new Date(cfg.last_run_at).toLocaleString() : "Never"}
                          </p>
                          {activeRun && (
                            <p className="mt-0.5 text-[11px] font-medium text-blue-600 dark:text-blue-400">
                              Running: {activeRun.processed_new + activeRun.failed_count + activeRun.skipped_closed}/{activeRun.pending_count || "?"} · {formatEta(activeRun.eta_seconds)}
                            </p>
                          )}
                        </div>
                      </label>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          disabled={actionBusy === `toggle-${cfg.site_key}`}
                          onClick={() => handleToggleScraper(cfg.site_key, cfg.is_enabled)}
                          className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-semibold ${
                            cfg.is_enabled
                              ? "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
                              : "border-slate-300 bg-white text-slate-600 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300"
                          }`}
                        >
                          {cfg.is_enabled ? (
                            <>
                              <Pause className="h-3 w-3" /> Enabled
                            </>
                          ) : (
                            <>
                              <Play className="h-3 w-3" /> Paused
                            </>
                          )}
                        </button>
                        {activeRun ? (
                          <button
                            type="button"
                            disabled={actionBusy === `stop-${activeRun.id}`}
                            onClick={() => handleStopRun(activeRun.id)}
                            className="inline-flex items-center gap-1 rounded-lg border border-red-200 bg-red-50 px-2.5 py-1 text-[11px] font-semibold text-red-700 hover:bg-red-100 disabled:opacity-60 dark:border-red-900 dark:bg-red-950/60 dark:text-red-300"
                          >
                            <Square className="h-3 w-3" />
                            {activeRun.stop_requested ? "Force Stop" : "Abort"}
                          </button>
                        ) : (
                          <button
                            type="button"
                            disabled={actionBusy === `trigger-${cfg.site_key}` || cfg.trigger_requested}
                            onClick={() => handleTriggerRun(cfg.site_key)}
                            className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-slate-800 disabled:opacity-60 dark:bg-slate-100 dark:text-slate-900"
                          >
                            <Play className="h-3 w-3" />
                            {cfg.trigger_requested ? "Queued..." : "Run Now"}
                          </button>
                        )}
                      </div>
                    </div>

                    <div className="mt-3 flex items-center gap-2 text-xs">
                      <span className="text-slate-500 dark:text-slate-400">Schedule every:</span>
                      {[6, 12, 24, 48].map((hrs) => (
                        <button
                          key={hrs}
                          type="button"
                          disabled={actionBusy === `interval-${cfg.site_key}`}
                          onClick={() => handleIntervalChange(cfg.site_key, hrs)}
                          className={`rounded-lg border px-2 py-0.5 text-[11px] font-medium ${
                            cfg.interval_hours === hrs
                              ? "border-slate-900 bg-slate-900 text-white dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900"
                              : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300"
                          }`}
                        >
                          {hrs}h
                        </button>
                      ))}
                    </div>
                  </div>
                  );
                })}
              </div>
            </section>

            {/* Alert Digest Monitor & Retrigger */}
            <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs dark:border-slate-800 dark:bg-slate-900">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h2 className="flex items-center gap-2 text-sm font-semibold">
                  <Bell className="h-4 w-4 text-amber-500" />
                  Alert Digest Status &amp; Retrigger
                </h2>
                <span
                  className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                    data.stats.smtp_configured
                      ? "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
                      : "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-800 dark:bg-amber-950/60 dark:text-amber-300"
                  }`}
                >
                  {data.stats.smtp_configured
                    ? "SMTP Email: Live"
                    : "SMTP Email: Dry-Run (add SMTP_USER & SMTP_PASSWORD in .env)"}
                </span>
              </div>

              {alertActionMessage && (
                <div className="mb-3 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-300">
                  {alertActionMessage}
                </div>
              )}

              {data.alerts.length === 0 ? (
                <p className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-center text-xs text-slate-500 dark:border-slate-800 dark:bg-slate-800/40 dark:text-slate-400">
                  No scheduled job alerts configured yet.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wider text-slate-500 dark:border-slate-800 dark:text-slate-400">
                        <th className="py-2 pr-3">Saved View</th>
                        <th className="py-2 pr-3">User</th>
                        <th className="py-2 pr-3">Schedule</th>
                        <th className="py-2 pr-3">Last Sent</th>
                        <th className="py-2 pr-3">Sent Jobs</th>
                        <th className="py-2 pr-3">Status</th>
                        <th className="py-2 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                      {data.alerts.map((al) => (
                        <tr key={al.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/30">
                          <td className="py-2.5 pr-3 font-semibold">{al.saved_search_name}</td>
                          <td className="py-2.5 pr-3 text-slate-600 dark:text-slate-300">{al.user_email}</td>
                          <td className="py-2.5 pr-3 text-slate-500 dark:text-slate-400">
                            {al.days_of_week.join(", ")} @ {al.preferred_time} ({al.timezone})
                          </td>
                          <td className="py-2.5 pr-3 text-slate-500 dark:text-slate-400">
                            {al.last_sent_at ? new Date(al.last_sent_at).toLocaleString() : "Not sent yet"}
                          </td>
                          <td className="py-2.5 pr-3 font-medium">{al.total_sent_jobs}</td>
                          <td className="py-2.5 pr-3">
                            <span
                              className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                                al.is_active
                                  ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300"
                                  : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400"
                              }`}
                            >
                              {al.is_active ? "Active" : "Paused"}
                            </span>
                          </td>
                          <td className="py-2.5 text-right">
                            <div className="inline-flex items-center gap-2">
                              <button
                                type="button"
                                onClick={() => handleInspectAlertLogs(al)}
                                className="rounded-lg border border-slate-200 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
                              >
                                Details &amp; Logs
                              </button>
                              <button
                                type="button"
                                disabled={actionBusy === `retrigger-${al.id}`}
                                onClick={() => handleRetriggerAlert(al)}
                                className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-slate-800 disabled:opacity-60 dark:bg-slate-100 dark:text-slate-900"
                              >
                                <Play className="h-3 w-3" />
                                {actionBusy === `retrigger-${al.id}` ? "Sending..." : "Retrigger"}
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {selectedAlert && (
                <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 dark:border-slate-800 dark:bg-slate-800/40">
                  <div className="flex items-center justify-between gap-2">
                    <div className="text-xs">
                      <p className="font-semibold">
                        Alert Details · {selectedAlert.saved_search_name} ({selectedAlert.user_email})
                      </p>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400">
                        Max {selectedAlert.max_jobs} jobs · {selectedAlert.days_of_week.join(", ")} at{" "}
                        {selectedAlert.preferred_time} ({selectedAlert.timezone})
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => setSelectedAlert(null)}
                      className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium dark:border-slate-700"
                    >
                      Close
                    </button>
                  </div>

                  {loadingAlertLogs ? (
                    <div className="flex items-center py-4 text-xs text-slate-500">
                      <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading delivery logs...
                    </div>
                  ) : selectedAlertLogs.length === 0 ? (
                    <p className="mt-3 text-xs text-slate-500 dark:text-slate-400">
                      No jobs have been delivered for this alert yet. Click &ldquo;Retrigger&rdquo; to test sending now.
                    </p>
                  ) : (
                    <div className="mt-3 max-h-56 space-y-1.5 overflow-y-auto">
                      {selectedAlertLogs.map((log) => (
                        <div
                          key={log.id}
                          className="flex items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-900"
                        >
                          <a
                            href={log.job_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex min-w-0 items-center gap-1 font-medium text-slate-900 hover:text-blue-600 hover:underline dark:text-slate-100 dark:hover:text-blue-400"
                          >
                            <span className="truncate">{log.job_title}</span>
                            <ExternalLink className="h-3 w-3 shrink-0" />
                          </a>
                          <span className="shrink-0 text-[11px] text-slate-400">
                            {new Date(log.sent_at).toLocaleString()}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </section>

            {/* Run History & Error Logs */}
            <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs dark:border-slate-800 dark:bg-slate-900">
              <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold">
                <Database className="h-4 w-4 text-slate-600 dark:text-slate-300" />
                Recent Scraper Runs &amp; Error Logs
              </h2>

              {data.recent_runs.length === 0 ? (
                <p className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-center text-xs text-slate-500 dark:border-slate-800 dark:bg-slate-800/40 dark:text-slate-400">
                  No scraper runs recorded yet. Start a run via CLI or click &ldquo;Run Now&rdquo; above.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wider text-slate-500 dark:border-slate-800 dark:text-slate-400">
                        <th className="py-2 pr-3">Site</th>
                        <th className="py-2 pr-3">Status</th>
                        <th className="py-2 pr-3">Trigger</th>
                        <th className="py-2 pr-3">Listed</th>
                        <th className="py-2 pr-3">New</th>
                        <th className="py-2 pr-3">Skipped</th>
                        <th className="py-2 pr-3">Deactivated</th>
                        <th className="py-2 pr-3">Failed</th>
                        <th className="py-2 pr-3">Duration / ETA</th>
                        <th className="py-2 pr-3">Started</th>
                        <th className="py-2 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                      {data.recent_runs.map((run) => (
                        <tr key={run.id} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/30">
                          <td className="py-2.5 pr-3 font-semibold">{run.site_key}</td>
                          <td className="py-2.5 pr-3">
                            <span
                              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                                run.status === "SUCCESS"
                                  ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300"
                                  : run.status === "FAILED"
                                  ? "bg-red-50 text-red-700 dark:bg-red-950/60 dark:text-red-300"
                                  : run.status === "RUNNING"
                                  ? "bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300"
                                  : "bg-amber-50 text-amber-700 dark:bg-amber-950/60 dark:text-amber-300"
                              }`}
                            >
                              {run.status === "SUCCESS" && <CheckCircle2 className="h-3 w-3" />}
                              {run.status === "FAILED" && <XCircle className="h-3 w-3" />}
                              {run.status === "RUNNING" && <Loader2 className="h-3 w-3 animate-spin" />}
                              {run.status}
                            </span>
                          </td>
                          <td className="py-2.5 pr-3 text-slate-500 dark:text-slate-400">{run.triggered_by}</td>
                          <td className="py-2.5 pr-3">{run.total_listed}</td>
                          <td className="py-2.5 pr-3 font-medium text-emerald-600 dark:text-emerald-400">
                            {run.processed_new}
                          </td>
                          <td className="py-2.5 pr-3">{run.skipped_existing}</td>
                          <td className="py-2.5 pr-3">{run.deactivated_count}</td>
                          <td className="py-2.5 pr-3 font-medium text-red-600 dark:text-red-400">
                            {run.failed_count}
                          </td>
                          <td className="py-2.5 pr-3 text-slate-500 dark:text-slate-400">
                            {run.status === "RUNNING"
                              ? `${formatDuration(run.started_at, null)} · ${formatEta(run.eta_seconds)}`
                              : formatDuration(run.started_at, run.finished_at)}
                          </td>
                          <td className="py-2.5 pr-3 text-slate-500 dark:text-slate-400">
                            {new Date(run.started_at).toLocaleString()}
                          </td>
                          <td className="py-2.5 text-right">
                            <div className="inline-flex items-center gap-2">
                              {run.status === "RUNNING" && (
                                <button
                                  type="button"
                                  disabled={actionBusy === `stop-${run.id}`}
                                  onClick={() => handleStopRun(run.id)}
                                  className="inline-flex items-center gap-1 rounded-lg border border-red-200 px-2 py-1 text-[11px] font-medium text-red-600 hover:bg-red-50 disabled:opacity-60 dark:border-red-900 dark:text-red-400"
                                >
                                  <Square className="h-3 w-3" />
                                  {run.stop_requested ? "Force Stop" : "Stop"}
                                </button>
                              )}
                              {(run.error_message || run.error_logs.length > 0) && (
                                <button
                                  type="button"
                                  onClick={() => setSelectedRun(run)}
                                  className="inline-flex items-center gap-1 rounded-lg border border-amber-200 bg-amber-50 px-2 py-1 text-[11px] font-medium text-amber-800 hover:bg-amber-100 dark:border-amber-800 dark:bg-amber-950/50 dark:text-amber-300"
                                >
                                  <AlertTriangle className="h-3 w-3" />
                                  Errors ({run.error_logs.length || 1})
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            {/* Error Inspector Panel */}
            {selectedRun && (
              <section className="rounded-2xl border border-red-200 bg-white p-4 shadow-xs dark:border-red-900 dark:bg-slate-900">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-red-700 dark:text-red-300">
                    Error Details · {selectedRun.site_key} ({new Date(selectedRun.started_at).toLocaleString()})
                  </h3>
                  <button
                    type="button"
                    onClick={() => setSelectedRun(null)}
                    className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium dark:border-slate-700"
                  >
                    Close
                  </button>
                </div>
                {selectedRun.error_message && (
                  <div className="mt-2 rounded-xl bg-red-50 p-3 font-mono text-[11px] text-red-800 dark:bg-red-950/50 dark:text-red-200">
                    {selectedRun.error_message}
                  </div>
                )}
                {selectedRun.error_logs.length > 0 && (
                  <div className="mt-3 max-h-64 space-y-1.5 overflow-y-auto">
                    {selectedRun.error_logs.map((entry, idx) => (
                      <div
                        key={`${entry.job_id}-${idx}`}
                        className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-[11px] dark:border-slate-800 dark:bg-slate-800/50"
                      >
                        <div className="flex items-center justify-between font-semibold">
                          <span>Job ID: {entry.job_id}</span>
                          <span className="text-slate-400">{new Date(entry.timestamp).toLocaleString()}</span>
                        </div>
                        <p className="mt-1 font-mono text-red-700 dark:text-red-300">{entry.error}</p>
                      </div>
                    ))}
                  </div>
                )}
              </section>
            )}
          </>
        )}
      </div>
    </main>
  );
}
