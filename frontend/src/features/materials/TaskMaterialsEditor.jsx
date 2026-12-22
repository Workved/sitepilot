import { useEffect, useMemo, useState } from "react";
import { Trash2 } from "lucide-react";
import { materialsApi } from "../../api/materialsApi";
import { MaterialThumb } from "./MaterialPhotos";
import { validQuantity } from "./cart";

const control = "h-10 w-full rounded-xl border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none focus:border-blue-600 focus:ring-4 focus:ring-blue-600/10 disabled:bg-slate-50";

// The directory, loaded once per visit for every task editor opened.
let directoryRequest = null;
function loadDirectory() {
  directoryRequest ||= materialsApi.directory().catch(error => { directoryRequest = null; throw error; });
  return directoryRequest;
}

// Lines as the template stores them: { material_id, quantity, vendor_id }.
export function cleanTaskMaterials(lines = []) {
  return lines.map(line => ({ material_id: line.material_id, quantity: String(line.quantity).trim(), vendor_id: line.vendor_id || null }));
}

export function taskMaterialsProblem(lines = []) {
  return lines.some(line => !validQuantity(String(line.quantity))) ? "Every material needs a quantity above zero." : "";
}

/*
 * The materials a template task needs. When a project made from the template
 * goes live, they become draft orders (one per vendor, for delivery on the
 * task's start day) for the PM or Supervisor to check and send.
 */
export function TaskMaterialsEditor({ value = [], onChange, disabled, error }) {
  const [state, setState] = useState({ loading: true, error: "", directory: null });
  useEffect(() => {
    let alive = true;
    loadDirectory().then(directory => alive && setState({ loading: false, error: "", directory }))
      .catch(caught => alive && setState({ loading: false, error: caught?.message || "Materials couldn't be loaded.", directory: null }));
    return () => { alive = false; };
  }, []);

  const directory = state.directory;
  const materialsById = useMemo(() => Object.fromEntries((directory?.materials || []).map(m => [m.id, m])), [directory]);
  const vendors = directory?.vendors || [];
  const addable = (directory?.materials || []).filter(m => m.active && !value.some(line => line.material_id === m.id));
  const change = (index, changes) => onChange(value.map((line, position) => position === index ? { ...line, ...changes } : line));

  if (state.loading) return <p className="text-sm text-slate-500">Loading materials…</p>;
  if (state.error) return <p role="alert" className="text-sm text-rose-700">{state.error}</p>;

  return <div className="grid gap-3">
    <p className="text-xs font-semibold text-slate-500">What this task uses. When a project goes live, these become draft orders for the PM or Supervisor to check and send, for delivery on the day the task starts. The vendor gets nothing until then.</p>
    {value.length > 0 && <ul className="grid gap-2" aria-label="Materials for this task">
      {value.map((line, index) => {
        const material = materialsById[line.material_id];
        const name = material?.name || "Material no longer in the directory";
        return <li key={line.material_id} className="grid items-center gap-2 rounded-xl border border-slate-200 bg-white p-2.5 sm:grid-cols-[minmax(0,1fr)_8.5rem_minmax(0,12rem)_auto]">
          <div className="flex min-w-0 items-center gap-2.5">
            {material ? <MaterialThumb material={material} className="size-10 rounded-lg" iconSize={15}/> : <span className="size-10 shrink-0 rounded-lg bg-slate-100"/>}
            <div className="min-w-0">
              <p className="truncate text-sm text-slate-950">{name}</p>
              {material?.specification && <p className="truncate text-xs text-slate-500">{material.specification}</p>}
              {material && !material.active && <p className="text-xs text-orange-700">Hidden in the directory</p>}
            </div>
          </div>
          <span className="relative">
            <input aria-label={`Quantity - ${name}`} inputMode="decimal" disabled={disabled} value={line.quantity} placeholder="0"
              onChange={event => change(index, { quantity: event.target.value.replace(/[^\d.]/g, "") })}
              className={`${control} pr-14 text-right tabular-nums ${line.quantity !== "" && !validQuantity(String(line.quantity)) ? "border-rose-300" : ""}`}/>
            <span aria-hidden="true" className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-xs text-slate-500">{material?.unit}</span>
          </span>
          <select aria-label={`Preferred vendor - ${name}`} disabled={disabled} value={line.vendor_id || ""} onChange={event => change(index, { vendor_id: event.target.value || null })} className={control}>
            <option value="">Its usual vendor</option>
            {vendors.filter(v => !v.blocked || v.id === line.vendor_id).map(v => <option key={v.id} value={v.id}>{v.name}</option>)}
          </select>
          <button type="button" disabled={disabled} onClick={() => onChange(value.filter((_, position) => position !== index))} aria-label={`Remove ${name}`}
            className="grid size-10 place-items-center justify-self-end rounded-lg text-slate-400 hover:bg-rose-50 hover:text-rose-700"><Trash2 size={16}/></button>
        </li>;
      })}
    </ul>}
    {addable.length > 0
      ? <select aria-label="Add a material" disabled={disabled} value="" onChange={event => event.target.value && onChange([...value, { material_id: event.target.value, quantity: "", vendor_id: null }])} className={`${control} text-slate-600 sm:max-w-sm`}>
          <option value="">+ Add a material…</option>
          {addable.map(m => <option key={m.id} value={m.id}>{[m.name, m.specification, m.unit].filter(Boolean).join(" · ")}</option>)}
        </select>
      : !value.length && <p className="text-sm text-slate-500">No materials in the directory yet. Add them in the Materials tab first.</p>}
    {error && <p role="alert" className="text-sm font-semibold text-rose-700">{error}</p>}
  </div>;
}
