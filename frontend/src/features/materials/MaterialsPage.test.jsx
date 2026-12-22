import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../api/materialsApi", () => ({
  materialsApi: { moveMaterials: vi.fn(), addCategory: vi.fn(), updateCategory: vi.fn(), deleteCategory: vi.fn(), changeDeliveryDate: vi.fn(), updateDraft: vi.fn(), sendDraft: vi.fn(), discardDraft: vi.fn(), addImage: vi.fn(), removeImage: vi.fn(), image: vi.fn(), directory: vi.fn(), placeOrder: vi.fn(), orders: vi.fn(), addMaterial: vi.fn(), updateMaterial: vi.fn(), recordDelivery: vi.fn(), cancelOrder: vi.fn(), recordResponse: vi.fn() },
}));

import { materialsApi } from "../../api/materialsApi";
import { MaterialsPage } from "./MaterialsPage";

const directory = {
  materials: [
    { id: "m-cement", name: "Cement", unit: "bag", specification: "OPC 53", category_id: null, variants: [], lead_time_days: 1, active: true, vendor_ids: ["v-cement"] },
    { id: "m-tile", name: "Floor tile", unit: "box", specification: "600 x 600 mm", category_id: null, variants: [], lead_time_days: 5, active: true, vendor_ids: ["v-tile"] },
  ],
  categories: [],
  units: ["bag", "box", "piece"],
  vendors: [
    { id: "v-cement", name: "Shree Cement", blocked: false, has_contact: true },
    { id: "v-tile", name: "Tile World", blocked: false, has_contact: true },
  ],
  order_projects: [{ id: "p1", name: "Futurex Office", code: "P-1", site_address: "Sector 62, Noida" }],
  can_manage: true,
  whatsapp_enabled: true,
  today: "2026-12-22",
};

const order = (overrides = {}) => ({
  id: "o1", code: "MO1001", status: "sent", project: { id: "p1", name: "Futurex Office", site_address: "Sector 62, Noida" },
  vendor: { id: "v-cement", name: "Shree Cement" }, delivery_date: "2026-12-24", notes: null, placed_by_name: "Sam", placed_at: "2026-12-22T05:00:00Z",
  items: [{ id: "i1", material_name: "Cement", unit: "bag", specification: "OPC 53", quantity: "50", received_quantity: null, note: null }],
  files: [], can_cancel: true, can_record_response: true, can_record_delivery: true, can_attach: true, ...overrides,
});

beforeEach(() => {
  window.localStorage.clear();
  window.history.replaceState({}, "", "/?tab=materials");
  Object.values(materialsApi).forEach(fn => fn.mockReset());
  materialsApi.directory.mockResolvedValue(directory);
  materialsApi.orders.mockResolvedValue({ orders: [order()] });
  delete window.matchMedia;
});

