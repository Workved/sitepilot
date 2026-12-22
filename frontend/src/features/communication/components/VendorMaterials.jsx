import { useState } from "react";
import { Package } from "lucide-react";
import { Pill } from "../../../components/ui";
import { cn } from "../../../utils/cn";

// Vendors that supply construction material (`sells_material`). Only these
// vendors are offered when material is ordered.
export const sellsMaterial = vendor => Boolean(vendor?.sells_material);

export function MaterialPill({ vendor, className }) {
  if (!sellsMaterial(vendor)) return null;
  return <Pill tone="violet" className={cn("gap-1 whitespace-nowrap normal-case", className)}><Package size={12} aria-hidden="true"/>Supplies materials</Pill>;
}

// The "Sells material?" switch on the add and edit vendor forms. A checkbox
// underneath, so the form's FormData carries `sells_material=on` when it is on.
export function SellsMaterialField({ defaultChecked = false }) {
  const [on, setOn] = useState(Boolean(defaultChecked));
  // The whole card is the label, so a tap anywhere on it flips the switch.
  return <label className="col-span-full flex cursor-pointer items-center gap-4 rounded-[20px] border border-line bg-slate-50 p-5">
    <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-violet-50 text-violet-800"><Package size={18} aria-hidden="true"/></span>
    <span className="min-w-0 flex-1">
      <span className="block text-xs text-slate-500">Materials</span>
      <span id="sells-material-label" className="mt-0.5 block text-[15px] font-medium text-slate-950">Sells material?</span>
      <span className="mt-0.5 block text-[13px] leading-5 text-slate-500">Turn on if this vendor supplies material such as cement, tiles or wiring. Only these vendors can be picked when material is ordered.</span>
    </span>
    <span className="relative inline-flex shrink-0 items-center gap-2 text-sm text-slate-700">
      <span aria-hidden="true" className="w-7 text-right">{on ? "On" : "Off"}</span>
      <input type="checkbox" role="switch" name="sells_material" aria-labelledby="sells-material-label" checked={on} onChange={event => setOn(event.target.checked)} className="peer sr-only"/>
      <span aria-hidden="true" className="h-7 w-12 rounded-full bg-slate-300 transition peer-checked:bg-slate-950 peer-focus-visible:ring-4 peer-focus-visible:ring-blue-600/20"/>
      <span aria-hidden="true" className="pointer-events-none absolute right-6 top-1 size-5 rounded-full bg-white shadow transition peer-checked:translate-x-5"/>
    </span>
  </label>;
}
