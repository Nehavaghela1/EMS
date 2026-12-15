import { useState } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { GlobalKeyboardHandler } from "../GlobalKeyboardHandler";

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}

/** A page with an in-page editor that does not change the address, like Approvals. */
function EditorPage() {
  const [open, setOpen] = useState(false);
  return open ? (
    <div>
      <h2>Editing a flow</h2>
      <button type="button" data-esc-back onClick={() => setOpen(false)}>
        Back to approvals
      </button>
    </div>
  ) : (
    <button type="button" onClick={() => setOpen(true)}>
      Add flow
    </button>
  );
}

function renderAt(history: string[]) {
  return render(
    <MemoryRouter initialEntries={history} initialIndex={history.length - 1}>
      <GlobalKeyboardHandler />
      <Where />
      <Routes>
        <Route path="/settings/approvals" element={<EditorPage />} />
        <Route path="*" element={<p>Other page</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("Escape inside Settings", () => {
  it("closes an in-page editor and stays on the same page", async () => {
    const user = userEvent.setup();
    renderAt(["/settings/groups", "/settings/approvals"]);
    await user.click(screen.getByRole("button", { name: "Add flow" }));
    expect(screen.getByRole("heading", { name: "Editing a flow" })).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.getByRole("button", { name: "Add flow" })).toBeInTheDocument();
    expect(screen.getByTestId("where")).toHaveTextContent("/settings/approvals");
  });

  it("on a tab's main page, never jumps back to the previous tab", async () => {
    const user = userEvent.setup();
    renderAt(["/settings/groups", "/settings/approvals"]);
    await user.keyboard("{Escape}");
    expect(screen.getByTestId("where")).toHaveTextContent("/settings/approvals");
  });

  it("on a detail page, goes up to that tab's main page", async () => {
    const user = userEvent.setup();
    renderAt(["/settings/approvals", "/settings/locations/new"]);
    await user.keyboard("{Escape}");
    expect(screen.getByTestId("where")).toHaveTextContent("/settings/locations");
    expect(screen.getByTestId("where")).not.toHaveTextContent("/new");
  });
});