function onDesktop() {
  window.matchMedia = vi.fn(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
}

describe("Materials: ordering", () => {
  it("puts two vendors' materials in the cart and places one order per vendor", async () => {
    materialsApi.placeOrder.mockResolvedValue({ orders: [order(), order({ id: "o2", code: "MO1002", vendor: { id: "v-tile", name: "Tile World" } })] });
    render(<MaterialsPage/>);
    fireEvent.change(await screen.findByLabelText("Delivery date"), { target: { value: "2026-12-24" } });

    fireEvent.click(screen.getByRole("button", { name: "Add Cement" }));
    fireEvent.click(screen.getByRole("button", { name: "Add Floor tile" }));
    // The usual vendor is picked for each, and the tile's 5-day notice is flagged.
    expect(screen.getByLabelText("Vendor - Cement")).toHaveValue("v-cement");
    expect(screen.getByText("Usually needs 5 days' notice")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Quantity - Cement"), { target: { value: "50" } });
    fireEvent.click(screen.getByRole("button", { name: "Quantity - Floor tile +1" }));
    expect(screen.getByText("2 items · 2 vendors")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Review" }));
    const review = screen.getByRole("region", { name: "Review your order" });
    expect(within(review).getByText("Shree Cement")).toBeInTheDocument();
    fireEvent.click(within(review).getByRole("button", { name: "Place 2 orders" }));

    await screen.findByText("2 orders placed");
    expect(materialsApi.placeOrder).toHaveBeenCalledWith({
      project_id: "p1", delivery_date: "2026-12-24", notes: null,
      items: [
        { material_id: "m-cement", vendor_id: "v-cement", quantity: "50", note: null },
        { material_id: "m-tile", vendor_id: "v-tile", quantity: "1", note: null },
      ],
    });
    expect(screen.getByText("Each vendor has been sent its order on WhatsApp.")).toBeInTheDocument();
  });

  it("won't place an order with a missing quantity", async () => {
    render(<MaterialsPage/>);
    fireEvent.change(await screen.findByLabelText("Delivery date"), { target: { value: "2026-12-24" } });
    fireEvent.click(screen.getByRole("button", { name: "Add Cement" }));
    fireEvent.click(screen.getByRole("button", { name: "Review" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Every material needs a quantity above zero.");
    expect(screen.getByRole("button", { name: "Place order" })).toBeDisabled();
  });

  it("switches to Hindi and remembers it", async () => {
    render(<MaterialsPage/>);
    await screen.findByLabelText("Delivery date");
    fireEvent.click(screen.getByRole("button", { name: "हिन्दी" }));
    expect(screen.getByLabelText("डिलीवरी की तारीख")).toBeInTheDocument();
    expect(window.localStorage.getItem("siteops.language")).toBe("hi");
  });
});

describe("Materials: orders", () => {
  it("records a partial delivery", async () => {
    materialsApi.recordDelivery.mockResolvedValue(order({ status: "partly_delivered", items: [{ ...order().items[0], received_quantity: "30" }] }));
    window.history.replaceState({}, "", "/?tab=materials&view=orders");
    render(<MaterialsPage/>);
    fireEvent.click(await screen.findByRole("button", { name: /MO1001/ }));
    fireEvent.click(screen.getByRole("button", { name: "Mark delivered" }));
    fireEvent.change(screen.getByLabelText("Received - Cement"), { target: { value: "30" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(materialsApi.recordDelivery).toHaveBeenCalledWith("o1", [{ item_id: "i1", received_quantity: "30" }], ""));
    expect(await screen.findByText("Partly delivered")).toBeInTheDocument();
  });

  it("asks for a reason before cancelling", async () => {
    materialsApi.cancelOrder.mockResolvedValue(order({ status: "cancelled", can_cancel: false, can_record_response: false, can_record_delivery: false, cancel_reason: "Ordered elsewhere" }));
    window.history.replaceState({}, "", "/?tab=materials&view=orders");
    render(<MaterialsPage/>);
    fireEvent.click(await screen.findByRole("button", { name: /MO1001/ }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel order" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("button", { name: "Cancel order" })).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("Reason"), { target: { value: "Ordered elsewhere" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel order" }));
    await waitFor(() => expect(materialsApi.cancelOrder).toHaveBeenCalledWith("o1", "Ordered elsewhere"));
    expect(await screen.findByText("Cancelled")).toBeInTheDocument();
  });
});

describe("Materials: directory", () => {
  it("adds a material with its usual vendor", async () => {
    materialsApi.addMaterial.mockResolvedValue({ id: "m-sand", name: "Sand", unit: "box", specification: null, category: "Civil", lead_time_days: 1, active: true, vendor_ids: ["v-cement"] });
    window.history.replaceState({}, "", "/?tab=materials&view=directory");
    render(<MaterialsPage/>);
    fireEvent.click(await screen.findByRole("button", { name: "Add material" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: "Sand" } });
    fireEvent.change(within(dialog).getByLabelText("Unit"), { target: { value: "box" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Shree Cement" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(materialsApi.addMaterial).toHaveBeenCalledWith(expect.objectContaining({ name: "Sand", unit: "box", vendor_ids: ["v-cement"] })));
    expect(await screen.findByText("Sand")).toBeInTheDocument();
  });
});

describe("Materials on a desktop", () => {
  it("is English only, even if Hindi was picked on a phone", async () => {
    window.localStorage.setItem("siteops.language", "hi");
    onDesktop();
    render(<MaterialsPage/>);
    expect(await screen.findByRole("tab", { name: "Order" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "हिन्दी" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Materials" })).not.toBeInTheDocument();
  });

  it("builds the order in the side panel", async () => {
    materialsApi.placeOrder.mockResolvedValue({ orders: [order()] });
    onDesktop();
    render(<MaterialsPage/>);
    const panel = await screen.findByRole("complementary", { name: "Your order" });
    expect(within(panel).getByText("Add materials from the list to start an order.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Add Cement" }));
    expect(screen.getByText("In order")).toBeInTheDocument();
    fireEvent.change(within(panel).getByLabelText("Quantity - Cement"), { target: { value: "50" } });
    expect(within(panel).getByRole("alert")).toHaveTextContent("Pick the delivery date.");
    fireEvent.change(within(panel).getByLabelText("Delivery date"), { target: { value: "2026-12-24" } });
    fireEvent.click(within(panel).getByRole("button", { name: "Place order" }));

    await within(panel).findByText("Order placed");
    expect(materialsApi.placeOrder).toHaveBeenCalledWith(expect.objectContaining({
      project_id: "p1", delivery_date: "2026-12-24", items: [{ material_id: "m-cement", vendor_id: "v-cement", quantity: "50", note: null }],
    }));
  });

  it("shows the chosen order beside the list", async () => {
    materialsApi.orders.mockResolvedValue({ orders: [order(), order({ id: "o2", code: "MO1002", vendor: { id: "v-tile", name: "Tile World" } })] });
    window.history.replaceState({}, "", "/?tab=materials&view=orders");
    onDesktop();
    render(<MaterialsPage/>);
    expect(await screen.findByRole("complementary", { name: "MO1001" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "MO1002" }));
    const panel = screen.getByRole("complementary", { name: "MO1002" });
    expect(within(panel).getByText("Tile World")).toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: "Mark delivered" })).toBeInTheDocument();
  });

  it("adds a material with a photo", async () => {
    const saved = { id: "m-sand", name: "Sand", unit: "bag", specification: null, category: null, lead_time_days: 1, active: true, vendor_ids: [], image_ids: [] };
    materialsApi.addMaterial.mockResolvedValue(saved);
    materialsApi.addImage.mockResolvedValue({ ...saved, image_ids: ["img1"] });
    materialsApi.image.mockResolvedValue({ blob: new Blob(["x"], { type: "image/png" }) });
    URL.createObjectURL = vi.fn(() => "blob:photo");
    URL.revokeObjectURL = vi.fn();
    window.history.replaceState({}, "", "/?tab=materials&view=directory");
    onDesktop();
    render(<MaterialsPage/>);
    fireEvent.click(await screen.findByRole("button", { name: "Add material" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: "Sand" } });
    const photo = new File(["png"], "sand.png", { type: "image/png" });
    fireEvent.change(within(dialog).getByLabelText("Add photos"), { target: { files: [photo] } });
    expect(within(dialog).getByRole("button", { name: "Remove photo" })).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));

    await waitFor(() => expect(materialsApi.addImage).toHaveBeenCalledWith("m-sand", photo));
    const row = (await screen.findByText("Sand")).closest("tr");
    expect(within(row).getByRole("button", { name: "See photos of Sand" })).toBeInTheDocument();
  });
});

describe("Materials: drafts from task materials", () => {
  const draft = (overrides = {}) => order({
    id: "d1", code: "MO1004", status: "draft", vendor: { id: null, name: "" }, delivery_date: "2026-12-28",
    task: { id: "t1", code: "T004", title: "Flooring", planned_start_date: "2026-12-28" },
    can_cancel: false, can_record_response: false, can_record_delivery: false, can_attach: false, can_edit_draft: true, ...overrides,
  });

  it("checks a draft, picks its vendor and sends it", async () => {
    materialsApi.orders.mockImplementation(({ status }) => Promise.resolve(status === "drafts" ? { orders: [draft()], draft_count: 1 } : { orders: [], draft_count: 1 }));
    materialsApi.updateDraft.mockImplementation((id, changes) => Promise.resolve(draft({ vendor: { id: "v-tile", name: "Tile World" }, items: [{ ...order().items[0], quantity: "60" }] })));
    materialsApi.sendDraft.mockResolvedValue(draft({ status: "sent", vendor: { id: "v-tile", name: "Tile World" }, can_edit_draft: false }));
    window.history.replaceState({}, "", "/?tab=materials&view=orders");
    render(<MaterialsPage/>);

    fireEvent.click(await screen.findByRole("button", { name: /Drafts/ }));
    fireEvent.click(await screen.findByRole("button", { name: /MO1004/ }));
    expect(screen.getByText("For task T004 · Flooring")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Pick a vendor before sending.");
    expect(screen.getByRole("button", { name: "Send to vendor" })).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Vendor"), { target: { value: "v-tile" } });
    fireEvent.change(screen.getByLabelText("Quantity - Cement"), { target: { value: "60" } });
    fireEvent.click(screen.getByRole("button", { name: "Send to vendor" }));

    await waitFor(() => expect(materialsApi.sendDraft).toHaveBeenCalledWith("d1"));
    expect(materialsApi.updateDraft).toHaveBeenCalledWith("d1", { vendor_id: "v-tile", items: [{ item_id: "i1", quantity: "60" }] });
    // Sent: it leaves the Drafts list.
    await waitFor(() => expect(screen.queryByRole("button", { name: /MO1004/ })).not.toBeInTheDocument());
  });

  it("discards a draft after asking", async () => {
    materialsApi.orders.mockResolvedValue({ orders: [draft({ vendor: { id: "v-cement", name: "Shree Cement" } })], draft_count: 1 });
    materialsApi.discardDraft.mockResolvedValue(draft({ status: "cancelled", can_edit_draft: false }));
    window.history.replaceState({}, "", "/?tab=materials&view=orders");
    render(<MaterialsPage/>);
    fireEvent.click(await screen.findByRole("button", { name: /MO1004/ }));
    fireEvent.click(screen.getByRole("button", { name: "Discard draft" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Discard draft" }));
    await waitFor(() => expect(materialsApi.discardDraft).toHaveBeenCalledWith("d1"));
  });
});

describe("Materials: moving a sent order", () => {
  it("sends a new delivery date to the vendor and shows their answer", async () => {
    const sent = order({ id: "s1", code: "MO1009", status: "sent", delivery_date: "2026-12-28", can_change_date: true, delivery_reply: "delayed" });
    materialsApi.orders.mockResolvedValue({ orders: [sent], draft_count: 0 });
    materialsApi.changeDeliveryDate.mockResolvedValue({ ...sent, delivery_date: "2026-12-30", delivery_reply: null });
    window.history.replaceState({}, "", "/?tab=materials&view=orders");
    render(<MaterialsPage/>);
    fireEvent.click(await screen.findByRole("button", { name: /MO1009/ }));
    expect(screen.getByText("Vendor said they can't deliver on time")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Change delivery date" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("button", { name: "Send new date" })).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("Delivery date"), { target: { value: "2026-12-30" } });
    fireEvent.change(within(dialog).getByLabelText("Note (optional)"), { target: { value: "Slab late" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Send new date" }));
    await waitFor(() => expect(materialsApi.changeDeliveryDate).toHaveBeenCalledWith("s1", "2026-12-30", "Slab late"));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });
});

const electrical = {
  ...directory,
  materials: [
    ...directory.materials,
    { id: "m-conduit", name: "Conduit", unit: "piece", specification: null, category_id: "c-conduits", variants: ["20 mm", "25 mm", "32 mm"], lead_time_days: 1, active: true, vendor_ids: ["v-cement"] },
    { id: "m-mcb", name: "Single-Pole MCB", unit: "piece", specification: null, category_id: "c-mcb", variants: ["6A", "16A"], lead_time_days: 1, active: true, vendor_ids: ["v-tile"] },
  ],
  categories: [
    { id: "c-elec", name: "Electrical", parent_id: null, position: 1, depth: 1 },
    { id: "c-routing", name: "Containment & routing", parent_id: "c-elec", position: 1, depth: 2 },
    { id: "c-conduits", name: "Conduits & Sleeves", parent_id: "c-routing", position: 1, depth: 3 },
    { id: "c-dist", name: "Distribution & protection", parent_id: "c-elec", position: 2, depth: 2 },
    { id: "c-mcb", name: "MCB & Accessories", parent_id: "c-dist", position: 1, depth: 3 },
    { id: "c-plumbing", name: "Plumbing", parent_id: null, position: 2, depth: 1 },
  ],
};

describe("Materials: categories and sizes", () => {
  it("shows materials shelf by shelf and orders a size", async () => {
    materialsApi.directory.mockResolvedValue(electrical);
    materialsApi.placeOrder.mockResolvedValue({ orders: [order()] });
    render(<MaterialsPage/>);
    fireEvent.change(await screen.findByLabelText("Delivery date"), { target: { value: "2026-12-24" } });
    // Each category the materials sit in is a shelf; an empty category (Plumbing) is left out.
    expect(screen.getByRole("region", { name: "Containment & routing › Conduits & Sleeves" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Plumbing/ })).not.toBeInTheDocument();

    // A trade opens a menu of its stages and product families.
    fireEvent.click(within(screen.getByRole("group", { name: "Category" })).getByRole("button", { name: "Electrical 2" }));
    const menu = screen.getByRole("dialog");
    expect(within(menu).getByRole("button", { name: "Conduits & Sleeves 1" })).toBeInTheDocument();
    fireEvent.click(within(menu).getByRole("button", { name: "Containment & routing 1" }));
    // Where you are, each step clickable to go back up.
    const crumbs = screen.getByRole("navigation", { name: "Showing" });
    expect(within(crumbs).getByRole("button", { name: "Electrical" })).toBeInTheDocument();
    expect(within(crumbs).getByText("Containment & routing")).toBeInTheDocument();
    expect(screen.queryByText("Single-Pole MCB")).not.toBeInTheDocument();
    expect(screen.getByText("Conduit")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "25 mm of Conduit" }));
    fireEvent.click(screen.getByRole("button", { name: "32 mm of Conduit" }));
    expect(screen.getByRole("button", { name: "25 mm of Conduit" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.change(screen.getByLabelText("Quantity - Conduit · 25 mm"), { target: { value: "10" } });
    fireEvent.change(screen.getByLabelText("Quantity - Conduit · 32 mm"), { target: { value: "4" } });
    // One vendor for every size of the material.
    expect(screen.getByLabelText("Vendor - Conduit")).toHaveValue("v-cement");

    fireEvent.click(screen.getByRole("button", { name: "Review" }));
    expect(screen.getByText("Conduit · 25 mm")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Place order" }));
    await waitFor(() => expect(materialsApi.placeOrder).toHaveBeenCalledWith(expect.objectContaining({
      items: [
        { material_id: "m-conduit", variant: "25 mm", vendor_id: "v-cement", quantity: "10", note: null },
        { material_id: "m-conduit", variant: "32 mm", vendor_id: "v-cement", quantity: "4", note: null },
      ],
    })));
  });

  it("finds a material by its size and category", async () => {
    materialsApi.directory.mockResolvedValue(electrical);
    onDesktop();
    render(<MaterialsPage/>);
    fireEvent.change(await screen.findByPlaceholderText("Search material"), { target: { value: "mcb 16a" } });
    expect(screen.getByText("Single-Pole MCB")).toBeInTheDocument();
    expect(screen.queryByText("Conduit")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "16A of Single-Pole MCB" }));
    const panel = screen.getByRole("complementary", { name: "Your order" });
    expect(within(panel).getByLabelText("Quantity - Single-Pole MCB · 16A")).toBeInTheDocument();
  });

  it("adds a material with its category and sizes", async () => {
    materialsApi.directory.mockResolvedValue(electrical);
    materialsApi.addMaterial.mockImplementation(payload => Promise.resolve({ id: "m-pipe", ...payload, active: true, image_ids: [] }));
    window.history.replaceState({}, "", "/?tab=materials&view=directory");
    render(<MaterialsPage/>);
    fireEvent.click(await screen.findByRole("button", { name: "Add material" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: "PVC Conduit" } });
    fireEvent.change(within(dialog).getByLabelText("Category"), { target: { value: "c-conduits" } });
    const sizes = within(dialog).getByLabelText("Sizes / types");
    fireEvent.change(sizes, { target: { value: "25 mm" } });
    fireEvent.keyDown(sizes, { key: "Enter" });
    fireEvent.paste(sizes, { clipboardData: { getData: () => "32 mm / 40 mm, 25 MM" } });
    expect(within(dialog).getByRole("button", { name: "Remove 40 mm" })).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove 32 mm" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(materialsApi.addMaterial).toHaveBeenCalledWith(expect.objectContaining({
      name: "PVC Conduit", category_id: "c-conduits", variants: ["25 mm", "40 mm"],
    })));
  });

  it("lets an Admin or PM add a sub-category", async () => {
    materialsApi.directory.mockResolvedValue(electrical);
    materialsApi.addCategory.mockResolvedValue({ id: "c-new", categories: [...electrical.categories, { id: "c-new", name: "Pipes", parent_id: "c-plumbing", position: 1, depth: 2 }] });
    window.history.replaceState({}, "", "/?tab=materials&view=directory");
    render(<MaterialsPage/>);
    fireEvent.click(await screen.findByRole("button", { name: "Categories" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "New sub-category in Plumbing" }));
    fireEvent.change(within(dialog).getByRole("textbox", { name: "New sub-category in Plumbing" }), { target: { value: "Pipes" } });
    fireEvent.submit(within(dialog).getByRole("textbox", { name: "New sub-category in Plumbing" }).closest("form"));
    await waitFor(() => expect(materialsApi.addCategory).toHaveBeenCalledWith({ name: "Pipes", parent_id: "c-plumbing" }));
    expect(await within(dialog).findByText("Pipes")).toBeInTheDocument();
  });

  it("moves many materials into a category at once", async () => {
    materialsApi.directory.mockResolvedValue(electrical);
    materialsApi.moveMaterials.mockResolvedValue({ moved: 2, category_id: "c-plumbing" });
    window.history.replaceState({}, "", "/?tab=materials&view=directory");
    onDesktop();
    render(<MaterialsPage/>);
    fireEvent.click(await screen.findByLabelText("Select Cement"));
    fireEvent.click(screen.getByLabelText("Select Floor tile"));
    const bar = screen.getByRole("region", { name: "2 selected" });
    fireEvent.change(within(bar).getByLabelText("Move to"), { target: { value: "c-plumbing" } });
    fireEvent.click(within(bar).getByRole("button", { name: "Move" }));
    await waitFor(() => expect(materialsApi.moveMaterials).toHaveBeenCalledWith(["m-cement", "m-tile"], "c-plumbing"));
    expect(await screen.findByText("2 materials moved to Plumbing.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: /selected/ })).not.toBeInTheDocument();
  });

  it("hides category changes from staff who can't make them", async () => {
    materialsApi.directory.mockResolvedValue({ ...electrical, can_manage: false });
    window.history.replaceState({}, "", "/?tab=materials&view=directory");
    render(<MaterialsPage/>);
    await screen.findByRole("button", { name: "Add material" });
    expect(screen.queryByRole("button", { name: "Categories" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Select Cement")).not.toBeInTheDocument();
  });
});

describe("Materials: a long directory", () => {
  it("shows the first rows and more on request, and search reaches the rest", async () => {
    const many = Array.from({ length: 130 }, (_, n) => ({ id: `m${n}`, name: `Item ${String(n).padStart(3, "0")}`, unit: "piece", specification: null, category_id: null, variants: [], lead_time_days: 1, active: true, vendor_ids: [] }));
    materialsApi.directory.mockResolvedValue({ ...directory, materials: many });
    onDesktop();
    render(<MaterialsPage/>);
    await screen.findByRole("button", { name: "Add Item 000" });
    expect(screen.queryByRole("button", { name: "Add Item 040" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show 80 more (90 left)" }));
    expect(screen.getByRole("button", { name: "Add Item 119" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Show 10 more (10 left)" })).toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText("Search material"), { target: { value: "item 129" } });
    expect(screen.getByRole("button", { name: "Add Item 129" })).toBeInTheDocument();
  });
});
