import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { taskExecutionApi } from "../../api/taskExecutionApi";
import { TaskListView } from "./components/calendar/TaskListView";
import { actualDates } from "./components/ChangeDatesModal";

vi.mock("../../api/taskExecutionApi", () => ({ taskExecutionApi: { reschedule: vi.fn(), previewReschedule: vi.fn(), transitionStatus: vi.fn() } }));

const today = new Date(Date.UTC(2026, 11, 2));
const task = (overrides = {}) => ({
  id: "t1", project_id: "p1", original_code: "A01", title: "Documentation", phase: "Design", lifecycle_status: "in_progress",
  planned_start_date: "2026-12-01", planned_end_date: "2026-12-05", predecessor_ids: [], readiness: { state: "ready" },
  actual_start_at: null, actual_finish_at: null, ...overrides,
});
const tasks = [
  task(),
  task({ id: "t2", original_code: "A02", title: "Layout planning", lifecycle_status: "planned", planned_start_date: "2026-12-06", planned_end_date: "2026-12-07", predecessor_ids: ["t1"], readiness: { state: "blocked" } }),
  task({ id: "t3", original_code: "B01", title: "Site survey", phase: "Civil", lifecycle_status: "completed", planned_start_date: "2026-12-01", planned_end_date: "2026-12-05", actual_start_at: "2026-12-01T09:00:00Z", actual_finish_at: "2026-12-02T17:00:00Z" }),
  task({ id: "t4", original_code: "B02", title: "Marking", phase: "Civil", lifecycle_status: "planned", planned_start_date: "2026-12-06", planned_end_date: "2026-12-08", predecessor_ids: ["t3"] }),
];
const project = id => ({ id: "p1", memberships: [{ user_id: id, project_role: id === "u-pm" ? "project_manager" : "site_supervisor", ends_at: null }] });
const pm = { id: "u-pm", role: "project_manager" };
const supervisor = { id: "u-sup", role: "supervisor" };

function renderList(user = pm, extra = {}) {
  const props = { projectId: "p1", tasks, project: project(user.id), user, today, onOpenTask: vi.fn(), onChanged: vi.fn(), ...extra };
  render(<TaskListView {...props}/>);
  return props;
}

beforeEach(() => {
  vi.clearAllMocks();
  taskExecutionApi.previewReschedule.mockResolvedValue({ dependents: [
    { task_id: "t2", original_code: "A02", title: "Layout planning", lifecycle_status: "planned", from_start: "2026-12-06", from_end: "2026-12-07", to_start: "2026-12-03", to_end: "2026-12-04", days: -3 },
  ] });
  taskExecutionApi.reschedule.mockResolvedValue({ planned_start_date: "2026-12-01", planned_end_date: "2026-12-02", moved_dependents: [{ task_id: "t2" }] });
  taskExecutionApi.transitionStatus.mockResolvedValue({});
});

describe("TaskListView", () => {
  it("lists tasks by phase, with what each one waits on, and opens a task on click", () => {
    const props = renderList();
    expect(screen.getByText("Design")).toBeInTheDocument();
    expect(screen.getByText("Civil")).toBeInTheDocument();
    const row = screen.getByTestId("list-row-A02");
    expect(within(row).getByText("A01")).toBeInTheDocument();
    fireEvent.click(row);
    expect(props.onOpenTask).toHaveBeenCalledWith("t2");
  });

  it("collapses a phase", () => {
    renderList();
    fireEvent.click(screen.getByRole("button", { name: /Design/ }));
    expect(screen.queryByTestId("list-row-A01")).toBeNull();
    expect(screen.getByTestId("list-row-B01")).toBeInTheDocument();
  });

  it("changes dates from the row, previews the waiting tasks, and moves them too", async () => {
    const props = renderList();
    fireEvent.click(screen.getByRole("button", { name: "Change dates of A01" }));
    expect(props.onOpenTask).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("End"), { target: { value: "2026-12-02" } });
    expect(await screen.findByText("Also move the 1 task waiting on it")).toBeInTheDocument();
    expect(screen.getByText("−3 days")).toBeInTheDocument();
    expect(taskExecutionApi.previewReschedule).toHaveBeenCalledWith("p1", "t1", { new_planned_start_date: "2026-12-01", new_planned_end_date: "2026-12-02" });
    fireEvent.click(screen.getByRole("button", { name: "Finished early" }));
    fireEvent.click(screen.getByRole("button", { name: "Save, move 2 tasks" }));
    await waitFor(() => expect(taskExecutionApi.reschedule).toHaveBeenCalledWith("p1", "t1", {
      new_planned_start_date: "2026-12-01", new_planned_end_date: "2026-12-02", reason: "Finished early", move_dependents: true,
    }));
    expect(props.onChanged).toHaveBeenCalled();
    expect(await screen.findByRole("status")).toHaveTextContent("A01 moved to 1 Dec - 2 Dec, with 1 task after it.");
  });

  it("can move only the task itself", async () => {
    renderList();
    fireEvent.click(screen.getByRole("button", { name: "Change dates of A01" }));
    fireEvent.click(screen.getByRole("button", { name: "+1 day" }));
    fireEvent.click(await screen.findByRole("checkbox"));
    fireEvent.change(screen.getByLabelText("Details"), { target: { value: "Client visit" } });
    fireEvent.click(screen.getByRole("button", { name: "Save dates" }));
    await waitFor(() => expect(taskExecutionApi.reschedule).toHaveBeenCalledWith("p1", "t1", expect.objectContaining({
      new_planned_start_date: "2026-12-02", new_planned_end_date: "2026-12-06", reason: "Client visit", move_dependents: false,
    })));
  });

  it("offers to pull the next tasks in when a task finished early", async () => {
    renderList();
    fireEvent.click(screen.getByRole("button", { name: /3d early · Pull next tasks in/ }));
    expect(screen.getByLabelText("End")).toHaveValue("2026-12-02");
    expect(screen.getByRole("button", { name: "Finished early" })).toHaveAttribute("aria-pressed", "true");
  });

  it("lets the PM remove a task, warning about the tasks waiting on it", async () => {
    const props = renderList();
    fireEvent.click(screen.getByRole("button", { name: "Remove A01 from project" }));
    expect(screen.getByText(/1 task waits on it/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Not needed for this project" }));
    fireEvent.click(screen.getByRole("button", { name: "Remove from project" }));
    await waitFor(() => expect(taskExecutionApi.transitionStatus).toHaveBeenCalledWith("p1", "t1", { target_status: "cancelled", reason: "Not needed for this project" }));
    expect(props.onChanged).toHaveBeenCalled();
  });

  it("gives a Supervisor date changes but not removal; a finished task can't be removed", () => {
    renderList(supervisor);
    expect(screen.getByRole("button", { name: "Change dates of A01" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Remove .* from project/ })).toBeNull();
  });

  it("is read-only for someone without scheduling rights", () => {
    renderList({ id: "u-x", role: "internal_employee" }, { project: { id: "p1", memberships: [] } });
    expect(screen.queryByRole("button", { name: /Change dates/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Remove/ })).toBeNull();
  });
});

describe("actualDates", () => {
  it("suggests the recorded dates for a task that finished early", () => {
    expect(actualDates(tasks[2])).toEqual({ start: "2026-12-01", end: "2026-12-02", reason: "Finished early" });
    expect(actualDates(tasks[1])).toBeNull();
  });
});
