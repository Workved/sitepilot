import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { taskExecutionApi } from "../../api/taskExecutionApi";
import { SubtaskListEditor } from "../../components/SubtaskListEditor";
import { EditTaskModal } from "./components/EditTaskModal";
import { submitBlocker } from "./components/TaskDetailContent";
import { TaskSubtasks } from "./components/TaskSubtasks";

vi.mock("../../api/taskExecutionApi", () => ({ taskExecutionApi: {
  subtasks: vi.fn(), addSubtasks: vi.fn(), updateSubtask: vi.fn(), removeSubtask: vi.fn(), reorderSubtasks: vi.fn(),
  list: vi.fn(), updateTask: vi.fn(), addPredecessor: vi.fn(), removePredecessor: vi.fn(),
} }));

const task = { id: "t2", project_id: "p1", original_code: "A04", title: "Technical drawings", lifecycle_status: "in_progress", phase: "Design", category: "Drawings", description: "", evidence_required: false };
const rows = [
  { id: "s1", title: "Floor plan", done: true, done_by_name: "Asha" },
  { id: "s2", title: "Electrical layout", done: false },
];
const supervisor = { id: "u-sup", role: "supervisor" };
const worker = { id: "u-emp", role: "internal_employee" };

beforeEach(() => {
  vi.clearAllMocks();
  taskExecutionApi.subtasks.mockResolvedValue(rows);
});

