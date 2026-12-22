import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, ImagePlus, Package, X } from "lucide-react";
import { Modal } from "../../components/ui";
import { cn } from "../../utils/cn";
import { materialsApi } from "../../api/materialsApi";

export const MAX_PHOTOS = 6;

// Photos need the sign-in header, so each is fetched once as a blob and
// kept as an object URL for the rest of the visit.
const urls = new Map();
function photoUrl(materialId, imageId) {
  if (!urls.has(imageId)) {
    const pending = materialsApi.image(materialId, imageId).then(({ blob }) => URL.createObjectURL(blob));
    pending.catch(() => urls.delete(imageId));
    urls.set(imageId, pending);
  }
  return urls.get(imageId);
}

// "" while loading (or with no photo), the object URL, or null if it failed.
function usePhotoUrl(materialId, imageId) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    let alive = true;
    setUrl("");
    if (imageId) photoUrl(materialId, imageId).then(value => alive && setUrl(value)).catch(() => alive && setUrl(null));
    return () => { alive = false; };
  }, [materialId, imageId]);
  return url;
}

function Placeholder({ size }) {
  return <span className="grid size-full place-items-center bg-violet-50 text-violet-700"><Package size={size} aria-hidden="true"/></span>;
}

// The material's first photo, or a box icon when it has none.
export function MaterialThumb({ material, className, iconSize = 18, alt = "" }) {
  const url = usePhotoUrl(material.id, material.image_ids?.[0]);
  return <span className={cn("block shrink-0 overflow-hidden bg-slate-100", className)}>
    {url ? <img src={url} alt={alt} className="size-full object-cover"/> : <Placeholder size={iconSize}/>}
  </span>;
}

function ViewerImage({ materialId, imageId, alt, failedText }) {
  const url = usePhotoUrl(materialId, imageId);
  if (url === null) return <div role="alert" className="grid aspect-[4/3] w-full place-items-center rounded-xl bg-slate-100 text-sm text-slate-500">{failedText}</div>;
  return url ? <img src={url} alt={alt} className="max-h-[70vh] w-full rounded-xl object-contain"/> : <div className="aspect-[4/3] w-full animate-pulse rounded-xl bg-slate-100"/>;
}

// Every photo of a material, one at a time.
export function PhotoViewer({ material, t, onClose, start = 0 }) {
  const [index, setIndex] = useState(start);
  const ids = material.image_ids || [];
  const step = delta => setIndex(current => (current + delta + ids.length) % ids.length);
  return <Modal className="max-w-3xl" title={material.name} subtitle={[material.specification, material.unit].filter(Boolean).join(" · ")} onClose={onClose}>
    <div className="grid gap-3">
      <div className="relative">
        <ViewerImage materialId={material.id} imageId={ids[index]} alt={t("photo_of", { name: material.name })} failedText={t("photo_failed")}/>
        {ids.length > 1 && <>
          <button type="button" onClick={() => step(-1)} aria-label="Previous photo" className="absolute left-2 top-1/2 grid size-10 -translate-y-1/2 place-items-center rounded-full bg-white/90 text-slate-800 shadow"><ChevronLeft size={20}/></button>
          <button type="button" onClick={() => step(1)} aria-label="Next photo" className="absolute right-2 top-1/2 grid size-10 -translate-y-1/2 place-items-center rounded-full bg-white/90 text-slate-800 shadow"><ChevronRight size={20}/></button>
        </>}
      </div>
      {ids.length > 1 && <div className="flex justify-center gap-2">
        {ids.map((id, position) => <button key={id} type="button" onClick={() => setIndex(position)} aria-label={`${position + 1} / ${ids.length}`} aria-current={position === index || undefined}
          className={cn("size-14 overflow-hidden rounded-lg ring-2", position === index ? "ring-slate-950" : "ring-transparent opacity-70 hover:opacity-100")}>
          <MaterialThumb material={{ id: material.id, image_ids: [id] }} className="size-full"/>
        </button>)}
      </div>}
    </div>
  </Modal>;
}

function PendingThumb({ file }) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    const value = URL.createObjectURL(file);
    setUrl(value);
    return () => URL.revokeObjectURL(value);
  }, [file]);
  return url ? <img src={url} alt="" className="size-full object-cover"/> : null;
}

/*
 * Photos in the add/edit form. Nothing is uploaded until the form is saved:
 * `value` is { keep: [imageId], add: [File] }.
 */
export function PhotoPicker({ materialId, value, onChange, t }) {
  const input = useRef(null);
  const count = value.keep.length + value.add.length;
  const tile = "relative size-20 overflow-hidden rounded-xl bg-slate-100 ring-1 ring-slate-200";
  const removeButton = onClick => <button type="button" onClick={onClick} aria-label={t("remove_photo")}
    className="absolute right-1 top-1 grid size-6 place-items-center rounded-full bg-slate-950/70 text-white hover:bg-slate-950"><X size={13}/></button>;

  return <fieldset className="grid gap-2">
    <legend className="text-sm text-slate-700">{t("material_photos")}</legend>
    <p className="text-[13px] text-slate-500">{t("photos_hint")}</p>
    <div className="flex flex-wrap gap-2">
      {value.keep.map(id => <div key={id} className={tile}>
        <MaterialThumb material={{ id: materialId, image_ids: [id] }} className="size-full"/>
        {removeButton(() => onChange({ ...value, keep: value.keep.filter(item => item !== id) }))}
      </div>)}
      {value.add.map((file, index) => <div key={`${file.name}-${index}`} className={tile}>
        <PendingThumb file={file}/>
        {removeButton(() => onChange({ ...value, add: value.add.filter((_, position) => position !== index) }))}
      </div>)}
      {count < MAX_PHOTOS && <button type="button" onClick={() => input.current?.click()}
        className="grid size-20 place-items-center content-center gap-1 rounded-xl border border-dashed border-slate-300 text-[12px] text-slate-600 hover:border-slate-400 hover:bg-slate-50">
        <ImagePlus size={20} aria-hidden="true"/>{t("add_photos")}
      </button>}
    </div>
    <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" multiple className="sr-only" tabIndex={-1} aria-label={t("add_photos")}
      onChange={event => {
        const files = [...(event.target.files || [])].slice(0, MAX_PHOTOS - count);
        if (files.length) onChange({ ...value, add: [...value.add, ...files] });
        event.target.value = "";
      }}/>
  </fieldset>;
}

// Applies a PhotoPicker value to a saved material; returns the material as
// it is afterwards.
export async function savePhotos(material, value) {
  let latest = material;
  for (const id of material.image_ids || []) {
    if (!value.keep.includes(id)) latest = await materialsApi.removeImage(material.id, id);
  }
  for (const file of value.add) latest = await materialsApi.addImage(material.id, file);
  return latest;
}
