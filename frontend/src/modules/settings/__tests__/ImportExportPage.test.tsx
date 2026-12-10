import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { ImportExportPage } from "../pages/ImportExportPage";
import * as platformApi from "../../platform/api";
import type { ImportForm } from "../../platform/api";

const FORMS: ImportForm[] = [
  {
    key: "departments",
    label: "Departments",
    note: "",
    can_import: true,
    can_export: true,
    columns: [{ name: "name", label: "Name", required: true, hint: "Unique", example: "Finance" }],
  },
  {
    key: "holidays",
    label: "Holidays",
    note: "",
    can_import: false,
    can_export: true,
    columns: [{ name: "name", label: "Name", required: true, hint: "", example: "" }],
  },
];

function renderPage() {
  return render(
    <MemoryRouter>
      <ImportExportPage />
    </MemoryRouter>,
  );
}

describe("Package 6.6: ImportExportPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(platformApi, "listImportForms").mockResolvedValue(FORMS);
  });

  it("uploads the chosen file and lists the rows that failed", async () => {
    const user = userEvent.setup();
    const upload = vi.spyOn(platformApi, "importFile").mockResolvedValue({
      rows: 3,
      imported: 2,
      failed: [{ row: 3, errors: ["name: required"] }],
    });
    renderPage();
    const file = new File(["name\nA\n\n"], "d.csv", { type: "text/csv" });
    const importButton = await screen.findByRole("button", { name: "Import departments" });
    expect(importButton).toBeDisabled();
    await user.upload(screen.getByLabelText("Departments file"), file);
    await user.click(importButton);
    expect(upload).toHaveBeenCalledWith("departments", file);
    const status = await screen.findByRole("status");
    expect(status).toHaveTextContent("2 of 3 rows imported, 1 not imported.");
    const row = within(status).getAllByRole("row")[1];
    expect(row).toHaveTextContent("3");
    expect(row).toHaveTextContent("name: required");
  });

  it("offers only what the role may do for each form", async () => {
    const user = userEvent.setup();
    const exp = vi.spyOn(platformApi, "downloadExport").mockResolvedValue();
    const tpl = vi.spyOn(platformApi, "downloadImportTemplate").mockResolvedValue();
    renderPage();
    const holidays = await screen.findByRole("region", { name: "Holidays" });
    expect(within(holidays).queryByRole("button", { name: /import/i })).toBeNull();
    await user.click(within(holidays).getByRole("button", { name: "Export holidays" }));
    expect(exp).toHaveBeenCalledWith("holidays");
    await user.click(screen.getByRole("button", { name: "Download departments template" }));
    expect(tpl).toHaveBeenCalledWith("departments");
  });
});
