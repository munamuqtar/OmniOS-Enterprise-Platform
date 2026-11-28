import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { api } from "../../services/api/client";
import MyAttendancePage from "./MyAttendancePage";

vi.mock("../../services/api/client", () => ({ api: { get: vi.fn(), post: vi.fn() }, unwrap: (res) => res.data }));

const schedule = { start: "08:00:00", end: "16:00:00", hours_per_day: "8.00", working_days: [0, 1, 2, 3, 4] };
const setup = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><MyAttendancePage /></MemoryRouter>
  </QueryClientProvider>
);

describe("My attendance", () => {
  beforeEach(() => vi.clearAllMocks());

  it("checks in when not checked in", async () => {
    api.get.mockImplementation(async (url) => ({ data: url === "/attendance/today/"
      ? { open: null, records: [], on_leave: false, schedule } : { results: [], count: 0 } }));
    api.post.mockResolvedValue({ data: {} });
    setup();
    expect(await screen.findByText("Mon, Tue, Wed, Thu, Fri, 08:00 – 16:00", { exact: false })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /check in/i }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/attendance/check-in/"));
  });

  it("offers only check out while a record is open and shows the server error", async () => {
    api.get.mockImplementation(async (url) => ({ data: url === "/attendance/today/"
      ? { open: { id: "a1", check_in: "2026-11-23T08:20:00+03:00", is_late: true }, records: [{}], on_leave: false, schedule }
      : { results: [], count: 0 } }));
    api.post.mockRejectedValue({ response: { status: 400, data: { message: "Validation failed", errors: { check_out: ["You are not checked in."] } } } });
    setup();
    expect(await screen.findByRole("button", { name: /check out/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /check in/i })).toBeNull();
    expect(screen.getByText("Late")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /check out/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You are not checked in.");
  });
});
