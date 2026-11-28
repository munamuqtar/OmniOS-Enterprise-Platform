import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "../../services/api/client";
import { todayIso } from "../../utils/format";
import ActivitiesPanel from "./ActivitiesPanel";

vi.mock("../../services/api/client", () => ({
  api: { get: vi.fn(), post: vi.fn(), delete: vi.fn() }, unwrap: (res) => res.data,
}));

const planned = { id: "a1", type: "call", type_label: "Call", summary: "Call Ayaan", due_date: "2026-01-02", status: "planned",
                  overdue: true, assigned_to_name: "Samir Sales" };
const done = { id: "a2", type: "email", type_label: "Email", summary: "Send brochure", due_date: null, status: "done",
               overdue: false, done_at: "2026-01-01T10:00:00Z" };

const setup = (opp = { id: "o1", branch: "b1", stage: "qualified" }) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ActivitiesPanel opportunity={opp} />
  </QueryClientProvider>
);

describe("Activities panel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.get.mockImplementation(async (url) => ({ data: url === "/activities/" ? { results: [planned, done] } : [] }));
    api.post.mockResolvedValue({ data: {} });
    api.delete.mockResolvedValue({ data: {} });
  });

  it("lists activities, flags overdue ones, and only offers done/delete on planned ones", async () => {
    setup();
    const item = (await screen.findByText("Call Ayaan")).closest("li");
    expect(item).toHaveClass("overdue");
    expect(within(item).getByText(/overdue/)).toBeInTheDocument();
    const doneItem = screen.getByText("Send brochure").closest("li");
    expect(within(doneItem).queryByRole("button")).toBeNull();
    expect(api.get).toHaveBeenCalledWith("/activities/", { params: { opportunity: "o1" } });
  });

  it("marks a planned activity done and deletes one", async () => {
    setup();
    await userEvent.click(await screen.findByRole("button", { name: 'Mark "Call Ayaan" done' }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/activities/a1/done/"));
    await userEvent.click(screen.getByRole("button", { name: 'Delete "Call Ayaan"' }));
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith("/activities/a1/"));
  });

  it("schedules an activity, and refuses an empty summary before sending", async () => {
    setup();
    await screen.findByText("Call Ayaan");
    await userEvent.click(screen.getByRole("button", { name: "Schedule activity" }));
    expect(await screen.findByText("Describe the activity.")).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
    await userEvent.selectOptions(screen.getByLabelText(/^Type/), "meeting");
    await userEvent.type(screen.getByLabelText(/^Summary/), "Demo at their office");
    await userEvent.click(screen.getByRole("button", { name: "Schedule activity" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/activities/", {
      type: "meeting", summary: "Demo at their office", due_date: todayIso(1), assigned_to: null, opportunity: "o1" }));
  });

  it("shows the server's field error", async () => {
    api.post.mockRejectedValue({ response: { status: 400, data: { message: "Validation failed",
      errors: { due_date: ["The due date cannot be in the past."] } } } });
    setup();
    await screen.findByText("Call Ayaan");
    await userEvent.type(screen.getByLabelText(/^Summary/), "x");
    await userEvent.click(screen.getByRole("button", { name: "Schedule activity" }));
    expect((await screen.findAllByText("The due date cannot be in the past.")).length).toBeGreaterThan(0);
  });

  it("does not offer scheduling on a lost opportunity", async () => {
    setup({ id: "o1", branch: "b1", stage: "lost" });
    await screen.findByText("Call Ayaan");
    expect(screen.queryByRole("button", { name: "Schedule activity" })).toBeNull();
  });
});
