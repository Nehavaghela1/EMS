import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { PageHeader } from "../../../shared/components/PageHeader";
import { parseApiError } from "../../../shared/api/errors";
import { useAuth } from "../../../app/auth-context";
import { deleteAnnouncement, fetchAnnouncements, type Announcement } from "../api";
import { canGrant } from "../../../app/useCan";

/**
 * Announcements (package 1.10, closes the 3.1 gaps): every post the reader can see. The
 * poster, and HR level, get a delete button; the server checks the same rule.
 */
export function AnnouncementsPage() {
  const { user } = useAuth();
  const [items, setItems] = useState<Announcement[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Left on role: the server lets HR-level roles delete any post by role
  // (platform/service.py, HR_LEVEL_ROLES); no key separates HR from a manager here.
  const isHr = user?.role === "hr_admin" || user?.role === "owner";
  const canPost = canGrant(user, "platform.announcements", "operate", "team");

  useEffect(() => {
    fetchAnnouncements()
      .then(setItems)
      .catch((err) => setError(parseApiError(err).message));
  }, []);

  async function remove(id: string) {
    setError(null);
    try {
      await deleteAnnouncement(id);
      setItems((current) => (current ?? []).filter((a) => a.id !== id));
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }

  return (
    <div className="stack">
      <PageHeader
        title="Announcements"
        action={
          canPost ? (
            <Link className="btn btn-primary" to="/announcements/new">
              Post an announcement
            </Link>
          ) : undefined
        }
      />
      {error && <div className="alert alert-error">{error}</div>}
      {items && items.length === 0 && <p>No announcements.</p>}
      {items?.map((a) => (
        <article key={a.id} className="card stack" aria-label={a.title}>
          <div className="row-between">
            <h3>{a.title}</h3>
            {(isHr || a.created_by === user?.id) && (
              <button type="button" className="btn btn-link text-error" aria-label={`Delete ${a.title}`} onClick={() => void remove(a.id)}>
                Delete
              </button>
            )}
          </div>
          <p style={{ whiteSpace: "pre-wrap" }}>{a.content}</p>
          <span className="text-sm">{new Date(a.created_at).toLocaleString()}</span>
        </article>
      ))}
    </div>
  );
}
