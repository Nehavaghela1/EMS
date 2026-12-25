import { NavLink } from "react-router-dom";
import { useAuth } from "../../../app/auth-context";
import { canOpen } from "../../../app/routeAccess";
import { grantScope } from "../../../app/useCan";

/**
 * Package 21 (O1, O2): onboarding lives inside the Employees area as one item, and its
 * four pages get their own sub-navigation: Candidates · Invites · Templates · Tasks.
 * A page shows only when it opens for the person (ROUTE_ACCESS, Rule 14): a manager
 * sees "Joining my team" (their team's candidates) and their team's tasks only.
 */
export function OnboardingNav() {
  const { user } = useAuth();
  const team = grantScope(user, "hr.onboarding", "view") !== "company";
  const items = [
    { to: "/employees/onboarding", label: team ? "Joining my team" : "Candidates", end: true },
    { to: "/employees/onboarding/invites", label: "Invites", end: false },
    { to: "/employees/onboarding/templates", label: "Templates", end: false },
    { to: "/employees/onboarding/tasks", label: "Tasks", end: false },
  ].filter((i) => canOpen(user, i.to));
  if (items.length < 2) return null;
  return (
    <nav aria-label="Onboarding" className="flex flex-wrap gap-1 border-b border-border mb-4">
      {items.map((i) => (
        <NavLink
          key={i.to}
          to={i.to}
          end={i.end}
          className={({ isActive }) =>
            `px-3 py-2 text-label no-underline border-b-2 ${
              isActive ? "border-accent text-accent font-semibold" : "border-transparent text-text-secondary"
            }`
          }
        >
          {i.label}
        </NavLink>
      ))}
    </nav>
  );
}
