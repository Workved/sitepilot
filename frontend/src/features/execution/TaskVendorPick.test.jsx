import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { vendorAssignmentApi } from "../../api/vendorAssignmentApi";
import { TaskVendorDelegationForm, canAssignVendors, vendorFitsTask } from "./components/TaskVendorDelegationForm";

vi.mock("../../api/vendorAssignmentApi", () => ({ vendorAssignmentApi: {
  listProjectVendors: vi.fn(), listTaskVendorAssignments: vi.fn(), delegateTask: vi.fn(), unassignTask: vi.fn(), setTaskPointPerson: vi.fn(),
} }));
vi.mock("./components/VendorAcknowledgementForm", () => ({ VendorAcknowledgementForm: () => null }));

// Five flooring vendors (and one electrician) on the project; the flooring
// task on 10 December goes to one of them.
const floorers = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon"].map((name, i) => ({
  vendor_id: `f${i}`, vendor_name: `${name} Floors`, capability_categories: ["Flooring"],
  contacts: [{ id: `c${i}`, name: `${name} owner`, phone: `90000000${i}`, is_primary: true, attachments: [] }],
}));
const electrician = { vendor_id: "e1", vendor_name: "Spark Electric", capability_categories: ["Electrical"], contacts: [] };
const task = { id: "t9", phase: "Flooring", lifecycle_status: "planned", planned_start_date: "2026-12-10" };
const supervisor = { id: "u2", role: "supervisor" };

beforeEach(() => {
  vi.clearAllMocks();
  vendorAssignmentApi.listProjectVendors.mockResolvedValue([...floorers, electrician]);
  vendorAssignmentApi.listTaskVendorAssignments.mockResolvedValue([]);
  vendorAssignmentApi.delegateTask.mockResolvedValue({});
});

describe("picking one vendor for a task", () => {
  it("lists only the task's trade and assigns the one picked", async () => {
    const onChanged = vi.fn();
    render(<TaskVendorDelegationForm projectId="p1" task={task} user={supervisor} roles={["site_supervisor"]} onChanged={onChanged}/>);
    expect(await screen.findByText(/reminder the day before \(10 Dec\)/)).toBeInTheDocument();
    expect(screen.getAllByRole("radio")).toHaveLength(5);
    expect(screen.queryByLabelText("Spark Electric")).toBeNull();
    expect(screen.getByText(/1 other vendor on this project doesn't do Flooring/)).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Gamma Floors"));
    fireEvent.click(screen.getByRole("button", { name: "Assign vendor" }));
    await waitFor(() => expect(vendorAssignmentApi.delegateTask).toHaveBeenCalledWith("p1", "t9", { vendor_id: "f2", contact_id: null }));
    expect(onChanged).toHaveBeenCalled();
  });

  it("swaps the vendor in one step", async () => {
    vendorAssignmentApi.listTaskVendorAssignments.mockResolvedValue([{ id: "a1", vendor_id: "f0", vendor_name: "Alpha Floors", status: "pending_ack", ends_at: null, acknowledgements: [] }]);
    render(<TaskVendorDelegationForm projectId="p1" task={task} user={{ role: "admin" }} roles={[]} onChanged={vi.fn()}/>);
    fireEvent.click(await screen.findByRole("button", { name: /Change vendor/ }));
    // The current vendor isn't offered again.
    expect(screen.getAllByRole("radio")).toHaveLength(4);
    fireEvent.click(screen.getByLabelText("Delta Floors"));
    expect(screen.getByText(/Alpha Floors will be taken off this task/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Replace vendor" }));
    await waitFor(() => expect(vendorAssignmentApi.delegateTask).toHaveBeenCalledWith("p1", "t9", { vendor_id: "f3", contact_id: null, replace: true }));
  });

  it("says so when no vendor of that trade is on the project", async () => {
    vendorAssignmentApi.listProjectVendors.mockResolvedValue([electrician]);
    render(<TaskVendorDelegationForm projectId="p1" task={task} user={supervisor} roles={["site_supervisor"]} onChanged={vi.fn()}/>);
    expect(await screen.findByText(/No Flooring vendor is on this project/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Assign vendor" })).toBeNull();
  });

  it("is read-only for a team member and on a finished task", async () => {
    const { unmount } = render(<TaskVendorDelegationForm projectId="p1" task={task} user={{ role: "internal_employee" }} roles={["internal_employee"]} onChanged={vi.fn()}/>);
    expect(await screen.findByText("No vendor assigned yet.")).toBeInTheDocument();
    expect(screen.queryAllByRole("radio")).toHaveLength(0);
    unmount();
    render(<TaskVendorDelegationForm projectId="p1" task={{ ...task, lifecycle_status: "completed" }} user={{ role: "admin" }} roles={[]} onChanged={vi.fn()}/>);
    expect(await screen.findByText("No vendor assigned yet.")).toBeInTheDocument();
    expect(screen.queryAllByRole("radio")).toHaveLength(0);
  });

  it("matches trades like the server and gates by role", () => {
    expect(vendorFitsTask({ capability_categories: ["flooring"] }, { phase: " Flooring " })).toBe(true);
    expect(vendorFitsTask({ capability_categories: ["Electrical"] }, { phase: "Flooring" })).toBe(false);
    expect(vendorFitsTask({ capability_categories: ["Electrical"] }, { phase: "" })).toBe(true);
    expect(canAssignVendors({ role: "internal_employee" }, ["site_supervisor"])).toBe(true);
    expect(canAssignVendors({ role: "internal_employee" }, ["internal_employee"])).toBe(false);
  });
});
