import { useEffect, useRef, useState } from "react";
import { Check, ImageUp, Trash2 } from "lucide-react";
import { usersApi } from "../../api/usersApi";
import { Button, Modal } from "../../components/ui";
import { cn } from "../../utils/cn";
import { AVATAR_PRESETS } from "./avatars";
import { PersonAvatar } from "./PersonAvatar";
import { squarePhoto } from "./squarePhoto";

// Pick a profile picture: upload a photo from this device, choose one of the
// illustrated avatars, or remove it and go back to initials. Defaults to the
// signed-in person's own picture; staff pass `owner`, `kind="vendor"` and
// their own `savePreset`/`savePhoto` to set a vendor's.
const ownPicture = { savePreset: usersApi.setAvatar, savePhoto: usersApi.uploadPhoto };

export function AvatarPicker({ user, owner = user, kind = "user", savePreset = ownPicture.savePreset, savePhoto = ownPicture.savePhoto,
  title = "Profile picture", subtitle = "Shown next to your name across SiteOps.", action, onClose }) {
  const [choice, setChoice] = useState(null); // null = unchanged | {preset} | {blob, url} | {remove: true}
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const fileInput = useRef(null);

  useEffect(() => () => { if (choice?.url) URL.revokeObjectURL(choice.url); }, [choice]);

  const current = owner.avatar || "";
  const selectedPreset = choice ? choice.preset : (current.startsWith("preset:") ? current.slice(7) : null);
  const preview = choice?.url ? null : { ...owner, avatar: choice?.remove ? null : choice?.preset ? `preset:${choice.preset}` : owner.avatar };
  const canRemove = choice ? !choice.remove : Boolean(current);

  async function onFile(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setError("");
    try {
      const blob = await squarePhoto(file);
      setChoice({ blob, url: URL.createObjectURL(blob) });
    } catch (caught) {
      setError(caught.message);
    }
  }

  async function save() {
    if (!choice) return onClose();
    setSaving(true);
    const result = await action(
      () => (choice.blob ? savePhoto(choice.blob) : savePreset(choice.remove ? null : choice.preset)),
      `${title} ${choice.remove ? "removed" : "updated"}`,
    );
    setSaving(false);
    if (result?.ok !== false) onClose();
  }

  return <Modal title={title} subtitle={subtitle} onClose={onClose} className="sm:max-w-lg"
    footer={<div className="flex items-center gap-2">
      {canRemove && <Button variant="ghost" className="!text-rose-700 hover:!bg-rose-50" onClick={() => { setError(""); setChoice({ remove: true }); }}><Trash2 size={15}/> Remove picture</Button>}
      <div className="ml-auto flex gap-2">
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button onClick={save} loading={saving} disabled={!choice}>Save</Button>
      </div>
    </div>}>
    <div className="grid gap-6">
      <div className="flex flex-wrap items-center gap-4">
        {choice?.url
          ? <img src={choice.url} alt="Your new photo" className="size-24 shrink-0 rounded-full object-cover"/>
          : <PersonAvatar person={preview} kind={kind} className="size-24 rounded-full text-2xl"/>}
        <div className="grid min-w-0 flex-1 basis-[12rem] gap-2">
          <Button variant="secondary" className="w-fit" onClick={() => fileInput.current?.click()}><ImageUp size={16}/> Upload a photo</Button>
          <p className="text-xs leading-5 text-slate-500">A JPG, PNG or WebP from this device. It's cropped to a square around the centre.</p>
          <input ref={fileInput} type="file" accept="image/jpeg,image/png,image/webp,image/gif" className="sr-only" tabIndex={-1} aria-label="Choose a photo" onChange={onFile}/>
        </div>
      </div>

      <fieldset className="grid gap-3">
        <legend className="mb-3 text-sm font-medium text-slate-950">Or pick one</legend>
        <div className="grid grid-cols-4 gap-3 sm:grid-cols-6">
          {AVATAR_PRESETS.map(([key, label, url]) => {
            const selected = selectedPreset === key;
            return <button key={key} type="button" aria-label={label} aria-pressed={selected} onClick={() => { setError(""); setChoice({ preset: key }); }}
              className={cn("relative aspect-square rounded-full outline-none transition focus-visible:ring-2 focus-visible:ring-blue-600 focus-visible:ring-offset-2",
                selected ? "ring-2 ring-slate-950 ring-offset-2" : "hover:scale-105")}>
              <img src={url} alt="" className="size-full rounded-full"/>
              {selected && <span className="absolute -right-0.5 -top-0.5 grid size-5 place-items-center rounded-full bg-slate-950 text-white"><Check size={12} strokeWidth={3}/></span>}
            </button>;
          })}
        </div>
      </fieldset>

      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    </div>
  </Modal>;
}
