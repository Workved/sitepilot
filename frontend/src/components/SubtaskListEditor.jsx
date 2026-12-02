import { ArrowDown, ArrowUp, ListChecks, Plus, X } from "lucide-react";
import { useState } from "react";

// The subtasks of a task being written (template task, or a task added to a
// project): a list of short step titles. Type and press Enter, or paste
// several lines to add one per line. Saved together with the task.

export const splitSubtaskLines = text => text.split("\n").map(line => line.replace(/^[\s\-*•\d.)]+/, "").trim()).filter(Boolean);

export function SubtaskListEditor({ value = [], onChange, disabled = false, hint = "The task can only be submitted once every subtask is ticked off." }) {
  const [draft, setDraft] = useState("");
  function add() {
    const lines = splitSubtaskLines(draft);
    if (!lines.length) return;
    onChange([...value, ...lines]);
    setDraft("");
  }
  function move(index, by) {
    const next = [...value];
    [next[index], next[index + by]] = [next[index + by], next[index]];
    onChange(next);
  }
  return <fieldset className="grid gap-2" disabled={disabled}>
    <legend className="mb-1 flex items-center gap-1.5 text-sm font-medium text-slate-700"><ListChecks size={15} className="text-slate-500" aria-hidden="true"/>Subtasks <span className="font-normal text-slate-400">(optional)</span></legend>
    {value.length > 0 && <ol className="grid gap-1">
      {value.map((title, index) => <li key={index} className="flex items-center gap-2 rounded-xl bg-slate-50 px-3 py-1.5 text-sm">
        <span className="w-5 shrink-0 text-xs tabular-nums text-slate-400">{index + 1}.</span>
        <input value={title} onChange={event => onChange(value.map((item, i) => (i === index ? event.target.value : item)))} aria-label={`Subtask ${index + 1}`}
          className="min-w-0 flex-1 bg-transparent text-slate-900 outline-none focus:underline"/>
        {index > 0 && <button type="button" onClick={() => move(index, -1)} className="grid size-7 place-items-center rounded-lg text-slate-500 hover:bg-slate-200" aria-label={`Move subtask ${index + 1} up`}><ArrowUp size={13}/></button>}
        {index < value.length - 1 && <button type="button" onClick={() => move(index, 1)} className="grid size-7 place-items-center rounded-lg text-slate-500 hover:bg-slate-200" aria-label={`Move subtask ${index + 1} down`}><ArrowDown size={13}/></button>}
        <button type="button" onClick={() => onChange(value.filter((_, i) => i !== index))} className="grid size-7 place-items-center rounded-lg text-slate-500 hover:bg-rose-50 hover:text-rose-700" aria-label={`Remove subtask ${index + 1}`}><X size={14}/></button>
      </li>)}
    </ol>}
    <div className="flex items-start gap-2">
      <textarea rows={1} value={draft} onChange={event => setDraft(event.target.value)} aria-label="Add a subtask"
        onKeyDown={event => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); add(); } }}
        placeholder="e.g. Site measurements - paste several lines to add many"
        className="min-h-10 flex-1 resize-none rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:border-blue-600"/>
      <button type="button" onClick={add} disabled={!draft.trim()} className="flex h-10 shrink-0 items-center gap-1 rounded-xl border border-slate-200 bg-white px-3 text-[13px] text-slate-800 hover:border-slate-300 disabled:opacity-40"><Plus size={14}/> Add</button>
    </div>
    {hint && <small className="text-[13px] text-slate-500">{hint}</small>}
  </fieldset>;
}

/** Subtask titles ready to send: trimmed, no blanks. */
export const cleanSubtasks = list => (list || []).map(item => item.trim()).filter(Boolean);
