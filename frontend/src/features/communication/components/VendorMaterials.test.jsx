import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../../api/communicationApi", () => ({ communicationApi: { get: vi.fn(), updateContractor: vi.fn() } }));
vi.mock("../../../api/vendorsApi", () => ({ vendorsApi: {} }));
vi.mock("../../../api/vendorAssignmentApi", () => ({ vendorAssignmentApi: {} }));

import { communicationApi } from "../../../api/communicationApi";
import { CommunicationHubPage } from "../CommunicationHubPage";

const hub = {
  vendors: [
    { id: "v-cement", name: "Shree Cement Traders", engagement_type: "main", categories: ["Civil"], category_ids: ["c1"], sells_material: true },
    { id: "v-labour", name: "Ravi Civil Works", engagement_type: "main", categories: ["Civil"], category_ids: ["c1"], sells_material: false },
  ],
  contacts: [], categories: [{ id: "c1", name: "Civil", active: true, vendor_count: 2 }],
  projects: [], project_vendors: [], relationships: [], past_projects: [], project_history: [], contact_projects: [], contact_tasks: [],
};

const action = async operation => { await operation(); return { ok: true }; };
const list = () => within(screen.getByRole("region", { name: "Vendors" }));

beforeEach(() => {
  window.history.replaceState({}, "", "/?tab=communication");
  communicationApi.get.mockResolvedValue(hub);
  communicationApi.updateContractor.mockReset().mockResolvedValue({ id: "v-labour" });
});

describe("Vendors that supply materials", () => {
  it("shows a small badge only on vendors that sell material", async () => {
    render(<CommunicationHubPage user={{ role: "admin" }} action={action}/>);
    await screen.findByText("Shree Cement Traders");
    expect(list().getAllByText("Supplies materials")).toHaveLength(1);
    const row = list().getByText("Shree Cement Traders").closest("article");
    expect(within(row).getByText("Supplies materials")).toBeInTheDocument();
  });

  it("filters the list to material suppliers", async () => {
    render(<CommunicationHubPage user={{ role: "admin" }} action={action}/>);
    await screen.findByText("Shree Cement Traders");
    fireEvent.click(screen.getByRole("button", { name: "Materials" }));
    expect(list().getAllByRole("heading", { level: 3 }).map(node => node.textContent)).toEqual(["Shree Cement Traders"]);
  });

  it("turns the switch on from the edit form and saves it", async () => {
    window.history.replaceState({}, "", "/?tab=communication&vendor=v-labour");
    render(<CommunicationHubPage user={{ role: "admin" }} action={action}/>);
    const profile = await screen.findByLabelText("Vendor profile - Ravi Civil Works");
    expect(within(profile).queryByText("Supplies materials")).not.toBeInTheDocument();
    fireEvent.click(within(profile).getByRole("button", { name: "Edit" }));
    const toggle = await screen.findByRole("switch", { name: "Sells material?" });
    expect(toggle).not.toBeChecked();
    fireEvent.click(toggle);
    expect(toggle).toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: "Save vendor changes" }));
    await waitFor(() => expect(communicationApi.updateContractor).toHaveBeenCalled());
    expect(communicationApi.updateContractor.mock.calls[0][1]).toMatchObject({ sells_material: true });
  });
});
