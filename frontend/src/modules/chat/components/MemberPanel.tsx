import { Avatar } from "./Avatar";
import type { ChatPerson } from "../api";

/** Right column: who is in the conversation. */
export function MemberPanel({ members, myId }: { members: ChatPerson[]; myId: string | null }) {
  return (
    <aside aria-label="Members" className="hidden w-60 shrink-0 flex-col border-l border-border bg-surface lg:flex">
      <h2 className="m-0 border-b border-border px-4 py-3 text-label font-semibold text-text-secondary">
        Members · {members.length}
      </h2>
      <ul className="m-0 list-none overflow-y-auto p-2">
        {members.map((m) => (
          <li key={m.employee_id} className="flex items-center gap-2 rounded-control px-2 py-1.5 text-body">
            <Avatar name={m.name} url={m.avatar_url} seed={m.employee_id} size="sm" />
            <span className="truncate">{m.name}</span>
            {m.employee_id === myId && <span className="text-caption text-text-muted">(you)</span>}
          </li>
        ))}
      </ul>
    </aside>
  );
}
