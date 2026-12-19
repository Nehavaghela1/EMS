import { useEffect, useState } from "react";
import { API_BASE_URL } from "../../../app/api-client";
import { getAttachmentLink, type ChatAttachment } from "../api";

/** The signed download path is relative to the API host. */
function absolute(url: string): string {
  try {
    return new URL(url, new URL(API_BASE_URL, window.location.origin)).toString();
  } catch {
    return url;
  }
}

function sizeText(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/**
 * One attachment inside a message. An image is shown as a thumbnail; anything else as a
 * file chip. Each asks the chat link route for a short-lived signed URL (thread members
 * only); the stored file name is random and never appears in the page.
 */
export function AttachmentPreview({ attachment }: { attachment: ChatAttachment }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const isImage = attachment.mime_type.startsWith("image/");

  useEffect(() => {
    let live = true;
    getAttachmentLink(attachment.file_url)
      .then((u) => live && setUrl(absolute(u)))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [attachment.file_url]);

  if (isImage && url) {
    return (
      <a href={url} target="_blank" rel="noreferrer" className="block w-fit">
        <img
          src={url}
          alt={attachment.file_name}
          className="max-h-48 max-w-64 rounded-card border border-border object-cover"
        />
      </a>
    );
  }
  return (
    <a
      href={url ?? undefined}
      target="_blank"
      rel="noreferrer"
      aria-disabled={!url}
      className="inline-flex items-center gap-2 rounded-control border border-border bg-surface-subtle px-3 py-2 text-label text-text-primary w-fit"
    >
      <span aria-hidden="true">📎</span>
      <span className="font-medium">{attachment.file_name}</span>
      <span className="text-caption text-text-muted">
        {failed ? "unavailable" : sizeText(attachment.size_bytes)}
      </span>
    </a>
  );
}
