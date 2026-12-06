"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, KeyboardEvent, useEffect, useState } from "react";
import { ArrowRight, Loader2, MapPin, Plus, Radar, Sparkles, X } from "lucide-react";
import { fetchLocations, fetchUserProfile, getAccessToken, parseResumeProfile, upsertUserProfile } from "@/lib/api";
import type { LocationItem, WorkMode } from "@/types/jobradar";

const ROLE_PRESETS = [
  "Backend Engineer",
  "Full Stack Engineer",
  "Frontend Engineer",
  "AI / ML Engineer",
  "Data Engineer",
  "DevOps / Cloud Engineer",
];

const SKILL_PRESETS = [
  "Python",
  "Java",
  "TypeScript",
  "React",
  "FastAPI",
  "Node.js",
  "PostgreSQL",
  "AWS",
  "Kubernetes",
  "Docker",
];

const EXP_PRESETS: { label: string; years: number }[] = [
  { label: "0–1 yrs", years: 0 },
  { label: "1–3 yrs", years: 2 },
  { label: "3–5 yrs", years: 4 },
  { label: "5–8 yrs", years: 6 },
  { label: "8+ yrs", years: 9 },
];

const WORK_MODE_OPTIONS: { value: WorkMode; label: string }[] = [
  { value: "REMOTE", label: "Remote" },
  { value: "HYBRID", label: "Hybrid" },
  { value: "ONSITE", label: "Onsite" },
];

function formatLocation(loc: LocationItem): string {
  return [loc.city, loc.state, loc.country].filter(Boolean).join(", ");
}

