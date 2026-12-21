export type SettingsSurface = "employee" | "manager" | "hr" | "admin";

export const NAV_SETTINGS_KEYS = [
  "nav.company_customisation",
  "nav.personal_customisation",
] as const;

export interface SurfaceMeta {
  id: SettingsSurface;
  label: string;
  description: string;
  path: string;
  /** Box IDs owned exclusively by this surface (S40: each box belongs to exactly one surface). */
  boxes: readonly string[];
}

export const SETTINGS_SURFACES: readonly SurfaceMeta[] = [
  {
    id: "employee",
    label: "My Settings",
    description: "Your profile, password, sign-in security, notifications, and payslip delivery.",
    path: "/settings/my",
    boxes: ["notifications", "chat", "calendar"],
  },
  {
    id: "manager",
    label: "Team Settings",
    description: "Approval delegation while away and team-level defaults.",
    path: "/settings/team",
    boxes: ["approvals", "timesheet", "projects"],
  },
  {
    id: "hr",
    label: "HR Settings",
    description: "People, onboarding, offboarding, attendance, shifts, leave, payroll, performance, and assets.",
    path: "/settings/hr",
    boxes: [
      "people",
      "onboarding",
      "offboarding",
      "attendance",
      "shift",
      "leave",
      "payroll",
      "payroll_documents",
      "performance",
      "assets",
      "documents",
    ],
  },
  {
    id: "admin",
    label: "Admin Settings",
    description: "Company profile, locations, roles and permissions, security policy, data, and support.",
    path: "/settings/admin",
    boxes: ["organization", "security", "data", "support"],
  },
];

export const SURFACE_BY_ID: Record<SettingsSurface, SurfaceMeta> = Object.fromEntries(
  SETTINGS_SURFACES.map((s) => [s.id, s]),
) as Record<SettingsSurface, SurfaceMeta>;

/** Returns the unique surface that owns ``boxId``, or null if unknown. */
export function surfaceForBox(boxId: string): SettingsSurface | null {
  for (const surface of SETTINGS_SURFACES) {
    if (surface.boxes.includes(boxId)) {
      return surface.id;
    }
  }
  return null;
}

/** Filters ``availableBoxes`` to those owned by ``surfaceId``. */
export function boxesForSurface<T extends { id: string }>(
  surfaceId: SettingsSurface,
  availableBoxes: readonly T[],
): T[] {
  const owned = new Set(SURFACE_BY_ID[surfaceId].boxes);
  return availableBoxes.filter((b) => owned.has(b.id));
}
