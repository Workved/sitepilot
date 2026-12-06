import { CalendarClock, ChevronDown, ListChecks, Pencil, Plus, Sparkles, SquarePen, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { actorProjectRoles } from "../TaskDetailContent";
import { actualDates, ChangeDatesModal, daysBetweenIso, shortDate } from "../ChangeDatesModal";
import { RemoveTaskModal } from "../RemoveTaskModal";
import { EditTaskModal } from "../EditTaskModal";
import { TaskVendorDelegationForm, canAssignVendors } from "../TaskVendorDelegationForm";
import { Modal } from "../../../../components/ui";
import { groupByPhase, taskState, TONES } from "./calendarModel";

// The Execution calendar's List view: every task in a plain table, grouped
// by phase, where the plan is edited. The PM, Supervisor and admins change a
// task's dates from its row (and the tasks waiting on it can move along);
// the PM and admins can take a task out of the project. Clicking a row
// opens the task. The Gantt stays read-only.

const isAdmin = user => user?.role === "admin" || user?.role === "super_admin";
export const canChangeDates = (user, roles) => isAdmin(user) || roles.includes("project_manager") || roles.includes("site_supervisor");
// Mirrors task_lifecycle.py's `_can_cancel`.
export const canRemoveTasks = (user, roles) => isAdmin(user) || roles.includes("project_manager");
const FINISHED = ["completed", "cancelled"];
const NOT_STARTED = ["planned", "ready"];
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** Days a finished task beat its planned end by, if any. */
function finishedEarlyBy(task) {
  const finish = task.actual_finish_at?.slice(0, 10);
  if (task.lifecycle_status !== "completed" || !finish || !task.planned_end_date) return 0;
  return Math.max(0, daysBetweenIso(finish, task.planned_end_date));
}

export function TaskListView({ projectId, tasks, project, user, today, onOpenTask, onChanged, changes = [] }) {
  const roles = useMemo(() => actorProjectRoles(project, user), [project, user]);
  const mayChange = canChangeDates(user, roles);
  const mayRemove = canRemoveTasks(user, roles);
  const [closed, setClosed] = useState(() => new Set());
  const [editing, setEditing] = useState(null); // { task, preset }
  const [removing, setRemoving] = useState(null);
  const [editingTask, setEditingTask] = useState(null);
  const [vendorFor, setVendorFor] = useState(null);
  const mayAssignVendor = canAssignVendors(user, roles);
  const [notice, setNotice] = useState("");

  const groups = useMemo(() => groupByPhase(tasks), [tasks]);
  const byId = useMemo(() => new Map(tasks.map(task => [task.id, task])), [tasks]);
  const waitingOn = useMemo(() => {
    const map = new Map();
    for (const task of tasks) for (const id of task.predecessor_ids || []) map.set(id, [...(map.get(id) || []), task]);
    return map;
  }, [tasks]);
  const moved = useMemo(() => new Map(changes.map(change => [change.task_id, change])), [changes]);

  function toggle(phase) {
    setClosed(current => { const next = new Set(current); if (next.has(phase)) next.delete(phase); else next.add(phase); return next; });
  }
  async function afterSave(result) {
    const count = result?.moved_dependents?.length || 0;
    setNotice(`${editing.task.original_code} moved to ${shortDate(result.planned_start_date)} - ${shortDate(result.planned_end_date)}${count ? `, with ${plural(count, "task")} after it` : ""}.`);
    setEditing(null);
    await onChanged?.();
  }
  async function afterRemove() {
    setNotice(`${removing.original_code} was removed from this project.`);
    setRemoving(null);
    await onChanged?.();
  }

  return <section className="overflow-hidden rounded-[20px] border border-line bg-white" data-testid="task-list">
    <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2.5 text-xs text-slate-500">
      <span>{plural(tasks.length, "task")} in {plural(groups.length, "phase")}</span>
      {mayChange && <span className="hidden md:inline">· Click a task's dates to change them</span>}
      {notice && <span role="status" className="ml-auto rounded-full bg-emerald-50 px-2.5 py-1 text-emerald-800 ring-1 ring-emerald-200">{notice}</span>}
    </div>
    <div className="so-scroll overflow-x-auto">
      <table className="w-full min-w-[880px] border-collapse text-sm">
        <thead>
          <tr className="border-b border-line text-left text-xs text-slate-500">
            <th className="px-4 py-2.5 font-normal">Task</th>
            <th className="w-44 px-3 py-2.5 font-normal">Status</th>
            <th className="w-52 px-3 py-2.5 font-normal">Plan</th>
            <th className="w-16 px-3 py-2.5 text-right font-normal">Days</th>
            <th className="w-40 px-3 py-2.5 font-normal">Waits on</th>
            <th className="w-44 px-3 py-2.5 font-normal">Vendors</th>
            <th className="w-32 px-3 py-2.5"><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        {groups.map(group => {
          const open = !closed.has(group.phase);
          return <tbody key={group.phase}>
            <tr className="border-b border-line bg-slate-50/70">
              <td colSpan={7} className="px-2 py-1.5">
                <button type="button" onClick={() => toggle(group.phase)} aria-expanded={open} className="flex items-center gap-2 rounded-lg px-2 py-1 text-left hover:bg-slate-100">
                  <ChevronDown size={15} className={`text-slate-400 transition ${open ? "" : "-rotate-90"}`} aria-hidden="true"/>
                  <span className="text-[13px] font-medium text-slate-900">{group.phase}</span>
                  <span className="text-xs text-slate-500">{plural(group.tasks.length, "task")} · {group.pct}% done</span>
                </button>
              </td>
            </tr>
            {open && group.tasks.map(task => {
              const state = taskState(task, today);
              const finished = FINISHED.includes(task.lifecycle_status);
              const waiting = (waitingOn.get(task.id) || []).filter(item => item.lifecycle_status !== "cancelled");
              const early = finishedEarlyBy(task);
              const pullable = early > 0 && waiting.some(item => NOT_STARTED.includes(item.lifecycle_status));
              const editable = mayChange && task.lifecycle_status !== "cancelled";
              const preds = (task.predecessor_ids || []).map(id => byId.get(id)).filter(Boolean);
              const length = task.planned_start_date && task.planned_end_date ? daysBetweenIso(task.planned_start_date, task.planned_end_date) + 1 : null;
              const change = moved.get(task.id);
              return <tr key={task.id} data-testid={`list-row-${task.original_code}`} onClick={() => onOpenTask(task.id)}
                className={`group cursor-pointer border-b border-slate-100 hover:bg-blue-50/40 ${task.lifecycle_status === "cancelled" ? "text-slate-400" : ""}`}>
                <td className="px-4 py-2.5">
                  <div className="flex min-w-0 items-center gap-2">
                    <span className="shrink-0 rounded-md bg-slate-100 px-1.5 py-0.5 text-xs tabular-nums text-slate-600">{task.original_code}</span>
                    <span className={`truncate ${task.lifecycle_status === "cancelled" ? "line-through" : "text-slate-950"}`}>{task.title}</span>
                    {task.added_after_start && <span className="shrink-0 rounded-full bg-blue-50 px-1.5 text-[11px] leading-5 text-blue-700">Added</span>}
                    {task.subtasks_total > 0 && <span title={`${task.subtasks_done} of ${task.subtasks_total} subtasks done`}
                      className={`flex shrink-0 items-center gap-1 rounded-full px-1.5 text-[11px] leading-5 tabular-nums ${task.subtasks_done === task.subtasks_total ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"}`}>
                      <ListChecks size={11} aria-hidden="true"/>{task.subtasks_done}/{task.subtasks_total}
                    </span>}
                  </div>
                </td>
                <td className="px-3 py-2.5">
                  <span className={`text-[13px] ${TONES[state.tone]?.text || ""}`}>{state.label}</span>
                  {pullable && editable && <button type="button" onClick={event => { event.stopPropagation(); setEditing({ task, preset: actualDates(task) }); }}
                    className="mt-0.5 flex items-center gap-1 text-left text-xs text-emerald-700 hover:underline" title="Bring the plan in line, so the tasks after it can be planned earlier">
                    <Sparkles size={12} aria-hidden="true"/>{early}d early · Pull next tasks in
                  </button>}
                </td>
                <td className="px-3 py-2.5">
                  {editable
                    ? <button type="button" onClick={event => { event.stopPropagation(); setEditing({ task }); }} aria-label={`Change dates of ${task.original_code}`}
                        className="-mx-2 flex items-center gap-1.5 rounded-lg px-2 py-1 text-left tabular-nums text-slate-800 hover:bg-white hover:ring-1 hover:ring-slate-300">
                        {task.planned_start_date ? `${shortDate(task.planned_start_date)} - ${shortDate(task.planned_end_date)}` : <span className="text-blue-700">Set dates</span>}
                        <Pencil size={12} className="text-slate-400 opacity-0 group-hover:opacity-100" aria-hidden="true"/>
                      </button>
                    : <span className="tabular-nums text-slate-700">{task.planned_start_date ? `${shortDate(task.planned_start_date)} - ${shortDate(task.planned_end_date)}` : "No dates"}</span>}
                  {change && <span className="block text-[11px] text-violet-700" title={change.last_reason || undefined}>Moved {change.times_moved === 1 ? "once" : `${change.times_moved} times`}</span>}
                </td>
                <td className="px-3 py-2.5 text-right tabular-nums text-slate-600">{length ?? "-"}</td>
                <td className="px-3 py-2.5 text-xs text-slate-500" title={preds.map(p => `${p.original_code} · ${p.title}`).join("\n") || undefined}>
                  {preds.length ? `${preds.slice(0, 3).map(p => p.original_code).join(", ")}${preds.length > 3 ? ` +${preds.length - 3}` : ""}` : "-"}
                </td>
                <td className="px-3 py-2.5 text-[13px]">
                  {mayAssignVendor && !finished
                    ? <button type="button" onClick={event => { event.stopPropagation(); setVendorFor(task); }} aria-label={task.vendor_name ? `Change vendors for ${task.original_code}` : `Assign a vendor to ${task.original_code}`}
                        className={`-mx-2 flex max-w-full items-center gap-1 truncate rounded-lg px-2 py-1 text-left hover:bg-white hover:ring-1 hover:ring-slate-300 ${task.vendor_name ? "text-slate-800" : "text-blue-700"}`}>
                        {task.vendor_name ? <span className="truncate">{task.vendor_name}</span> : <><Plus size={13} aria-hidden="true"/> Assign</>}
                      </button>
                    : <span className="block truncate text-slate-600">{task.vendor_name || "-"}</span>}
                </td>
                <td className="px-3 py-2.5">
                  <div className="flex justify-end gap-0.5">
                    {editable && <button type="button" onClick={event => { event.stopPropagation(); setEditingTask(task); }} title="Edit task" aria-label={`Edit ${task.original_code}`}
                      className="grid size-8 place-items-center rounded-lg text-slate-500 hover:bg-slate-100 hover:text-slate-950"><SquarePen size={15}/></button>}
                    {editable && <button type="button" onClick={event => { event.stopPropagation(); setEditing({ task }); }} title="Change dates" aria-label={`Change dates for ${task.original_code}`}
                      className="grid size-8 place-items-center rounded-lg text-slate-500 hover:bg-slate-100 hover:text-slate-950"><CalendarClock size={15}/></button>}
                    {mayRemove && !finished && <button type="button" onClick={event => { event.stopPropagation(); setRemoving(task); }} title="Remove from project" aria-label={`Remove ${task.original_code} from project`}
                      className="grid size-8 place-items-center rounded-lg text-slate-500 hover:bg-rose-50 hover:text-rose-700"><Trash2 size={15}/></button>}
                  </div>
                </td>
              </tr>;
            })}
          </tbody>;
        })}
      </table>
    </div>

    {editing && <ChangeDatesModal projectId={projectId} task={editing.task} preset={editing.preset} onClose={() => setEditing(null)} onSaved={afterSave}/>}
    {editingTask && <EditTaskModal projectId={projectId} task={editingTask} onClose={() => setEditingTask(null)}
      onSaved={async () => { setNotice(`${editingTask.original_code} was updated.`); setEditingTask(null); await onChanged?.(); }}/>}
    {vendorFor && <Modal title={`Vendors for ${vendorFor.original_code}`} subtitle={vendorFor.title} onClose={() => { setVendorFor(null); onChanged?.(); }}>
      <TaskVendorDelegationForm projectId={projectId} task={vendorFor} user={user} roles={roles} onChanged={() => {}}/>
    </Modal>}
    {removing && <RemoveTaskModal projectId={projectId} task={removing} waiting={(waitingOn.get(removing.id) || []).filter(item => !FINISHED.includes(item.lifecycle_status))} onClose={() => setRemoving(null)} onRemoved={afterRemove}/>}
  </section>;
}
