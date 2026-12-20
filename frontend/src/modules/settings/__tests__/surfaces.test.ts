import { describe, expect, it } from "vitest";
import { BOX_ICONS } from "../engine/boxes";
import { SETTINGS_SURFACES, boxesForSurface, surfaceForBox } from "../engine/surfaces";

describe("settings surfaces (S39, S40)", () => {
  it("assigns every box in BOX_ICONS to exactly one surface (S40)", () => {
    const seen = new Map<string, string>();
    for (const surface of SETTINGS_SURFACES) {
      for (const box of surface.boxes) {
        expect(seen.has(box), `Duplicate box ${box} on ${surface.id} and ${seen.get(box)}`).toBe(
          false,
        );
        seen.set(box, surface.id);
      }
    }
    for (const boxId of Object.keys(BOX_ICONS)) {
      expect(seen.has(boxId), `Box ${boxId} is not assigned to any surface`).toBe(true);
    }
    expect(seen.size).toBe(Object.keys(BOX_ICONS).length);
  });

  it("filters boxes per surface cleanly", () => {
    const allBoxes = Object.keys(BOX_ICONS).map((id) => ({ id }));
    const hrBoxes = boxesForSurface("hr", allBoxes);
    expect(hrBoxes.some((b) => b.id === "payroll")).toBe(true);
    expect(hrBoxes.some((b) => b.id === "organization")).toBe(false);
    expect(surfaceForBox("organization")).toBe("admin");
    expect(surfaceForBox("approvals")).toBe("manager");
  });
});
