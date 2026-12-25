import { useAuth } from "../../../app/auth-context";
import { canOpen } from "../../../app/routeAccess";
import { SURFACE_BY_ID } from "../engine/surfaces";
import { LinkTile, SurfaceBoxGrid } from "../components/SurfaceBoxGrid";

/** `/settings/admin` (S39): company profile, security, data and support. A tile for a
 * screen outside the settings engine is drawn only when that screen opens for this person. */
export function AdminSettingsPage() {
  const { user } = useAuth();
  const tiles = [
    canOpen(user, "/settings/permissions") && (
      <LinkTile key="perm" to="/settings/permissions" icon="🔐" title="Roles and permissions" description="Who may see and change what." />
    ),
    canOpen(user, "/settings/audit-log") && (
      <LinkTile key="audit" to="/settings/audit-log" icon="📜" title="Audit log" description="Every change, who made it and when." />
    ),
  ].filter(Boolean);
  return <SurfaceBoxGrid meta={SURFACE_BY_ID.admin} extra={tiles.length > 0 ? <>{tiles}</> : undefined} />;
}