describe("TaskSubtasks", () => {
  it("shows progress and lets the team tick a step off", async () => {
    const onCounts = vi.fn();
    taskExecutionApi.updateSubtask.mockResolvedValue(rows.map(row => ({ ...row, done: true })));
    render(<TaskSubtasks projectId="p1" task={task} user={worker} roles={["internal_employee"]} onCounts={onCounts}/>);
    expect(await screen.findByText("1 of 2 done")).toBeInTheDocument();
    expect(onCounts).toHaveBeenLastCalledWith({ done: 1, total: 2 });
    // A team member ticks, but can't reshape the list.
    expect(screen.queryByLabelText("New subtask")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Tick off Electrical layout" }));
    await waitFor(() => expect(taskExecutionApi.updateSubtask).toHaveBeenCalledWith("p1", "t2", "s2", { done: true }));
    expect(await screen.findByText("2 of 2 done")).toBeInTheDocument();
    expect(onCounts).toHaveBeenLastCalledWith({ done: 2, total: 2 });
  });

  it("lets a Supervisor add several steps at once by pasting lines", async () => {
    taskExecutionApi.addSubtasks.mockResolvedValue([...rows, { id: "s3", title: "Plumbing layout", done: false }, { id: "s4", title: "Ceiling plan", done: false }]);
    render(<TaskSubtasks projectId="p1" task={task} user={supervisor} roles={["site_supervisor"]}/>);
    const input = await screen.findByLabelText("New subtask");
    fireEvent.change(input, { target: { value: "- Plumbing layout\n2. Ceiling plan\n" } });
    fireEvent.click(screen.getByRole("button", { name: /Add/ }));
    await waitFor(() => expect(taskExecutionApi.addSubtasks).toHaveBeenCalledWith("p1", "t2", ["Plumbing layout", "Ceiling plan"]));
    expect(await screen.findByText("Ceiling plan")).toBeInTheDocument();
  });

  it("renames, reorders and removes for a planner", async () => {
    taskExecutionApi.updateSubtask.mockResolvedValue([{ ...rows[0], title: "Ground floor plan" }, rows[1]]);
    taskExecutionApi.reorderSubtasks.mockResolvedValue([rows[1], rows[0]]);
    taskExecutionApi.removeSubtask.mockResolvedValue([rows[1]]);
    render(<TaskSubtasks projectId="p1" task={task} user={{ id: "a", role: "admin" }} roles={[]}/>);
    fireEvent.click(await screen.findByRole("button", { name: "Rename Floor plan" }));
    fireEvent.change(screen.getByLabelText("Subtask title"), { target: { value: "Ground floor plan" } });
    fireEvent.click(screen.getByRole("button", { name: "Save title" }));
    await waitFor(() => expect(taskExecutionApi.updateSubtask).toHaveBeenCalledWith("p1", "t2", "s1", { title: "Ground floor plan" }));
    fireEvent.click(await screen.findByRole("button", { name: "Move Ground floor plan down" }));
    await waitFor(() => expect(taskExecutionApi.reorderSubtasks).toHaveBeenCalledWith("p1", "t2", ["s2", "s1"]));
    fireEvent.click(await screen.findByRole("button", { name: "Remove Floor plan" }));
    await waitFor(() => expect(taskExecutionApi.removeSubtask).toHaveBeenCalledWith("p1", "t2", "s1"));
  });

  it("is read-only on a finished task", async () => {
    render(<TaskSubtasks projectId="p1" task={{ ...task, lifecycle_status: "completed" }} user={supervisor} roles={["site_supervisor"]}/>);
    expect(await screen.findByText("1 of 2 done")).toBeInTheDocument();
    expect(screen.queryByLabelText("New subtask")).toBeNull();
    expect(screen.getByRole("button", { name: "Tick off Electrical layout" })).toBeDisabled();
  });

  it("stops submission while a subtask is open", () => {
    const detail = { task_kind: "work", progress_updates: [{ reviewed_at: null, evidence: [] }] };
    expect(submitBlocker(detail, 1)).toBe("subtasks");
    expect(submitBlocker(detail, 0)).toBeNull();
  });
});

describe("EditTaskModal", () => {
  const tasks = [
    { id: "t1", original_code: "A03", title: "Layout", lifecycle_status: "completed", phase: "Design", category: "Drawings", predecessor_ids: [] },
    { ...task, lifecycle_status: "planned", predecessor_ids: ["t1"] },
    { id: "t3", original_code: "A05", title: "BOQ", lifecycle_status: "planned", phase: "Design", category: "Costing", predecessor_ids: ["t2"] },
    { id: "t4", original_code: "B01", title: "Permit", lifecycle_status: "planned", phase: "Civil", category: "Approvals", predecessor_ids: [] },
  ];

  it("saves details and changes what the task waits on", async () => {
    taskExecutionApi.list.mockResolvedValue(tasks);
    const onSaved = vi.fn();
    render(<EditTaskModal projectId="p1" task={{ ...task, lifecycle_status: "planned" }} onClose={vi.fn()} onSaved={onSaved}/>);
    expect(await screen.findByText("A03 · Layout")).toBeInTheDocument();
    // A05 comes after this task, so it can't be picked (that would loop).
    const picker = screen.getByLabelText("Add a task it waits on");
    expect(Array.from(picker.options).map(option => option.textContent)).toEqual(["Add a task it waits on…", "B01 · Permit"]);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Technical drawings & MEP" } });
    fireEvent.click(screen.getByLabelText("Proof required to finish"));
    fireEvent.click(screen.getByRole("button", { name: "Stop waiting on A03" }));
    fireEvent.change(picker, { target: { value: "t4" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(taskExecutionApi.updateTask).toHaveBeenCalledWith("p1", "t2", { title: "Technical drawings & MEP", evidence_required: true, reason: undefined });
    expect(taskExecutionApi.removePredecessor).toHaveBeenCalledWith("p1", "t2", "t1");
    expect(taskExecutionApi.addPredecessor).toHaveBeenCalledWith("p1", "t2", { predecessor_task_id: "t4", reason: undefined });
  });

  it("explains that a started task can't take a new wait", async () => {
    taskExecutionApi.list.mockResolvedValue(tasks);
    render(<EditTaskModal projectId="p1" task={task} onClose={vi.fn()} onSaved={vi.fn()}/>);
    expect(await screen.findByText(/can stop waiting on a task but not start waiting on a new one/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Add a task it waits on")).toBeNull();
  });
});

describe("SubtaskListEditor", () => {
  function Harness({ onChange }) {
    const [value, setValue] = useState(["Measure"]);
    return <SubtaskListEditor value={value} onChange={next => { setValue(next); onChange(next); }}/>;
  }

  it("adds pasted lines, reorders and removes", () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange}/>);
    fireEvent.change(screen.getByLabelText("Add a subtask"), { target: { value: "• Draw\n• Check" } });
    fireEvent.click(screen.getByRole("button", { name: /Add/ }));
    expect(onChange).toHaveBeenLastCalledWith(["Measure", "Draw", "Check"]);
    fireEvent.click(screen.getByRole("button", { name: "Move subtask 3 up" }));
    expect(onChange).toHaveBeenLastCalledWith(["Measure", "Check", "Draw"]);
    fireEvent.click(screen.getByRole("button", { name: "Remove subtask 1" }));
    expect(onChange).toHaveBeenLastCalledWith(["Check", "Draw"]);
  });
});
