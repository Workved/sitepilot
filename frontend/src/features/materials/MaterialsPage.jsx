import { useCallback, useEffect, useState } from "react";
import { BookOpen, ClipboardList, ShoppingCart } from "lucide-react";
import { materialsApi } from "../../api/materialsApi";
import { cn } from "../../utils/cn";
import { MaterialDirectory } from "./MaterialDirectory";
import { OrderMaterial } from "./OrderMaterial";
import { OrdersList } from "./OrdersList";
import { LANGUAGES, useLanguage } from "./strings";
import { useIsDesktop } from "./useIsDesktop";

const VIEWS = ["order", "orders", "directory"];
const VIEW_ICONS = { order: ShoppingCart, orders: ClipboardList, directory: BookOpen };

function initialView() {
  const view = new URLSearchParams(window.location.search).get("view");
  return VIEWS.includes(view) ? view : "order";
}

/*
 * Materials tab: order site material from vendors (a cart split into one
 * order per vendor), follow those orders to delivery, and keep the list of
 * materials. Phones get a step-by-step layout with English or Hindi; desktop
 * gets a catalogue with the order beside it, in English.
 */
export function MaterialsPage() {
  const desktop = useIsDesktop();
  // Hindi is offered on phones (site staff); desktop is English only.
  const { language, setLanguage, t } = useLanguage({ englishOnly: desktop });
  const [view, setView] = useState(initialView);
  const [state, setState] = useState({ loading: true, error: "", directory: null });
  const [ordersKey, setOrdersKey] = useState(0);

  const load = useCallback(() => materialsApi.directory()
    .then(directory => setState({ loading: false, error: "", directory }))
    .catch(error => setState({ loading: false, error: error?.message || "", directory: null })), []);
  useEffect(() => { load(); }, [load]);

  function go(next) {
    setView(next);
    const params = new URLSearchParams(window.location.search);
    params.set("view", next);
    window.history.replaceState({}, "", `${window.location.pathname}?${params}`);
  }

  // A saved material replaces its old copy (or is added), so the order
  // screen sees it straight away.
  function materialSaved(saved) {
    setState(current => {
      const exists = current.directory.materials.some(item => item.id === saved.id);
      const materials = exists ? current.directory.materials.map(item => item.id === saved.id ? saved : item) : [...current.directory.materials, saved];
      return { ...current, directory: { ...current.directory, materials: materials.sort((a, b) => a.name.localeCompare(b.name)) } };
    });
  }

  // Materials moved into another category together (Directory, Admin / PM).
  function materialsMoved(ids, categoryId) {
    const moved = new Set(ids);
    setState(current => ({ ...current, directory: { ...current.directory,
      materials: current.directory.materials.map(item => moved.has(item.id) ? { ...item, category_id: categoryId } : item) } }));
  }

  // Categories come back whole after every change. A removed category's
  // materials moved up a level on the server, so reload them too.
  function categoriesChanged(categories) {
    const known = new Set(categories.map(category => category.id));
    const removed = (state.directory?.categories || []).some(category => !known.has(category.id));
    setState(current => ({ ...current, directory: { ...current.directory, categories } }));
    if (removed) load();
  }

  const tabs = <nav role="tablist" aria-label={t("title")} className={cn("grid grid-cols-3 gap-1 rounded-2xl bg-slate-100 p-1", desktop && "w-fit rounded-xl")}>
    {VIEWS.map(value => {
      const Icon = VIEW_ICONS[value];
      return <button key={value} type="button" role="tab" aria-selected={view === value} onClick={() => go(value)}
        className={cn("flex items-center justify-center gap-2 rounded-xl", desktop ? "h-9 rounded-lg px-4 text-sm" : "h-11 text-[15px]",
          view === value ? "bg-white text-slate-950 shadow-[0_1px_3px_rgba(21,23,26,.12)]" : "text-slate-600 hover:text-slate-950")}>
        {desktop && <Icon size={16} aria-hidden="true"/>}{t(`tab_${value}`)}
      </button>;
    })}
  </nav>;

  const content = state.loading ? <p className="p-8 text-center text-sm text-slate-500">{t("loading")}</p>
    : state.error || !state.directory ? <p role="alert" className="rounded-2xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">{state.error || t("load_error")}</p>
    : view === "order" ? <OrderMaterial directory={state.directory} t={t} language={language} desktop={desktop} onPlaced={() => setOrdersKey(key => key + 1)} onSeeOrders={() => go("orders")} onGoToDirectory={() => go("directory")}/>
    : view === "orders" ? <OrdersList t={t} language={language} desktop={desktop} projects={state.directory.order_projects} vendors={state.directory.vendors} today={state.directory.today} refreshKey={ordersKey}/>
    : <MaterialDirectory directory={state.directory} t={t} desktop={desktop} onChanged={materialSaved} onCategoriesChanged={categoriesChanged} onMoved={materialsMoved}/>;

  // Desktop: the app bar already says "Materials", so just the tabs, in English.
  if (desktop) {
    return <div className="grid w-full gap-5" lang="en">
      <div className="flex flex-wrap items-center justify-between gap-3">
        {tabs}
        <p className="text-sm text-slate-500">{t("subtitle")}</p>
      </div>
      {content}
    </div>;
  }

  return <div className="mx-auto grid w-full max-w-3xl gap-4" lang={language}>
    <header className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 className="text-[22px] font-normal tracking-[-0.01em] text-slate-950">{t("title")}</h1>
        <p className="text-sm text-slate-500">{t("subtitle")}</p>
      </div>
      <div role="group" aria-label={t("language")} className="flex gap-0.5 rounded-[10px] bg-slate-100 p-[3px]">
        {LANGUAGES.map(([value, label]) => <button key={value} type="button" aria-pressed={language === value} onClick={() => setLanguage(value)} lang={value}
          className={cn("h-9 rounded-lg px-3 text-[13px]", language === value ? "bg-white text-slate-950 shadow-[0_1px_3px_rgba(21,23,26,.12)]" : "text-slate-500")}>{label}</button>)}
      </div>
    </header>
    {tabs}
    {content}
  </div>;
}
