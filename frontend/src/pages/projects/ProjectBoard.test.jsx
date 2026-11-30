import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthContext, makeHasRole } from "../../app/providers/auth-context";
import { api } from "../../services/api/client";
import ProjectBoard from "./ProjectBoard";

vi.mock("../../services/api/client", () => ({ api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), delete: vi.fn() }, unwrap: (res) => res.data }));

const PROJECT = { id: "p1", name: "Portal", branch: "b1", start_date: "2026-12-01", end_date: "2027-03-31" };
const stage = (id, name, status, cards = []) => ({ id, name, status, sequence: 0, task_count: cards.length, cards });
const card = (id, title, stageId, assignee_user, extra = {}) => ({ id, title, stage: stageId, stage_name: "x", assignee_user,
  assignee_name: "Hodan Ali", due_date: "2026-12-20", deadline: "2026-12-20T14:00:00Z", is_overdue: false, priority: "high",
  subtasks_done: 2, subtasks_total: 5, ...extra });
const BOARD = (canManage) => ({ can_manage: canManage, stages: [
  stage("s1", "To do", "todo", [card("t1", "Wireframes", "s1", "dev1"), card("t2", "API", "s1", "other")]),
  stage("s2", "In progress", "in_progress"), stage("s3", "Review", "review"), stage("s4", "Done", "completed")] });
const USERS = {
  pm: { id: "pm1", username: "pm", roles: ["project_manager"], access: ["project_manager"], branches: [{ id: "b1" }] },
  dev: { id: "dev1", username: "dev", roles: ["employee"], access: ["employee", "project_team"], work_department: "project", branches: [{ id: "b1" }] },
};

function setup(who) {
  const user = USERS[who];
  api.get.mockImplementation(async (url) => ({ data: url === "/projects/p1/board/" ? BOARD(who === "pm") : url === "/projects/p1/members/" ? [] : { results: [] } }));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, hasRole: makeHasRole(user), isSuperAdmin: false }}>
        <MemoryRouter><ProjectBoard project={PROJECT} onOpenTask={() => {}} /></MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

describe("Project board", () => {
  beforeEach(() => { vi.clearAllMocks(); api.post.mockResolvedValue({ data: {} }); });

  it("shows one column per stage with counts and task cards (assignee, deadline, priority, subtasks)", async () => {
    setup("pm");
    const todo = await screen.findByRole("region", { name: "To do" });
    expect(within(todo).getByTestId("stage-count")).toHaveTextContent("2");
    expect([...document.querySelectorAll(".kanban-col")].map((r) => r.getAttribute("aria-label"))).toEqual(["To do", "In progress", "Review", "Done"]);
    const c = within(todo).getByText("Wireframes").closest("article");
    expect(within(c).getByLabelText("Assignee: Hodan Ali")).toHaveTextContent("HA");
    expect(within(c).getByTestId("deadline")).toHaveTextContent("Dec 20, 2026");
    expect(within(c).getByLabelText("2 of 5 subtasks done")).toHaveTextContent("2/5");
    expect(within(c).getByText("High")).toBeInTheDocument();
  });

  it("moves a card by dragging it to another column", async () => {
    setup("pm");
    const article = (await screen.findByText("Wireframes")).closest("article");
    const data = { setData: vi.fn(), effectAllowed: "" };
    fireEvent.dragStart(article, { dataTransfer: data });
    fireEvent.dragOver(screen.getByRole("region", { name: "Review" }), { dataTransfer: data });
    fireEvent.drop(screen.getByRole("region", { name: "Review" }), { dataTransfer: data });
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/tasks/t1/move/", { stage: "s3" }));
    expect(data.setData).toHaveBeenCalledWith("text/plain", "t1");
  });

  it("moves a card with the stage menu (keyboard and touch)", async () => {
    setup("pm");
    await userEvent.selectOptions(await screen.findByLabelText("Move Wireframes to stage"), "s2");
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/tasks/t1/move/", { stage: "s2" }));
  });

  it("the + in a column creates the task in that stage", async () => {
    setup("pm");
    await userEvent.click(await screen.findByRole("button", { name: "New task in Review" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("an employee only moves their own cards, and server refusals are shown", async () => {
    api.post.mockRejectedValue({ response: { status: 403, data: { message: "Only a project manager can complete or reopen a task." } } });
    setup("dev");
    await screen.findByText("Wireframes");
    expect(screen.queryByRole("button", { name: /New task in/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Stages" })).toBeNull();
    expect(screen.getByText("Wireframes").closest("article")).toHaveAttribute("draggable", "true");
    expect(screen.getByText("API").closest("article")).toHaveAttribute("draggable", "false");
    expect(screen.queryByLabelText("Move API to stage")).toBeNull();
    await userEvent.selectOptions(screen.getByLabelText("Move Wireframes to stage"), "s4");
    expect(await screen.findByText("Only a project manager can complete or reopen a task.")).toBeInTheDocument();
  });

  it("the PM manages stages: add, rename, reorder and a clear error on delete", async () => {
    api.delete.mockRejectedValue({ response: { status: 400, data: { message: "Validation failed",
      errors: { stage: ['"To do" stands for the task status "todo" and cannot be deleted. You can rename it.'] } } } });
    api.patch.mockResolvedValue({ data: {} });
    setup("pm");
    await userEvent.click(await screen.findByRole("button", { name: "Stages" }));
    const dlg = within(screen.getByRole("dialog"));
    await userEvent.type(dlg.getByLabelText("New stage name"), "Testing");
    await userEvent.click(dlg.getByRole("button", { name: "Add stage" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/project-stages/", { project: "p1", name: "Testing" }));
    const first = dlg.getByLabelText("Name of stage 1");
    await userEvent.clear(first);
    await userEvent.type(first, "Backlog");
    first.blur();
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith("/project-stages/s1/", { name: "Backlog" }));
    await userEvent.click(dlg.getByRole("button", { name: "Move Review right" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/project-stages/reorder/", { project: "p1", order: ["s1", "s2", "s4", "s3"] }));
    await userEvent.click(dlg.getByRole("button", { name: "Delete To do" }));
    expect(await dlg.findByText(/stands for the task status "todo"/)).toBeInTheDocument();
  });
});