export function OnboardingForm() {
  const router = useRouter();
  const [loadingInitial, setLoadingInitial] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [targetRoles, setTargetRoles] = useState<string[]>([]);
  const [roleInput, setRoleInput] = useState("");
  const [skills, setSkills] = useState<string[]>([]);
  const [skillInput, setSkillInput] = useState("");
  const [experienceYears, setExperienceYears] = useState<number | null>(null);
  const [workModes, setWorkModes] = useState<WorkMode[]>([]);
  const [selectedLocations, setSelectedLocations] = useState<LocationItem[]>([]);
  const [locationQuery, setLocationQuery] = useState("");
  const [locationResults, setLocationResults] = useState<LocationItem[]>([]);
  const [summary, setSummary] = useState("");
  const [showResumeImport, setShowResumeImport] = useState(false);
  const [resumeText, setResumeText] = useState("");
  const [parsingResume, setParsingResume] = useState(false);
  const [resumeError, setResumeError] = useState<string | null>(null);

  useEffect(() => {
    if (!getAccessToken()) {
      router.replace("/login");
      return;
    }
    async function load() {
      try {
        const existing = await fetchUserProfile();
        if (existing) {
          setTargetRoles(existing.target_roles || []);
          setSkills(existing.skills || []);
          setExperienceYears(existing.experience_years ?? null);
          setWorkModes(existing.preferred_work_modes || []);
          setSummary(existing.summary || "");
          if (existing.preferred_location_ids?.length) {
            setSelectedLocations(
              existing.preferred_location_ids.map((id) => ({ id, country: id.slice(0, 8) }))
            );
          }
        }
      } catch {
        // first-time onboarding
      } finally {
        setLoadingInitial(false);
      }
    }
    load();
  }, [router]);

  useEffect(() => {
    const trimmed = locationQuery.trim();
    const timer = setTimeout(async () => {
      if (!trimmed) {
        setLocationResults([]);
        return;
      }
      try {
        const found = await fetchLocations(trimmed);
        setLocationResults(found);
      } catch {
        // ignore
      }
    }, trimmed ? 250 : 0);
    return () => clearTimeout(timer);
  }, [locationQuery]);

  function toggleItem<T>(list: T[], item: T): T[] {
    return list.includes(item) ? list.filter((x) => x !== item) : [...list, item];
  }

  function addCustomTag(
    value: string,
    setValue: (v: string) => void,
    list: string[],
    setList: (next: string[]) => void
  ) {
    const cleaned = value.trim();
    if (!cleaned) return;
    if (!list.some((x) => x.toLowerCase() === cleaned.toLowerCase())) {
      setList([...list, cleaned]);
    }
    setValue("");
  }

  async function handleParseResume() {
    if (resumeText.trim().length < 20) {
      setResumeError("Paste at least a few lines of your resume first.");
      return;
    }
    setParsingResume(true);
    setResumeError(null);
    try {
      const parsed = await parseResumeProfile(resumeText.trim());
      if (parsed.target_roles.length) setTargetRoles(parsed.target_roles);
      if (parsed.skills.length) setSkills(parsed.skills);
      if (parsed.experience_years != null) setExperienceYears(parsed.experience_years);
      if (parsed.preferred_work_modes.length) setWorkModes(parsed.preferred_work_modes);
      if (parsed.summary) setSummary(parsed.summary);
      setShowResumeImport(false);
    } catch (err) {
      setResumeError(err instanceof Error ? err.message : "Failed to parse resume.");
    } finally {
      setParsingResume(false);
    }
  }

  function handleTagKeyDown(
    e: KeyboardEvent<HTMLInputElement>,
    value: string,
    setValue: (v: string) => void,
    list: string[],
    setList: (next: string[]) => void
  ) {
    if (e.key === "Enter") {
      e.preventDefault();
      addCustomTag(value, setValue, list, setList);
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await upsertUserProfile({
        target_roles: targetRoles,
        skills,
        experience_years: experienceYears,
        preferred_work_modes: workModes,
        preferred_location_ids: selectedLocations.map((l) => l.id),
        summary: summary.trim() || null,
      });
      router.push("/");
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save career profile.");
    } finally {
      setSaving(false);
    }
  }

  if (loadingInitial) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 dark:bg-slate-950">
        <Loader2 className="h-6 w-6 animate-spin text-slate-400" />
      </div>
    );
  }

  return (
    <main className="min-h-screen bg-slate-50 px-4 py-10 dark:bg-slate-950">
      <div className="mx-auto max-w-2xl">
        <div className="mb-6 flex items-center justify-between">
          <Link href="/" className="inline-flex items-center gap-2.5 text-slate-900 dark:text-slate-100">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900">
              <Radar className="h-4 w-4" />
            </span>
            <span className="text-lg font-bold tracking-tight">JobRadar</span>
          </Link>

          <Link
            href="/"
            className="text-xs font-medium text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
          >
            Skip for now →
          </Link>
        </div>

        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900 sm:p-8">
          <div className="mb-6">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-50 px-2.5 py-1 text-[11px] font-semibold text-blue-700 dark:bg-blue-950/60 dark:text-blue-300">
              <Sparkles className="h-3 w-3" /> Takes ~30 seconds
            </span>
            <h1 className="mt-2.5 text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-100">
              Tell us what roles fit you
            </h1>
            <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
              Tap a few options below so JobRadar can rank relevant openings and keep your future digest alerts focused.
            </p>
          </div>

          <form onSubmit={handleSubmit} className="space-y-6">
            {error && (
              <div className="rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300">
                {error}
              </div>
            )}

            {/* Optional AI Resume Auto-Fill */}
            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 dark:border-slate-800 dark:bg-slate-800/40">
              <div className="flex items-center justify-between gap-2">
                <div className="text-xs">
                  <p className="font-semibold text-slate-800 dark:text-slate-100">
                    Have a resume? Auto-fill in one click
                  </p>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    Paste your resume text and let local AI populate your roles, skills, and summary.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setShowResumeImport((prev) => !prev)}
                  className="shrink-0 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] font-semibold text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
                >
                  {showResumeImport ? "Hide" : "Paste resume"}
                </button>
              </div>

              {showResumeImport && (
                <div className="mt-3 space-y-2">
                  {resumeError && (
                    <div className="rounded-lg border border-red-200 bg-red-50 px-2.5 py-1.5 text-[11px] text-red-700 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300">
                      {resumeError}
                    </div>
                  )}
                  <textarea
                    rows={4}
                    value={resumeText}
                    onChange={(e) => setResumeText(e.target.value)}
                    placeholder="Paste your resume or LinkedIn About/Experience text here..."
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-900 outline-none focus:border-slate-900 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                  />
                  <div className="flex justify-end">
                    <button
                      type="button"
                      disabled={parsingResume}
                      onClick={handleParseResume}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60 dark:bg-slate-100 dark:text-slate-900"
                    >
                      {parsingResume ? (
                        <>
                          <Loader2 className="h-3.5 w-3.5 animate-spin" /> Extracting...
                        </>
                      ) : (
                        <>
                          <Sparkles className="h-3.5 w-3.5" /> Auto-fill with AI
                        </>
                      )}
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* 1. Target Roles */}
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                1. Target Roles
              </label>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {ROLE_PRESETS.map((role) => (
                  <button
                    key={role}
                    type="button"
                    onClick={() => setTargetRoles((prev) => toggleItem(prev, role))}
                    className={`rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                      targetRoles.includes(role)
                        ? "border-slate-900 bg-slate-900 text-white dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900"
                        : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
                    }`}
                  >
                    {role}
                  </button>
                ))}
                {targetRoles
                  .filter((r) => !ROLE_PRESETS.includes(r))
                  .map((role) => (
                    <span
                      key={role}
                      className="inline-flex items-center gap-1 rounded-xl bg-slate-900 px-3 py-1.5 text-xs font-medium text-white dark:bg-slate-100 dark:text-slate-900"
                    >
                      {role}
                      <button type="button" onClick={() => setTargetRoles((prev) => prev.filter((x) => x !== role))}>
                        <X className="h-3 w-3" />
                      </button>
                    </span>
                  ))}
              </div>
              <div className="mt-2 flex gap-2">
                <input
                  type="text"
                  value={roleInput}
                  onChange={(e) => setRoleInput(e.target.value)}
                  onKeyDown={(e) => handleTagKeyDown(e, roleInput, setRoleInput, targetRoles, setTargetRoles)}
                  placeholder="Add custom role (press Enter)..."
                  className="flex-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-900 outline-none focus:border-slate-900 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100"
                />
                <button
                  type="button"
                  onClick={() => addCustomTag(roleInput, setRoleInput, targetRoles, setTargetRoles)}
                  className="inline-flex items-center gap-1 rounded-xl border border-slate-200 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
                >
                  <Plus className="h-3.5 w-3.5" /> Add
                </button>
              </div>
            </div>

            {/* 2. Top Skills */}
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                2. Top Skills / Stack
              </label>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {SKILL_PRESETS.map((skill) => (
                  <button
                    key={skill}
                    type="button"
                    onClick={() => setSkills((prev) => toggleItem(prev, skill))}
                    className={`rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                      skills.includes(skill)
                        ? "border-blue-600 bg-blue-600 text-white"
                        : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
                    }`}
                  >
                    {skill}
                  </button>
                ))}
                {skills
                  .filter((s) => !SKILL_PRESETS.includes(s))
                  .map((skill) => (
                    <span
                      key={skill}
                      className="inline-flex items-center gap-1 rounded-xl bg-blue-600 px-3 py-1.5 text-xs font-medium text-white"
                    >
                      {skill}
                      <button type="button" onClick={() => setSkills((prev) => prev.filter((x) => x !== skill))}>
                        <X className="h-3 w-3" />
                      </button>
                    </span>
                  ))}
              </div>
              <div className="mt-2 flex gap-2">
                <input
                  type="text"
                  value={skillInput}
                  onChange={(e) => setSkillInput(e.target.value)}
                  onKeyDown={(e) => handleTagKeyDown(e, skillInput, setSkillInput, skills, setSkills)}
                  placeholder="Add another skill (press Enter)..."
                  className="flex-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-900 outline-none focus:border-slate-900 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100"
                />
                <button
                  type="button"
                  onClick={() => addCustomTag(skillInput, setSkillInput, skills, setSkills)}
                  className="inline-flex items-center gap-1 rounded-xl border border-slate-200 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
                >
                  <Plus className="h-3.5 w-3.5" /> Add
                </button>
              </div>
            </div>

            {/* 3. Experience + 4. Work Mode */}
            <div className="grid gap-5 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                  3. Experience
                </label>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {EXP_PRESETS.map((exp) => (
                    <button
                      key={exp.label}
                      type="button"
                      onClick={() =>
                        setExperienceYears((prev) => (prev === exp.years ? null : exp.years))
                      }
                      className={`rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                        experienceYears === exp.years
                          ? "border-slate-900 bg-slate-900 text-white dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900"
                          : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
                      }`}
                    >
                      {exp.label}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                  4. Work Mode
                </label>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {WORK_MODE_OPTIONS.map((wm) => (
                    <button
                      key={wm.value}
                      type="button"
                      onClick={() => setWorkModes((prev) => toggleItem(prev, wm.value))}
                      className={`rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                        workModes.includes(wm.value)
                          ? "border-slate-900 bg-slate-900 text-white dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900"
                          : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
                      }`}
                    >
                      {wm.label}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {/* 5. Preferred Locations (Optional) */}
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                5. Preferred Locations <span className="font-normal normal-case">(optional)</span>
              </label>
              <div className="relative mt-2">
                <MapPin className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-400" />
                <input
                  type="text"
                  value={locationQuery}
                  onChange={(e) => setLocationQuery(e.target.value)}
                  placeholder="Search country, state, or city (leave empty for anywhere)..."
                  className="w-full rounded-xl border border-slate-200 bg-white py-2 pl-8 pr-3 text-xs text-slate-900 outline-none focus:border-slate-900 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100"
                />
              </div>
              {locationQuery.trim() && locationResults.length > 0 && (
                <div className="mt-1 max-h-36 overflow-y-auto rounded-xl border border-slate-200 bg-white p-1 shadow-sm dark:border-slate-700 dark:bg-slate-800">
                  {locationResults
                    .filter((l) => !selectedLocations.some((s) => s.id === l.id))
                    .slice(0, 12)
                    .map((loc) => (
                      <button
                        key={loc.id}
                        type="button"
                        onClick={() => {
                          setSelectedLocations((prev) => [...prev, loc]);
                          setLocationQuery("");
                        }}
                        className="block w-full rounded-lg px-2.5 py-1.5 text-left text-xs text-slate-700 hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-slate-700"
                      >
                        {formatLocation(loc)}
                      </button>
                    ))}
                </div>
              )}
              {selectedLocations.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {selectedLocations.map((loc) => (
                    <span
                      key={loc.id}
                      className="inline-flex items-center gap-1 rounded-lg bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-700 dark:bg-blue-950/60 dark:text-blue-300"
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
            </div>

            {/* 6. Optional Summary */}
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                6. Bio / Resume Highlights <span className="font-normal normal-case">(optional)</span>
              </label>
              <textarea
                rows={3}
                value={summary}
                onChange={(e) => setSummary(e.target.value)}
                placeholder="Optional: Paste a 2-sentence summary or key achievements for sharper AI matching..."
                className="mt-2 w-full rounded-xl border border-slate-200 bg-white p-3 text-xs text-slate-900 outline-none focus:border-slate-900 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100"
              />
            </div>

            <div className="flex items-center justify-between border-t border-slate-100 pt-4 dark:border-slate-800">
              <Link
                href="/"
                className="rounded-xl px-3.5 py-2 text-xs font-medium text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
              >
                Skip for now
              </Link>
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-5 py-2.5 text-xs font-semibold text-white transition hover:bg-slate-800 disabled:opacity-60 dark:bg-slate-100 dark:text-slate-900 dark:hover:bg-white"
              >
                {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <>Save &amp; Continue <ArrowRight className="h-4 w-4" /></>}
              </button>
            </div>
          </form>
        </section>
      </div>
    </main>
  );
}
