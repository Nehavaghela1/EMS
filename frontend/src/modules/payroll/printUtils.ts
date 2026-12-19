/**
 * Printing a payroll document (package 5, fixes 6–8).
 *
 * Print renders the same PDF the server builds from the company's saved document
 * template, so what is printed is what is downloaded: there is no second, hand-written
 * layout here. The PDF loads in a hidden frame in this page, which is removed once
 * printing ends, so no extra tab is left behind. Download never opens a print dialog.
 */

/** How long a frame may wait for the print dialog to close before it is removed anyway. */
const FRAME_LIFETIME_MS = 60_000;

export function printPdf(blob: Blob): void {
  const url = URL.createObjectURL(blob);
  const frame = document.createElement("iframe");
  frame.setAttribute("aria-hidden", "true");
  frame.title = "Print";
  frame.style.position = "fixed";
  frame.style.width = "0";
  frame.style.height = "0";
  frame.style.border = "0";
  frame.style.right = "0";
  frame.style.bottom = "0";

  let removed = false;
  const remove = () => {
    if (removed) return;
    removed = true;
    frame.remove();
    URL.revokeObjectURL(url);
  };

  frame.onload = () => {
    const win = frame.contentWindow;
    if (!win) {
      remove();
      return;
    }
    win.addEventListener("afterprint", remove);
    win.focus();
    win.print();
    window.setTimeout(remove, FRAME_LIFETIME_MS);
  };
  frame.src = url;
  document.body.appendChild(frame);
}

/** The file name the server gave (Content-Disposition), or `fallback`. */
export function fileNameOf(blob: Blob, fallback: string): string {
  return blob instanceof File && blob.name ? blob.name : fallback;
}
