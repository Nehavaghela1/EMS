import { SURFACE_BY_ID } from "../engine/surfaces";
import { LinkTile, SurfaceBoxGrid } from "../components/SurfaceBoxGrid";

/** `/settings/my` (S39): the signed-in person's own settings. Everyone has this screen. */
export function MySettingsPage() {
  return (
    <SurfaceBoxGrid
      meta={SURFACE_BY_ID.employee}
      extra={
        <>
          <LinkTile to="/settings/account" icon="👤" title="My account" description="Your profile, password and sign-in security." />
          <LinkTile to="/settings/security" icon="🔐" title="Sign-in security" description="Two-step sign-in and your active sessions." />
        </>
      }
    />
  );
}
