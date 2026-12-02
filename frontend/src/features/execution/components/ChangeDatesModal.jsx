import { ArrowRight, CalendarClock } from "lucide-react";
import { useEffect, useState } from "react";
import { taskExecutionApi } from "../../../api/taskExecutionApi";
import { Button, Field, Input, Modal, Textarea } from "../../../components/ui";

// Change a task's planned dates - from the List view or the task drawer.
// Built so the common cases take two clicks: shift buttons and "match what
// happened" for dates, reason chips for the why. Before saving it shows
// exactly which later tasks move with it (the server's own preview), and
// moving them is one checkbox, on by default.

const DAY_MS = 86400000;
const toUtc = iso => Date.UTC(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10));
export const isoPlus = (iso, days) => new Date(toUtc(iso) + days * DAY_MS).toISOString().slice(0, 10);
export const daysBetweenIso = (from, to) => Math.round((toUtc(to) - toUtc(from)) / DAY_MS);
const SHORT = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
const WEEKDAY_SHORT = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
export const shortDate = iso => (iso ? SHORT.format(new Date(toUtc(iso))) : "-");
const longDate = iso => (iso ? WEEKDAY_SHORT.format(new Date(toUtc(iso))) : "-");
const isIso = value => /^\d{4}-\d{2}-\d{2}$/.test(value || "");
const plural = (n, word) => `${n} ${word}${Math.abs(n) === 1 ? "" : "s"}`;
export const signedDays = n => (n === 0 ? "same day" : `${n > 0 ? "+" : "−"}${plural(Math.abs(n), "day")}`);

export const REASONS = ["Finished early", "Started early", "Client request", "Material delay", "Vendor delay", "Site not ready", "Plan correction"];

/** What the recorded actuals suggest the plan should say, if they differ. */
export function actualDates(task) {
  const start = task.actual_start_at?.slice(0, 10);
  const finish = task.actual_finish_at?.slice(0, 10);
  if (!start) return null;
  if (task.lifecycle_status === "completed" && finish) return { start, end: finish < start ? start : finish, reason: finish < task.planned_end_date ? "Finished early" : "Plan correction" };
  if (start !== task.planned_start_date) {
    const length = task.planned_start_date && task.planned_end_date ? daysBetweenIso(task.planned_start_date, task.planned_end_date) : 0;
    return { start, end: isoPlus(start, length), reason: start < task.planned_start_date ? "Started early" : "Plan correction" };
  }
  return null;
}

