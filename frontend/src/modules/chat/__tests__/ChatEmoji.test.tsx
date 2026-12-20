import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { Avatar } from "../components/Avatar";
import { Composer } from "../components/Composer";

/** 9A G3/G4: emoji kept whole, and the picker. */

const ROCKET = "\u{1F680}"; // one code point, two UTF-16 units
const THUMB = "\u{1F44D}";
const THUMB_DARK = "\u{1F44D}\u{1F3FF}"; // base + skin-tone modifier

beforeEach(() => {
  localStorage.clear();
});

describe("emoji are kept whole", () => {
  it("an avatar for a name starting with a multi-byte emoji shows that emoji, not half of it", () => {
    render(<Avatar name={`${ROCKET} Launch`} url={null} seed="g1" />);
    const face = screen.getByText(`${ROCKET}L`);
    expect(face.textContent).not.toContain("\uFFFD");
    // No lone surrogate: every UTF-16 high surrogate is followed by its low half.
    expect(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])/.test(face.textContent ?? "")).toBe(false);
  });

  it("an avatar for a name starting with a skin-tone emoji keeps the tone with it", () => {
    render(<Avatar name={`${THUMB_DARK} crew`} url={null} seed="g2" />);
    expect(screen.getByText(`${THUMB_DARK}C`)).toBeInTheDocument();
  });
});

describe("emoji picker", () => {
  function renderComposer() {
    const onSend = vi.fn();
    render(<Composer members={[]} sending={false} onSend={onSend} />);
    return onSend;
  }

  it("inserts the chosen emoji at the caret and sends it unchanged", async () => {
    const onSend = renderComposer();
    const user = userEvent.setup();
    const box = screen.getByRole("textbox", { name: "Message" });
    await user.type(box, "Ship it");
    (box as HTMLTextAreaElement).setSelectionRange(4, 4); // between "Ship" and " it"
    await user.click(screen.getByRole("button", { name: "Insert emoji" }));
    const picker = screen.getByRole("dialog", { name: "Emoji picker" });
    await user.click(within(picker).getByRole("tab", { name: "Work" }));
    await user.click(within(picker).getByRole("button", { name: "rocket launch" }));
    expect(box).toHaveValue(`Ship${ROCKET} it`);
    expect(screen.queryByRole("dialog", { name: "Emoji picker" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("textbox", { name: "Message" }));
    await user.keyboard("{Enter}");
    expect(onSend).toHaveBeenCalledWith(expect.objectContaining({ body: `Ship${ROCKET} it` }));
  });

  it("applies the chosen skin tone to hands and remembers it", async () => {
    renderComposer();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Insert emoji" }));
    let picker = screen.getByRole("dialog", { name: "Emoji picker" });
    await user.selectOptions(within(picker).getByLabelText("Skin tone"), "dark");
    await user.click(within(picker).getByRole("tab", { name: "Gestures" }));
    await user.click(within(picker).getByRole("button", { name: "thumbs up" }));
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue(THUMB_DARK);

    await user.click(screen.getByRole("button", { name: "Insert emoji" }));
    picker = screen.getByRole("dialog", { name: "Emoji picker" });
    expect(within(picker).getByLabelText("Skin tone")).toHaveValue("dark");
    // Emoji with no tone variant are left alone.
    await user.type(within(picker).getByRole("searchbox", { name: "Search emoji" }), "rocket");
    expect(within(picker).getByRole("button", { name: "rocket launch" })).toHaveTextContent(ROCKET);
    expect(within(picker).queryByRole("button", { name: "thumbs up" })).not.toBeInTheDocument();
  });

  it("finds emoji by name and closes on Escape", async () => {
    renderComposer();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Insert emoji" }));
    const picker = screen.getByRole("dialog", { name: "Emoji picker" });
    await user.type(within(picker).getByRole("searchbox", { name: "Search emoji" }), "thumbs");
    expect(within(picker).getByRole("button", { name: "thumbs up" })).toHaveTextContent(THUMB);
    expect(within(picker).getByRole("button", { name: "thumbs down" })).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Emoji picker" })).not.toBeInTheDocument();
  });
});
