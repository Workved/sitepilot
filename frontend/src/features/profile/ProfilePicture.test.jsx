import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { usersApi } from "../../api/usersApi";
import { AvatarPicker } from "./AvatarPicker";
import { PRESET_URL } from "./avatars";
import { avatarSrc, PersonAvatar } from "./PersonAvatar";
import { squarePhoto } from "./squarePhoto";

vi.mock("../../api/usersApi", () => ({ usersApi: { setAvatar: vi.fn(), uploadPhoto: vi.fn() } }));
vi.mock("./squarePhoto", () => ({ squarePhoto: vi.fn() }));

const action = vi.fn(async operation => { await operation(); return { ok: true }; });
const me = { id: "u1", name: "Prachi Kumar", avatar: null };

beforeEach(() => {
  vi.clearAllMocks();
  globalThis.URL.createObjectURL = vi.fn(() => "blob:preview");
  globalThis.URL.revokeObjectURL = vi.fn();
});

describe("PersonAvatar", () => {
  it("shows initials when there is no picture", () => {
    const { container } = render(<PersonAvatar person={me}/>);
    expect(container.textContent).toBe("PK");
    expect(container.querySelector("img")).toBeNull();
  });

  it("uses the preset image, or the uploaded photo by user id (memberships carry user_id)", () => {
    expect(avatarSrc({ id: "u1", avatar: "preset:cat" })).toBe(PRESET_URL.cat);
    expect(avatarSrc({ id: "u1", avatar: "upload:abc.webp" })).toMatch(/\/api\/avatars\/u1\/abc\.webp$/);
    expect(avatarSrc({ id: "membership-9", user_id: "u1", avatar: "upload:abc.webp" })).toMatch(/\/api\/avatars\/u1\/abc\.webp$/);
    expect(avatarSrc({ id: "u1", avatar: "preset:unknown" })).toBeNull();
    expect(avatarSrc({ id: "v1", avatar: "upload:abc.webp" }, "vendor")).toMatch(/\/api\/avatars\/vendors\/v1\/abc\.webp$/);
  });

  it("falls back to initials if the photo fails to load", () => {
    const { container } = render(<PersonAvatar person={{ ...me, avatar: "upload:gone.webp" }}/>);
    fireEvent.error(container.querySelector("img"));
    expect(container.textContent).toBe("PK");
  });
});

describe("AvatarPicker", () => {
  it("saves a picked illustration", async () => {
    const onClose = vi.fn();
    render(<AvatarPicker user={me} action={action} onClose={onClose}/>);
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Panda" }));
    expect(screen.getByRole("button", { name: "Panda" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(usersApi.setAvatar).toHaveBeenCalledWith("panda");
    expect(action).toHaveBeenCalledWith(expect.any(Function), "Profile picture updated");
  });

  it("uploads a chosen photo after cropping it", async () => {
    const blob = new Blob(["x"], { type: "image/jpeg" });
    squarePhoto.mockResolvedValue(blob);
    const onClose = vi.fn();
    render(<AvatarPicker user={me} action={action} onClose={onClose}/>);
    const file = new File(["photo"], "me.png", { type: "image/png" });
    fireEvent.change(screen.getByLabelText("Choose a photo"), { target: { files: [file] } });
    expect(await screen.findByAltText("Your new photo")).toHaveAttribute("src", "blob:preview");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(usersApi.uploadPhoto).toHaveBeenCalledWith(blob));
    expect(squarePhoto).toHaveBeenCalledWith(file);
  });

  it("explains a file it can't use, and removes a picture back to initials", async () => {
    squarePhoto.mockRejectedValue(new Error("Choose an image file (JPG, PNG or WebP)."));
    render(<AvatarPicker user={{ ...me, avatar: "preset:fox" }} action={action} onClose={vi.fn()}/>);
    expect(screen.getByRole("button", { name: "Fox" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.change(screen.getByLabelText("Choose a photo"), { target: { files: [new File(["x"], "notes.pdf", { type: "application/pdf" })] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose an image file");
    fireEvent.click(screen.getByRole("button", { name: /Remove picture/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(usersApi.setAvatar).toHaveBeenCalledWith(null));
  });

  it("sets a vendor's picture through the save functions it is given", async () => {
    const savePreset = vi.fn();
    const onClose = vi.fn();
    render(<AvatarPicker owner={{ id: "v1", name: "Sharma Electricals", avatar: null }} kind="vendor" title="Vendor picture" savePreset={savePreset} action={action} onClose={onClose}/>);
    expect(screen.getByRole("dialog", { name: "Vendor picture" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Owl" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(savePreset).toHaveBeenCalledWith("owl");
    expect(usersApi.setAvatar).not.toHaveBeenCalled();
    expect(action).toHaveBeenCalledWith(expect.any(Function), "Vendor picture updated");
  });
});
