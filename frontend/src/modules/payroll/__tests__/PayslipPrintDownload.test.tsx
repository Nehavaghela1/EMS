import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { PayslipDocumentModal } from "../components/PayslipDocumentModal";
import * as payroll from "../api";
import * as AuthContextModule from "../../../app/auth-context";

/** Package 5 fixes 6–8: Print and Download are separate. Download saves the server's
 * PDF under the server's file name and never opens a print dialog; Print prints that
 * same PDF from a frame in this page that goes away afterwards (no new tab). */

const ITEM = {
  id: "p1",
  month: 11,
  year: 2026,
  gross_salary: "50000.00",
  net_salary: "45000.00",
  total_deductions: "5000.00",
  components: [],
} as unknown as payroll.PayrollItem;

let print: ReturnType<typeof vi.fn>;
let open: ReturnType<typeof vi.fn>;
let clicked: { download: string; href: string }[];

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: { id: "u", email: "a@b.c", role: "employee", company_id: "c", grants: {} } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
  print = vi.fn();
  open = vi.fn();
  window.print = print as unknown as typeof window.print;
  window.open = open as unknown as typeof window.open;
  URL.createObjectURL = vi.fn(() => "blob:payslip");
  URL.revokeObjectURL = vi.fn();
  clicked = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    clicked.push({ download: this.download, href: this.href });
  });
});

afterEach(() => {
  document.querySelectorAll("iframe").forEach((f) => f.remove());
});

function renderModal() {
  render(<PayslipDocumentModal isOpen onClose={vi.fn()} item={ITEM} monthName="November" year={2026} />);
}

describe("payslip Download", () => {
  it("saves the server's PDF under the server's file name, with no print dialog", async () => {
    const file = new File(["%PDF"], "Payslip_ACME-0001_2026-11.pdf", { type: "application/pdf" });
    const get = vi.spyOn(payroll, "downloadMyPayslipPdf").mockResolvedValue(file);
    renderModal();

    await userEvent.click(screen.getByRole("button", { name: /Download/ }));

    expect(get).toHaveBeenCalledWith("p1");
    expect(clicked).toEqual([{ download: "Payslip_ACME-0001_2026-11.pdf", href: "blob:payslip" }]);
    expect(print).not.toHaveBeenCalled();
    expect(open).not.toHaveBeenCalled();
  });

  it("shows the reason when the PDF cannot be fetched, instead of a print dialog", async () => {
    vi.spyOn(payroll, "downloadMyPayslipPdf").mockRejectedValue(new Error("Payslip is not ready"));
    renderModal();

    await userEvent.click(screen.getByRole("button", { name: /Download/ }));

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(print).not.toHaveBeenCalled();
    expect(clicked).toEqual([]);
  });
});

describe("payslip Print", () => {
  it("prints the server's PDF in a frame of this page and removes the frame afterwards", async () => {
    const get = vi.spyOn(payroll, "downloadMyPayslipPdf").mockResolvedValue(new Blob(["%PDF"]));
    renderModal();

    await userEvent.click(screen.getByRole("button", { name: /Print/ }));

    expect(get).toHaveBeenCalledWith("p1");
    const frame = await vi.waitFor(() => {
      const f = document.querySelector("iframe");
      if (!f) throw new Error("no frame yet");
      return f;
    });
    expect(frame.getAttribute("src")).toBe("blob:payslip");
    const framePrint = vi.fn();
    Object.defineProperty(frame, "contentWindow", {
      value: { focus: vi.fn(), print: framePrint, addEventListener: (_: string, cb: () => void) => framePrint.mockImplementation(cb) },
    });
    fireEvent.load(frame);

    expect(framePrint).toHaveBeenCalledTimes(1);
    expect(document.querySelector("iframe")).toBeNull();
    expect(open).not.toHaveBeenCalled();
    expect(clicked).toEqual([]);
  });
});
