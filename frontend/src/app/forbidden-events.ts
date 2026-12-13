/** C4: the one place every 403 is announced. Kept apart from api-client so the
 * app shell can listen without importing the HTTP client (and tests that mock the
 * client still get a working notifier). */
export const FORBIDDEN_MESSAGE = "You do not have access to this";

let onForbidden: (() => void) | null = null;

/** Set once by the toast provider: told of every 403, so even a screen that
 * swallows its errors shows the access message. */
export function setOnForbidden(handler: (() => void) | null): void {
  onForbidden = handler;
}

export function notifyForbidden(): void {
  onForbidden?.();
}
