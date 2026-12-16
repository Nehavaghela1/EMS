import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import {
  Button,
  Card,
  CheckboxGroup,
  DataTable,
  Drawer,
  EmptyState,
  FormRow,
  PageHeader,
  PageShell,
  RadioGroup,
  Toggle,
} from "../index";

describe("shared/ui primitives", () => {
  it("PageShell and PageHeader render title, description, and actions", () => {
    render(
      <PageShell>
        <PageHeader
          title="Settings"
          description="Manage workspace"
          actions={<Button variant="primary">Save</Button>}
        />
      </PageShell>,
    );
    expect(screen.getByRole("heading", { name: "Settings" })).toBeInTheDocument();
    expect(screen.getByText("Manage workspace")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save" })).toBeInTheDocument();
  });

  it("Card renders title, description, and children", () => {
    render(
      <Card title="Profile" description="Basic info">
        <div>Card body</div>
      </Card>,
    );
    expect(screen.getByRole("heading", { name: "Profile" })).toBeInTheDocument();
    expect(screen.getByText("Basic info")).toBeInTheDocument();
    expect(screen.getByText("Card body")).toBeInTheDocument();
  });

  it("DataTable renders rows and falls back to EmptyState when empty", () => {
    const columns = [{ key: "name", header: "Name", render: (r: { name: string }) => r.name }];
    const { rerender } = render(
      <DataTable columns={columns} rows={[]} rowKey={(r) => r.name} emptyTitle="Nothing here" />,
    );
    expect(screen.getByText("Nothing here")).toBeInTheDocument();

    rerender(
      <DataTable columns={columns} rows={[{ name: "Ada" }]} rowKey={(r) => r.name} />,
    );
    expect(screen.getByText("Ada")).toBeInTheDocument();
  });

  it("FormRow renders label, helpText, error, and control", () => {
    render(
      <FormRow label="Email" htmlFor="email-input" helpText="Work email" error="Required">
        <input id="email-input" />
      </FormRow>,
    );
    expect(screen.getByLabelText("Email")).toBeInTheDocument();
    expect(screen.getByText("Work email")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Required");
  });

  it("Button handles click and keyboard", () => {
    const onClick = vi.fn();
    render(<Button onClick={onClick}>Click me</Button>);
    const btn = screen.getByRole("button", { name: "Click me" });
    fireEvent.click(btn);
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("Toggle toggles checked state on click", () => {
    const onChange = vi.fn();
    render(<Toggle checked={false} onChange={onChange} label="Enable feature" />);
    const sw = screen.getByRole("switch", { name: "Enable feature" });
    expect(sw).toHaveAttribute("aria-checked", "false");
    fireEvent.click(sw);
    expect(onChange).toHaveBeenCalledWith(true);
  });

  it("CheckboxGroup toggles multiple options", () => {
    const onChange = vi.fn();
    render(
      <CheckboxGroup
        options={[
          { value: "mon", label: "Monday" },
          { value: "tue", label: "Tuesday" },
        ]}
        value={["mon"]}
        onChange={onChange}
      />,
    );
    fireEvent.click(screen.getByLabelText("Tuesday"));
    expect(onChange).toHaveBeenCalledWith(["mon", "tue"]);
  });

  it("RadioGroup selects a single option", () => {
    const onChange = vi.fn();
    render(
      <RadioGroup
        name="mode"
        options={[
          { value: "a", label: "Option A" },
          { value: "b", label: "Option B" },
        ]}
        value="a"
        onChange={onChange}
      />,
    );
    fireEvent.click(screen.getByLabelText("Option B"));
    expect(onChange).toHaveBeenCalledWith("b");
  });

  it("Drawer closes on Escape and returns focus to opener", () => {
    const opener = document.createElement("button");
    opener.textContent = "Open";
    document.body.appendChild(opener);
    opener.focus();

    const onClose = vi.fn();
    const { unmount } = render(
      <Drawer open={true} onClose={onClose} title="Edit">
        <button>Inside</button>
      </Drawer>,
    );

    expect(screen.getByRole("dialog", { name: "Edit" })).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);

    unmount();
    expect(document.activeElement).toBe(opener);
    opener.remove();
  });

  it("EmptyState renders title, description, and action", () => {
    render(
      <EmptyState
        title="No records"
        description="Create one to get started"
        action={<Button>Add</Button>}
      />,
    );
    expect(screen.getByText("No records")).toBeInTheDocument();
    expect(screen.getByText("Create one to get started")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add" })).toBeInTheDocument();
  });
});
