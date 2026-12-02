import { ArrowDown, ArrowUp, Check, ListChecks, Pencil, Plus, Trash2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { taskExecutionApi } from "../../../api/taskExecutionApi";

// A task's subtasks: the smaller steps that make it up, as a checklist.
// Whoever works the task ticks them off; the PM, Supervisor and admins shape
// the list (add - several at once by pasting lines - rename, reorder,
// remove). The task can't be submitted until every subtask is ticked, so
// the progress bar is what stands between the team and "Submit".

const isAdmin = user => user?.role === "admin" || user?.role === "super_admin";
export const canShapeSubtasks = (user, roles) => isAdmin(user) || roles.includes("project_manager") || roles.includes("site_supervisor");
const canTick = (user, roles) => isAdmin(user) || roles.length > 0;

export function TaskSubtasks({ projectId, task, user, roles, onCounts }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [draft, setDraft] = useState("");
  const [editing, setEditing] = useState(null); // { id, title }
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const input = useRef(null);
  const frozen = ["completed", "cancelled"].includes(task.lifecycle_status);
  const shape = canShapeSubtasks(user, roles) && !frozen;
  const tick = canTick(user, roles) && !frozen;
  const done = rows.filter(row => row.done).length;

  useEffect(() => {
    let live = true;
    // Started inside a promise so any failure (even a missing client
    // method) just means "no checklist" rather than breaking the drawer.
    Promise.resolve().then(() => taskExecutionApi.subtasks(projectId, task.id))
      .then(result => { if (live) setRows(result || []); })
      .catch(() => { if (live) setRows([]); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [projectId, task.id]);

  useEffect(() => { if (!loading) onCounts?.({ done, total: rows.length }); }, [done, rows.length, loading]); // eslint-disable-line react-hooks/exhaustive-deps

  async function run(key, operation) {
    setBusy(key);
    setError("");
    try { setRows(await operation()); return true; } catch (caught) { setError(caught?.message || "That didn't save."); return false; } finally { setBusy(""); }
  }

  async function add(event) {
    event?.preventDefault();
    // Pasting several lines adds one subtask per line.
    const titles = draft.split("\n").map(line => line.replace(/^[\s\-*•\d.)]+/, "").trim()).filter(Boolean);
    if (!titles.length) return;
    if (await run("add", () => taskExecutionApi.addSubtasks(projectId, task.id, titles))) { setDraft(""); input.current?.focus(); }
  }
  const toggle = row => run(row.id, () => taskExecutionApi.updateSubtask(projectId, task.id, row.id, { done: !row.done }));
  const remove = row => run(row.id, () => taskExecutionApi.removeSubtask(projectId, task.id, row.id));
  async function rename(event) {
    event.preventDefault();
    const title = editing.title.trim();
    const row = rows.find(item => item.id === editing.id);
    if (!title || title === row?.title) { setEditing(null); return; }
    if (await run(editing.id, () => taskExecutionApi.updateSubtask(projectId, task.id, editing.id, { title }))) setEditing(null);
  }
  function move(index, by) {
    const order = rows.map(row => row.id);
    [order[index], order[index + by]] = [order[index + by], order[index]];
    run("order", () => taskExecutionApi.reorderSubtasks(projectId, task.id, order));
  }

  if (loading) return null;
  if (!rows.length && !shape) return null;

  return <section className="rounded-[20px] border border-line bg-white p-5" aria-label="Subtasks">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h4 className="flex items-center gap-2 text-[15px] font-medium text-slate-950"><ListChecks size={16} className="text-slate-500" aria-hidden="true"/>Subtasks</h4>
      {rows.length > 0 && <span className={`text-xs ${done === rows.length ? "text-emerald-700" : "text-slate-500"}`}>{done} of {rows.length} done</span>}
    </div>
    {rows.length > 0 && <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-valuemin={0} aria-valuemax={rows.length} aria-valuenow={done} aria-label="Subtasks done">
      <div className={`h-full rounded-full transition-all ${done === rows.length ? "bg-emerald-500" : "bg-blue-600"}`} style={{ width: `${(done / rows.length) * 100}%` }}/>
    </div>}
    {rows.length === 0 && <p className="mt-2 text-sm text-slate-500">Break this task into smaller steps. It can only be submitted once every step is ticked off.</p>}

    {rows.length > 0 && <ul className="mt-3 grid gap-1">
      {rows.map((row, index) => <li key={row.id} className="group flex items-center gap-2 rounded-xl px-2 py-1.5 hover:bg-slate-50">
        <button type="button" onClick={() => toggle(row)} disabled={!tick || busy === row.id} aria-pressed={row.done} aria-label={`${row.done ? "Reopen" : "Tick off"} ${row.title}`}
          className={`grid size-5 shrink-0 place-items-center rounded-md border transition-colors ${row.done ? "border-emerald-600 bg-emerald-600 text-white" : "border-slate-300 bg-white hover:border-slate-500"} disabled:cursor-default`}>
          {row.done && <Check size={13} strokeWidth={3} aria-hidden="true"/>}
        </button>
        {editing?.id === row.id
          ? <form onSubmit={rename} className="flex min-w-0 flex-1 items-center gap-1">
              <input autoFocus value={editing.title} onChange={event => setEditing({ ...editing, title: event.target.value })} onKeyDown={event => event.key === "Escape" && setEditing(null)} aria-label="Subtask title"
                className="h-8 min-w-0 flex-1 rounded-lg border border-blue-600 px-2 text-sm outline-none"/>
              <button type="submit" className="grid size-8 place-items-center rounded-lg text-emerald-700 hover:bg-emerald-50" aria-label="Save title"><Check size={15}/></button>
              <button type="button" onClick={() => setEditing(null)} className="grid size-8 place-items-center rounded-lg text-slate-500 hover:bg-slate-100" aria-label="Cancel rename"><X size={15}/></button>
            </form>
          : <span className="min-w-0 flex-1 text-sm">
              <span className={row.done ? "text-slate-400 line-through" : "text-slate-900"}>{row.title}</span>
              {row.done && row.done_by_name && <span className="ml-2 text-xs text-slate-400">· {row.done_by_name}</span>}
            </span>}
        {shape && editing?.id !== row.id && <span className="flex shrink-0 gap-0.5 opacity-0 transition-opacity focus-within:opacity-100 group-hover:opacity-100">
          {index > 0 && <button type="button" onClick={() => move(index, -1)} className="grid size-7 place-items-center rounded-lg text-slate-500 hover:bg-slate-100" aria-label={`Move ${row.title} up`}><ArrowUp size={14}/></button>}
          {index < rows.length - 1 && <button type="button" onClick={() => move(index, 1)} className="grid size-7 place-items-center rounded-lg text-slate-500 hover:bg-slate-100" aria-label={`Move ${row.title} down`}><ArrowDown size={14}/></button>}
          <button type="button" onClick={() => setEditing({ id: row.id, title: row.title })} className="grid size-7 place-items-center rounded-lg text-slate-500 hover:bg-slate-100" aria-label={`Rename ${row.title}`}><Pencil size={13}/></button>
          <button type="button" onClick={() => remove(row)} className="grid size-7 place-items-center rounded-lg text-slate-500 hover:bg-rose-50 hover:text-rose-700" aria-label={`Remove ${row.title}`}><Trash2 size={13}/></button>
        </span>}
      </li>)}
    </ul>}

    {shape && <form onSubmit={add} className="mt-3 flex items-start gap-2">
      <textarea ref={input} rows={1} value={draft} onChange={event => setDraft(event.target.value)} aria-label="New subtask"
        onKeyDown={event => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); add(); } }}
        placeholder="Add a subtask - paste several lines to add many"
        className="min-h-9 flex-1 resize-none rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:border-blue-600"/>
      <button type="submit" disabled={!draft.trim() || busy === "add"} className="flex h-9 shrink-0 items-center gap-1 rounded-lg bg-slate-950 px-3 text-[13px] text-white disabled:opacity-40"><Plus size={14}/> Add</button>
    </form>}

    {error && <p role="alert" className="mt-2 text-sm text-rose-700">{error}</p>}
  </section>;
}
