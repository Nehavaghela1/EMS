import { SURFACE_BY_ID } from "../engine/surfaces";
import { SurfaceBoxGrid } from "../components/SurfaceBoxGrid";

/** `/settings/hr` (S39): the people, time, pay and performance boxes HR runs. */
export function HrSettingsPage() {
  return <SurfaceBoxGrid meta={SURFACE_BY_ID.hr} />;
}
