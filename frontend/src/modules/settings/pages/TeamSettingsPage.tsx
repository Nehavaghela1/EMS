import { SURFACE_BY_ID } from "../engine/surfaces";
import { SurfaceBoxGrid } from "../components/SurfaceBoxGrid";

/** `/settings/team` (S39): what a manager sets for their team — approvals, timesheets, projects. */
export function TeamSettingsPage() {
  return <SurfaceBoxGrid meta={SURFACE_BY_ID.manager} />;
}
