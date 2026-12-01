import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { projectsApi } from "../../api/projectsApi";
import { ProjectWorkspace } from "./components/ProjectWorkspace";

vi.mock("../../api/projectsApi", () => ({ projectsApi: {
  detail: vi.fn(), activity: vi.fn(), setMembership: vi.fn(), endMembership: vi.fn(), requestRoleChange: vi.fn(),
  roleChanges: vi.fn(), reassignmentRequired: vi.fn(),
  dependencies: vi.fn(), externalGates: vi.fn(),
} }));

const references = {
  project_managers: [{ employee_id: "emp-pm-1", name: "Priya PM", designation: "Project Manager" }],
  supervisors: [{ employee_id: "emp-sup-1", name: "Sanjay Supervisor", designation: "Site Supervisor" }],
  internal_employees: [{ employee_id: "emp-ie-1", name: "Rahul Employee", designation: "Site Engineer" }],
};

const baseProject = {
  id: "p1", code: "P1", name: "Test project", client_name: "Client", site_address: "Site",
  start_date: "2026-08-01", target_handover_date: null, template_version_id: "v1", status: "draft",
  memberships: [{ id: "m-pm", employee_id: "emp-pm-existing", user_id: "u-pm-existing", name: "Existing PM", project_role: "project_manager" }],
  setup: { has_project_manager: true, has_site_supervisor: false, has_template: true, has_target_handover_date: false, activation_ready: false },
};

// ProjectsPage owns the pane in the URL; this mirrors that ownership so the
// tests still exercise real tab navigation rather than a fixed pane prop.
function Harness({ user }) {
  const [pane, setPane] = useState("overview");
  return <ProjectWorkspace
    projectId="p1" references={references} templates={[]} user={user}
    pane={pane} onPaneChange={setPane}
    onEdit={vi.fn()} onChanged={vi.fn().mockResolvedValue(undefined)} onDeleted={vi.fn()}
  />;
}

async function openTeamTab(user) {
  render(<Harness user={user}/>);
  await screen.findByText("Test project");
  fireEvent.click(screen.getByRole("button", { name: /^team$/i }));
  await screen.findByText("Add team member");
}

beforeEach(() => {
  vi.clearAllMocks();
  projectsApi.detail.mockResolvedValue(baseProject);
  projectsApi.activity.mockResolvedValue([]);
  projectsApi.roleChanges.mockResolvedValue([]);
  projectsApi.reassignmentRequired.mockResolvedValue([]);
  projectsApi.dependencies.mockResolvedValue({ total: 0, items: [] });
  projectsApi.externalGates.mockResolvedValue({ total: 0, items: [] });
});

