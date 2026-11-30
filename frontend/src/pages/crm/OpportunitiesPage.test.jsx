import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { AuthContext, makeHasRole } from "../../app/providers/auth-context";
import { api } from "../../services/api/client";
import OpportunitiesPage from "./OpportunitiesPage";

vi.mock("../../services/api/client", () => ({
  api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn() },
  unwrap: (res) => res.data,
}));

const card = { id: "o1", name: "Fleet deal", contact_name: "Ayaan", expected_revenue: "3000", stage: "new", quote_count: 0,
               priority: 2, next_activity: { type: "call", summary: "Call Ayaan", due_at: "2020-01-01T06:00:00Z", overdue: true } };
const board = {
  lost_count: 0,
  columns: [
    { stage: "new", label: "New", count: 1, expected_revenue: "3000", cards: [card] },
    { stage: "qualified", label: "Qualified", count: 0, expected_revenue: 0, cards: [] },
    { stage: "proposition", label: "Proposition", count: 0, expected_revenue: 0, cards: [] },
    { stage: "approved", label: "Approved", count: 0, expected_revenue: 0, cards: [] },
  ],
};

function setup() {
  const user = { username: "s", roles: ["sales"], branches: [{ id: "b1", name: "Mogadishu" }] };
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, hasRole: makeHasRole(user), isSuperAdmin: false }}>
        <MemoryRouter><OpportunitiesPage /></MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

describe("Opportunities kanban", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.get.mockImplementation(async (url) => ({ data: url === "/opportunities/board/" ? board : [] }));
    api.post.mockResolvedValue({ data: { ...card, stage: "qualified" } });
  });

  it("shows one column per stage with its count, total and cards", async () => {
    setup();
    const col = await screen.findByRole("region", { name: "New" });
    expect(within(col).getByText("Fleet deal")).toBeInTheDocument();
    expect(within(col).getByText("Ayaan")).toBeInTheDocument();
    expect(within(col).getAllByText("3,000")).toHaveLength(2);           // column total and card
    expect(screen.getAllByRole("region")).toHaveLength(4);
  });

  it("moves a card by dragging it to another column", async () => {
    setup();
    const article = (await screen.findByText("Fleet deal")).closest("article");
    const data = { setData: vi.fn(), effectAllowed: "" };
    fireEvent.dragStart(article, { dataTransfer: data });
    fireEvent.dragOver(screen.getByRole("region", { name: "Qualified" }), { dataTransfer: data });
    fireEvent.drop(screen.getByRole("region", { name: "Qualified" }), { dataTransfer: data });
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/opportunities/o1/stage/", { stage: "qualified", reason: "" }));
  });

  it("moves a card with the stage menu (keyboard and touch)", async () => {
    setup();
    await userEvent.selectOptions(await screen.findByLabelText("Move Fleet deal to stage"), "qualified");
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/opportunities/o1/stage/", { stage: "qualified", reason: "" }));
  });

  it("asks for a reason before marking a card lost", async () => {
    setup();
    await userEvent.selectOptions(await screen.findByLabelText("Move Fleet deal to stage"), "lost");
    expect(api.post).not.toHaveBeenCalled();
    await userEvent.type(screen.getByLabelText("Reason"), "Went with a competitor");
    await userEvent.click(screen.getByRole("button", { name: "Mark lost" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/opportunities/o1/stage/", { stage: "lost", reason: "Went with a competitor" }));
  });

  it("shows the server's reason when a move is refused", async () => {
    api.post.mockRejectedValue({ response: { status: 400, data: { message: "Validation failed", errors: { stage: ["Stages cannot be skipped. Move it to Qualified first."] } } } });
    setup();
    await userEvent.selectOptions(await screen.findByLabelText("Move Fleet deal to stage"), "proposition");
    expect(await screen.findByRole("alert")).toHaveTextContent("Move it to Qualified first");
  });

  it("validates a new opportunity before sending it", async () => {
    setup();
    await userEvent.click(await screen.findByRole("button", { name: "New opportunity" }));
    await userEvent.type(screen.getByLabelText(/Contact email/), "bad");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/valid email address/)).toBeInTheDocument();
    expect(screen.getByText("Expected revenue must be greater than 0.")).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
  });

  it("rates a card at once with a PATCH, and puts the stars back if it fails", async () => {
    api.patch.mockResolvedValueOnce({ data: { ...card, priority: 4 } });
    setup();
    const stars = await screen.findByRole("radiogroup", { name: "Rating of Fleet deal: 2 of 5 stars" });
    await userEvent.click(within(stars).getByRole("radio", { name: "4 stars" }));
    expect(stars).toHaveAccessibleName("Rating of Fleet deal: 4 of 5 stars");
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith("/opportunities/o1/", { priority: 4 }));
    api.patch.mockRejectedValueOnce({ response: { status: 400, data: { message: "Validation failed",
      errors: { priority: ["The rating must be between 0 and 5 stars."] } } } });
    await userEvent.click(within(stars).getByRole("radio", { name: "1 star" }));
    expect(await screen.findByText("The rating must be between 0 and 5 stars.")).toBeInTheDocument();
    expect(stars).toHaveAccessibleName("Rating of Fleet deal: 4 of 5 stars");
  });

  it("filters and sorts the board by stars", async () => {
    setup();
    await screen.findByText("Fleet deal");
    await userEvent.selectOptions(screen.getByLabelText("Stars"), "3");
    await userEvent.selectOptions(screen.getByLabelText("Sort"), "stars");
    await waitFor(() => expect(api.get).toHaveBeenLastCalledWith("/opportunities/board/", { params: { min_priority: "3", sort: "stars" } }));
  });

  it("shows the next planned activity on the card, red when overdue", async () => {
    setup();
    const icon = await screen.findByRole("button", { name: /^Next activity\. Call: Call Ayaan, due .* \(overdue\)\. Open activities$/ });
    expect(icon).toHaveClass("overdue");
    expect(icon.getAttribute("title")).toMatch(/^Call: Call Ayaan, due Jan 1, 2020, \d{1,2}:\d{2} [AP]M \(overdue\)$/);
  });
});