export function ChangeDatesModal({ projectId, task, preset = null, onClose, onSaved }) {
  const fromStart = task.planned_start_date || "";
  const fromEnd = task.planned_end_date || "";
  const [start, setStart] = useState(preset?.start || fromStart);
  const [end, setEnd] = useState(preset?.end || fromEnd);
  const [chip, setChip] = useState(preset?.reason || "");
  const [detail, setDetail] = useState("");
  const [moveDependents, setMoveDependents] = useState(true);
  const [preview, setPreview] = useState(null);
  const [previewing, setPreviewing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const valid = isIso(start) && isIso(end) && end >= start;
  const changed = start !== fromStart || end !== fromEnd;
  const length = valid ? daysBetweenIso(start, end) + 1 : 0;
  const actual = actualDates(task);
  const reason = [chip, detail.trim()].filter(Boolean).join(": ");

  // Ask the server what would move, a moment after the dates settle.
  useEffect(() => {
    if (!valid || !changed) { setPreview(null); return undefined; }
    let live = true;
    setPreviewing(true);
    const timer = setTimeout(() => {
      taskExecutionApi.previewReschedule(projectId, task.id, { new_planned_start_date: start, new_planned_end_date: end })
        .then(result => { if (live) setPreview(result); })
        .catch(() => { if (live) setPreview(null); })
        .finally(() => { if (live) setPreviewing(false); });
    }, 250);
    return () => { live = false; clearTimeout(timer); };
  }, [projectId, task.id, start, end, valid, changed]);

  // Moving the start carries the end with it, so the task keeps its length.
  function changeStart(value) {
    if (isIso(value) && isIso(start) && isIso(end)) setEnd(isoPlus(end, daysBetweenIso(start, value)));
    setStart(value);
  }
  function shift(days) {
    if (!isIso(start) || !isIso(end)) return;
    setStart(isoPlus(start, days));
    setEnd(isoPlus(end, days));
  }
  function matchActual() {
    setStart(actual.start);
    setEnd(actual.end);
    if (!chip) setChip(actual.reason);
  }

  const dependents = preview?.dependents || [];
  const moving = moveDependents ? dependents.length : 0;

  async function save(event) {
    event?.preventDefault();
    if (!valid) return setError("The end date can't be before the start date.");
    if (!reason) return setError("Pick a reason or write one, so the team knows why the plan moved.");
    setSaving(true);
    setError("");
    try {
      const result = await taskExecutionApi.reschedule(projectId, task.id, {
        new_planned_start_date: start, new_planned_end_date: end, reason, move_dependents: moveDependents && dependents.length > 0,
      });
      await onSaved?.(result);
    } catch (caught) {
      setError(caught?.message || "The dates could not be changed.");
      setSaving(false);
    }
  }

  const footer = <div className="flex flex-wrap items-center justify-between gap-2">
    <p className="text-[13px] text-slate-600" aria-live="polite">
      {!changed ? "Pick new dates to continue." : moving > 0 ? `Moves ${task.original_code} and ${plural(moving, "task")} after it.` : `Moves ${task.original_code} only.`}
    </p>
    <div className="flex gap-2">
      <Button variant="ghost" onClick={onClose}>Cancel</Button>
      <Button onClick={save} loading={saving} disabled={!changed || !valid}>{moving > 0 ? `Save, move ${plural(moving + 1, "task")}` : "Save dates"}</Button>
    </div>
  </div>;

  return <Modal title="Change dates" subtitle={`${task.original_code} · ${task.title}`} onClose={onClose} footer={footer}>
    <form onSubmit={save} className="grid gap-5">
      <div className="flex flex-wrap items-center gap-2 rounded-2xl bg-canvas px-3.5 py-3 text-sm">
        <span className="text-slate-500">Now</span>
        <span className="text-slate-950">{longDate(fromStart)} - {longDate(fromEnd)}</span>
        {changed && valid && <><ArrowRight size={14} className="text-slate-400" aria-hidden="true"/><span className="font-medium text-slate-950">{longDate(start)} - {longDate(end)}</span>
          <span className="rounded-full bg-white px-2 py-0.5 text-xs text-slate-600 ring-1 ring-slate-200">{plural(length, "day")}</span></>}
      </div>

      <div className="grid gap-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Start"><Input type="date" value={start} onChange={event => changeStart(event.target.value)} required aria-label="Start"/></Field>
          <Field label="End" hint={valid ? `${plural(length, "day")} long` : undefined} error={isIso(start) && isIso(end) && end < start ? "Ends before it starts." : undefined}>
            <Input type="date" value={end} min={start || undefined} onChange={event => setEnd(event.target.value)} required aria-label="End"/>
          </Field>
        </div>
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Shift the task">
          <span className="mr-1 text-xs text-slate-500">Shift whole task</span>
          {[[-7, "−1 week"], [-1, "−1 day"], [1, "+1 day"], [7, "+1 week"]].map(([days, label]) =>
            <button key={days} type="button" onClick={() => shift(days)} className="h-8 rounded-lg border border-slate-200 bg-white px-2.5 text-[13px] text-slate-700 hover:border-slate-300">{label}</button>)}
          {actual && (actual.start !== start || actual.end !== end) && <button type="button" onClick={matchActual} className="h-8 rounded-lg bg-emerald-50 px-2.5 text-[13px] text-emerald-800 ring-1 ring-emerald-200 hover:bg-emerald-100">
            Match what happened: {shortDate(actual.start)} - {shortDate(actual.end)}
          </button>}
        </div>
      </div>

      <fieldset className="grid gap-2">
        <legend className="mb-1 text-sm font-medium text-slate-700">Why</legend>
        <div className="flex flex-wrap gap-1.5">
          {REASONS.map(option => <button key={option} type="button" aria-pressed={chip === option} onClick={() => setChip(current => (current === option ? "" : option))}
            className={`h-8 rounded-full px-3 text-[13px] transition-colors ${chip === option ? "bg-slate-950 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"}`}>{option}</button>)}
        </div>
        <Textarea value={detail} onChange={event => setDetail(event.target.value)} aria-label="Details" className="min-h-16" placeholder={chip ? "Add a detail (optional)" : "Or write the reason, e.g. Client approved the drawings early"}/>
      </fieldset>

      {changed && valid && <section className="rounded-2xl border border-line" aria-label="Tasks that move with it">
        {previewing && !preview ? <p className="p-3.5 text-sm text-slate-500">Checking which tasks wait on this one...</p>
          : dependents.length === 0 ? <p className="flex items-center gap-2 p-3.5 text-sm text-slate-600"><CalendarClock size={15} className="text-slate-400" aria-hidden="true"/>No unstarted tasks wait on this one, so nothing else moves.</p>
          : <>
            <label className="flex cursor-pointer items-start gap-3 border-b border-line p-3.5">
              <input type="checkbox" checked={moveDependents} onChange={event => setMoveDependents(event.target.checked)} className="mt-0.5 size-4 accent-slate-950"/>
              <span className="grid gap-0.5">
                <span className="text-sm font-medium text-slate-950">Also move the {plural(dependents.length, "task")} waiting on it</span>
                <span className="text-[13px] text-slate-500">They keep the same gaps and lengths, and never move before today or before their other predecessors. Started or finished work is left alone.</span>
              </span>
            </label>
            <ul className={`max-h-56 divide-y divide-slate-100 overflow-y-auto ${moveDependents ? "" : "opacity-50"}`}>
              {dependents.map(row => <li key={row.task_id} className="flex items-center gap-3 px-3.5 py-2 text-[13px]">
                <span className="w-14 shrink-0 tabular-nums text-slate-500">{row.original_code}</span>
                <span className="min-w-0 flex-1 truncate text-slate-900">{row.title}</span>
                <span className="shrink-0 tabular-nums text-slate-500">{shortDate(row.from_start)} <ArrowRight size={12} className="inline text-slate-400" aria-hidden="true"/> <span className="text-slate-950">{shortDate(row.to_start)}</span></span>
                <span className={`w-20 shrink-0 text-right tabular-nums ${row.days < 0 ? "text-emerald-700" : "text-amber-700"}`}>{signedDays(row.days)}</span>
              </li>)}
            </ul>
          </>}
      </section>}

      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    </form>
  </Modal>;
}
