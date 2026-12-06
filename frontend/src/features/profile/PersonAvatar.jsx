import { useState } from "react";
import { assetUrl } from "../../api/client";
import { cn } from "../../utils/cn";
import { initials } from "../../utils/format";
import { PRESET_URL } from "./avatars";

// Where a person's picture comes from: an illustrated preset, an uploaded
// photo, or nothing (initials). `person` is any API record with `avatar`
// and an id - `user_id` wins over `id`, since project memberships carry the
// membership's own id in `id`. Vendors (kind "vendor") keep their photos
// under their own path.
export function avatarSrc(person, kind = "user") {
  const value = person?.avatar || "";
  if (value.startsWith("preset:")) return PRESET_URL[value.slice(7)] || null;
  if (value.startsWith("upload:")) {
    if (kind === "vendor") return person.id ? assetUrl(`/api/avatars/vendors/${person.id}/${value.slice(7)}`) : null;
    const userId = person.user_id || person.id;
    return userId ? assetUrl(`/api/avatars/${userId}/${value.slice(7)}`) : null;
  }
  return null;
}

/**
 * A person's picture, or their initials when they have none (or it fails to
 * load). `className` sets size, shape and initials text size; `tone` the
 * initials colours. `kind` is "vendor" for a vendor company.
 */
export function PersonAvatar({ person, kind = "user", className, tone = "bg-blue-50 text-blue-800" }) {
  const src = avatarSrc(person, kind);
  const [failed, setFailed] = useState(null);
  if (src && failed !== src) {
    return <img src={src} alt="" aria-hidden="true" draggable="false" onError={() => setFailed(src)} className={cn("shrink-0 bg-slate-100 object-cover", className)}/>;
  }
  return <span aria-hidden="true" className={cn("grid shrink-0 place-items-center font-medium", tone, className)}>{initials(person?.name || "")}</span>;
}
