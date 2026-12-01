import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.fn();
vi.mock("../../api/client", () => ({ api: (...args) => api(...args) }));

const { AccountSetupPage } = await import("./AccountSetupPage");

function fill(label, value) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

describe("AccountSetupPage", () => {
  beforeEach(() => api.mockReset());

  it("greets the person and sets their password", async () => {
    api.mockResolvedValueOnce({ name: "Priya", email: "priya@example.com" })
      .mockResolvedValueOnce({ email: "priya@example.com" });
    const onDone = vi.fn();
    render(<AccountSetupPage token="tok" onDone={onDone}/>);

    expect(await screen.findByText("Welcome, Priya")).toBeInTheDocument();
    fill("New password", "a-good-password");
    fill("Confirm password", "a-good-password");
    fireEvent.click(screen.getByRole("button", { name: "Set password" }));

    await waitFor(() => expect(onDone).toHaveBeenCalledWith("priya@example.com"));
    expect(JSON.parse(api.mock.calls[1][1].body)).toEqual({ token: "tok", password: "a-good-password" });
  });

  it("stops when the two passwords differ", async () => {
    api.mockResolvedValueOnce({ name: "Priya", email: "priya@example.com" });
    render(<AccountSetupPage token="tok" onDone={vi.fn()}/>);
    await screen.findByText("Welcome, Priya");
    fill("New password", "a-good-password");
    fill("Confirm password", "something-else");
    fireEvent.click(screen.getByRole("button", { name: "Set password" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("don't match");
    expect(api).toHaveBeenCalledTimes(1);
  });

  it("explains an expired or used link", async () => {
    api.mockRejectedValueOnce(new Error("This link has expired or was already used."));
    render(<AccountSetupPage token="old" onDone={vi.fn()}/>);
    expect(await screen.findByText("This link can't be used")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("expired");
  });
});