describe("Add team member", () => {
  it("lets an Admin add an internal employee to the project team", async () => {
    projectsApi.setMembership.mockResolvedValue({ id: "mem-new", employee_id: "emp-ie-1", project_role: "internal_employee", starts_at: "2026-08-05T00:00:00Z" });
    await openTeamTab({ role: "admin", id: "u-admin" });

    fireEvent.change(screen.getByLabelText("Role"), { target: { value: "internal_employee" } });
    fireEvent.change(screen.getByLabelText("Person"), { target: { value: "emp-ie-1" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Assigned to support execution." } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    await waitFor(() => expect(projectsApi.setMembership).toHaveBeenCalledWith("p1", {
      employee_id: "emp-ie-1", project_role: "internal_employee", reason: "Assigned to support execution.",
    }));
    expect(await screen.findByText("Added to the project team.")).toBeInTheDocument();
  });

  it("adds a second Project Manager straight away and leaves out people already in the role", async () => {
    const project = { ...baseProject, status: "active", memberships: [...baseProject.memberships, { id: "m-pm-2", employee_id: "emp-pm-1", user_id: "u-pm-2", name: "Priya PM", project_role: "project_manager" }] };
    projectsApi.detail.mockResolvedValue(project);
    await openTeamTab({ role: "admin", id: "u-admin" });
    fireEvent.change(screen.getByLabelText("Role"), { target: { value: "project_manager" } });
    // Priya already holds the role, so nobody is left to add.
    expect(Array.from(screen.getByLabelText("Person").options).map(option => option.value)).toEqual([""]);

    projectsApi.detail.mockResolvedValue(baseProject);
    fireEvent.change(screen.getByLabelText("Role"), { target: { value: "site_supervisor" } });
    projectsApi.setMembership.mockResolvedValue({ id: "m-sup-new", employee_id: "emp-sup-1", project_role: "site_supervisor" });
    fireEvent.change(screen.getByLabelText("Person"), { target: { value: "emp-sup-1" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Second site supervisor." } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(await screen.findByText("Added to the project team.")).toBeInTheDocument();
  });

  it("lists every Project Manager in the summary", async () => {
    projectsApi.detail.mockResolvedValue({ ...baseProject, memberships: [...baseProject.memberships, { id: "m-pm-2", employee_id: "emp-pm-1", user_id: "u-pm-2", name: "Priya PM", project_role: "project_manager" }] });
    await openTeamTab({ role: "admin", id: "u-admin" });
    expect(screen.getByRole("heading", { name: "Existing PM, Priya PM" })).toBeInTheDocument();
  });

  it("only offers Internal Employee to a Supervisor, matching the backend's own permission rule", async () => {
    const project = { ...baseProject, memberships: [...baseProject.memberships, { id: "m-sup", employee_id: "emp-sup-existing", user_id: "u-sup", name: "Existing Supervisor", project_role: "site_supervisor" }] };
    projectsApi.detail.mockResolvedValue(project);
    await openTeamTab({ role: "supervisor", id: "u-sup" });

    const roleSelect = screen.getByLabelText("Role");
    const optionValues = Array.from(roleSelect.options).map(option => option.value);
    expect(optionValues).toEqual(["internal_employee"]);
  });

  it("hides the Add team member section for a role with no assignable options", async () => {
    render(<Harness user={{ role: "internal_employee", id: "u-ie" }}/>);
    await screen.findByText("Test project");
    fireEvent.click(screen.getByRole("button", { name: /^team$/i }));
    await screen.findByText("Memberships");
    expect(screen.queryByText("Add team member")).not.toBeInTheDocument();
  });

  it("hides the planning panes from a Supervisor, matching the backend's template-role guard", async () => {
    render(<Harness user={{ role: "supervisor", id: "u-sup" }}/>);
    await screen.findByText("Test project");
    expect(screen.queryByRole("button", { name: /template review/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /external gates/i })).not.toBeInTheDocument();
  });
});

describe("Remove team member", () => {
  const projectWithInternalEmployee = {
    ...baseProject,
    memberships: [...baseProject.memberships, { id: "m-ie", employee_id: "emp-ie-existing", user_id: "u-ie-existing", name: "Existing Employee", project_role: "internal_employee" }],
  };

  const withSecondPm = project => ({
    ...project,
    memberships: [...project.memberships, { id: "m-pm-2", employee_id: "emp-pm-2", user_id: "u-pm-2", name: "Second PM", project_role: "project_manager" }],
  });

  it("lets an Admin remove an Internal Employee, with a reason, and refreshes the team", async () => {
    projectsApi.detail.mockResolvedValue(projectWithInternalEmployee);
    projectsApi.endMembership.mockResolvedValue({ id: "m-ie", ends_at: "2026-09-02T00:00:00Z" });
    await openTeamTab({ role: "admin", id: "u-admin" });

    fireEvent.click(screen.getByRole("button", { name: "Remove Existing Employee" }));
    const dialog = await screen.findByRole("dialog", { name: "Remove Existing Employee" });
    fireEvent.change(within(dialog).getByLabelText("Reason"), { target: { value: "No longer needed on site." } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove" }));

    await waitFor(() => expect(projectsApi.endMembership).toHaveBeenCalledWith("p1", "m-ie", "No longer needed on site."));
    expect(projectsApi.detail).toHaveBeenCalledTimes(2);
  });

  it("hides Remove from an Internal Employee viewing their own project team", async () => {
    projectsApi.detail.mockResolvedValue(projectWithInternalEmployee);
    render(<Harness user={{ role: "internal_employee", id: "u-ie-existing" }}/>);
    await screen.findByText("Test project");
    fireEvent.click(screen.getByRole("button", { name: /^team$/i }));
    await screen.findByText("Memberships");

    expect(screen.queryByRole("button", { name: /^Remove/ })).not.toBeInTheDocument();
  });

  it("lets an Admin remove a Project Manager directly while the project is draft or on hold", async () => {
    for (const status of ["draft", "on_hold"]) {
      vi.clearAllMocks();
      projectsApi.detail.mockResolvedValue({ ...projectWithInternalEmployee, status });
      projectsApi.activity.mockResolvedValue([]);
      projectsApi.roleChanges.mockResolvedValue([]);
      projectsApi.reassignmentRequired.mockResolvedValue([]);
      projectsApi.endMembership.mockResolvedValue({ id: "m-pm", ends_at: "2026-09-02T00:00:00Z" });
      const { unmount } = render(<Harness user={{ role: "admin", id: "u-admin" }}/>);
      await screen.findByText("Test project");
      fireEvent.click(screen.getByRole("button", { name: /^team$/i }));
      fireEvent.click(await screen.findByRole("button", { name: "Remove Existing PM" }));
      const dialog = await screen.findByRole("dialog", { name: "Remove Existing PM" });
      fireEvent.change(within(dialog).getByLabelText("Reason"), { target: { value: "Reassigning the PM." } });
      fireEvent.click(within(dialog).getByRole("button", { name: "Remove" }));
      await waitFor(() => expect(projectsApi.endMembership).toHaveBeenCalledWith("p1", "m-pm", "Reassigning the PM."));
      unmount();
    }
  });

  it("on an active project offers Remove for one of several PMs, but not for the only one", async () => {
    projectsApi.detail.mockResolvedValue({ ...projectWithInternalEmployee, status: "active" });
    const { unmount } = render(<Harness user={{ role: "admin", id: "u-admin" }}/>);
    await screen.findByText("Test project");
    fireEvent.click(screen.getByRole("button", { name: /^team$/i }));
    await screen.findByText("Memberships");
    expect(screen.queryByRole("button", { name: "Remove Existing PM" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Replace Existing PM" })).toBeInTheDocument();
    unmount();

    projectsApi.detail.mockResolvedValue(withSecondPm({ ...projectWithInternalEmployee, status: "active" }));
    await openTeamTab({ role: "admin", id: "u-admin" });
    expect(screen.getByRole("button", { name: "Remove Existing PM" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Remove Second PM" })).toBeInTheDocument();
  });

  it("lets the project's own PM remove a Supervisor, but not a Project Manager", async () => {
    const draftWithSupervisor = {
      ...projectWithInternalEmployee,
      memberships: [...projectWithInternalEmployee.memberships, { id: "m-sup", employee_id: "emp-sup-existing", user_id: "u-sup-existing", name: "Existing Supervisor", project_role: "site_supervisor" }],
    };
    projectsApi.detail.mockResolvedValue(draftWithSupervisor);
    projectsApi.endMembership.mockResolvedValue({ id: "m-sup", ends_at: "2026-09-02T00:00:00Z" });
    // "u-pm-existing" is this project's own PM (matches m-pm's user_id), not a global Admin.
    await openTeamTab({ role: "project_manager", id: "u-pm-existing" });

    expect(screen.queryByRole("button", { name: "Remove Existing PM" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Remove Existing Supervisor" }));
    const dialog = await screen.findByRole("dialog", { name: "Remove Existing Supervisor" });
    fireEvent.change(within(dialog).getByLabelText("Reason"), { target: { value: "Supervisor reassigned to another site." } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove" }));

    await waitFor(() => expect(projectsApi.endMembership).toHaveBeenCalledWith("p1", "m-sup", "Supervisor reassigned to another site."));
  });
});

describe("Replace one Project Manager / Supervisor", () => {
  const activeProjectWithSupervisor = {
    ...baseProject,
    status: "active",
    memberships: [...baseProject.memberships, { id: "m-sup", employee_id: "emp-sup-existing", user_id: "u-sup-existing", name: "Existing Supervisor", project_role: "site_supervisor" }],
  };

  it("offers Replace on the Supervisor to the project's own PM, never on PMs", async () => {
    projectsApi.detail.mockResolvedValue(activeProjectWithSupervisor);
    render(<Harness user={{ role: "project_manager", id: "u-pm-existing" }}/>);
    await screen.findByText("Test project");
    fireEvent.click(screen.getByRole("button", { name: /^team$/i }));
    await screen.findByText("Memberships");
    expect(screen.getAllByRole("button", { name: /^Replace/ })).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Replace Existing Supervisor" })).toBeInTheDocument();
  });

  it("does not offer Replace to a Supervisor", async () => {
    projectsApi.detail.mockResolvedValue(activeProjectWithSupervisor);
    render(<Harness user={{ role: "supervisor", id: "u-sup-existing" }}/>);
    await screen.findByText("Test project");
    fireEvent.click(screen.getByRole("button", { name: /^team$/i }));
    await screen.findByText("Memberships");
    expect(screen.queryByRole("button", { name: /^Replace/ })).not.toBeInTheDocument();
  });

  it("replaces exactly the person picked, naming them in the request", async () => {
    projectsApi.detail.mockResolvedValue(activeProjectWithSupervisor);
    projectsApi.requestRoleChange.mockResolvedValue({ id: "rc1", role_type: "site_supervisor", change_type: "replacement", status: "pending" });
    await openTeamTab({ role: "admin", id: "u-admin" });

    fireEvent.click(screen.getByRole("button", { name: "Replace Existing Supervisor" }));
    const dialog = await screen.findByRole("dialog", { name: "Replace Existing Supervisor" });
    fireEvent.change(within(dialog).getByLabelText("Select active user"), { target: { value: "emp-sup-1" } });
    fireEvent.change(within(dialog).getByLabelText("Reason"), { target: { value: "Moving to another site." } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Request replacement" }));

    await waitFor(() => expect(projectsApi.requestRoleChange).toHaveBeenCalledWith("p1", {
      role_type: "site_supervisor", change_type: "replacement", replacement_employee_id: "emp-sup-1",
      previous_membership_id: "m-sup", reason: "Moving to another site.",
    }));
  });

  it("submits a vacate request for the picked person, with no replacement named", async () => {
    projectsApi.detail.mockResolvedValue(activeProjectWithSupervisor);
    projectsApi.requestRoleChange.mockResolvedValue({ id: "rc1", role_type: "site_supervisor", change_type: "vacate", status: "pending" });
    await openTeamTab({ role: "admin", id: "u-admin" });

    fireEvent.click(screen.getByRole("button", { name: "Replace Existing Supervisor" }));
    const dialog = await screen.findByRole("dialog", { name: "Replace Existing Supervisor" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Vacate now, fill later" }));
    fireEvent.change(within(dialog).getByLabelText("Reason"), { target: { value: "Supervisor has left the organisation." } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Request vacate" }));

    await waitFor(() => expect(projectsApi.requestRoleChange).toHaveBeenCalledWith("p1", {
      role_type: "site_supervisor", change_type: "vacate", previous_membership_id: "m-sup", reason: "Supervisor has left the organisation.",
    }));
    expect(await screen.findByRole("dialog", { name: "Supervisor vacate requested" })).toBeInTheDocument();
  });
});
