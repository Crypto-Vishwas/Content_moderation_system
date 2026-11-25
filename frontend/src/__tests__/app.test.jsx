import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import App from "../App";
import { createMockApi } from "../services/mockApi";
import { severityForScore } from "../services/constants";

const renderAt = (path) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );

describe("thresholds mirror backend constants", () => {
  it.each([
    [0, "safe"], [0.2999, "safe"], [0.3, "low"], [0.4999, "low"],
    [0.5, "medium"], [0.7999, "medium"], [0.8, "high"], [1, "high"], [null, "bypassed"],
  ])("%s -> %s", (score, sev) => expect(severityForScore(score)).toBe(sev));
});

describe("mock API rules", () => {
  it("exempt sender is not scored and routing matches severity", async () => {
    const api = createMockApi({ latency: 0 });
    const msgs = await api.getMessages();
    const exempt = msgs.find((m) => m.sender_email === "best.friend@example.com");
    expect(exempt.toxicity_score).toBeNull();
    expect(exempt.status).toBe("allowed");
    expect(msgs.find((m) => m.gmail_message_id === "demo-004").status).toBe("restricted");
    expect((await api.getReviewQueue()).length).toBe(2);
  });

  it("sync does not reprocess duplicates", async () => {
    const api = createMockApi({ latency: 0 });
    expect((await api.syncMessages()).processed).toBe(2);
    expect((await api.syncMessages()).processed).toBe(0);
  });
});

describe("pages", () => {
  it("dashboard shows counts", async () => {
    renderAt("/");
    const processed = await screen.findByText("Processed");
    expect(within(processed.parentElement).getByText("7")).toBeInTheDocument();
  });

  it("warning modal hides a warned message", async () => {
    const user = userEvent.setup();
    renderAt("/messages");
    await user.click(await screen.findByRole("button", { name: "Review warning" }));
    expect(screen.getByRole("dialog")).toHaveTextContent("may be offensive");
    await user.click(screen.getByRole("button", { name: "Hide / Cancel" }));
    expect(await screen.findByText("You chose to hide this message.")).toBeInTheDocument();
  });

  it("customization validates and adds a contact", async () => {
    const user = userEvent.setup();
    renderAt("/customization");
    await screen.findByText("Best Friend");
    await user.type(screen.getByLabelText("Contact e-mail"), "bad");
    await user.click(screen.getByRole("button", { name: "Add contact" }));
    expect(screen.getByRole("alert")).toHaveTextContent("valid e-mail");
    await user.clear(screen.getByLabelText("Contact e-mail"));
    await user.type(screen.getByLabelText("Contact e-mail"), "Mom@Example.com");
    await user.click(screen.getByRole("button", { name: "Add contact" }));
    expect(await screen.findByLabelText("Detection for mom@example.com")).not.toBeChecked();
  });

  it("moderator approves a queued message", async () => {
    const user = userEvent.setup();
    renderAt("/moderator");
    const approve = await screen.findAllByRole("button", { name: "Approve (show to user)" });
    const before = approve.length;
    await user.click(approve[0]);
    await waitFor(() =>
      expect(screen.getAllByRole("button", { name: "Approve (show to user)" })).toHaveLength(before - 1),
    );
    await user.click(screen.getByRole("tab", { name: "Decision history" }));
    expect(await screen.findByText("approved")).toBeInTheDocument();
  });
});
