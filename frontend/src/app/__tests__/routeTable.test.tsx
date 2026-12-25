import { describe, it, expect } from "vitest";
import { isValidElement, type ReactElement, type ReactNode } from "react";
import { Navigate, createRoutesFromChildren, type RouteObject } from "react-router-dom";
import { AppRouter } from "../router";
import { ROUTE_ACCESS } from "../routeAccess";

/**
 * Package UI-01 §6: every route the router registers is either opened through the
 * one access table (ROUTE_ACCESS, via <Protected path=...>) or is on the short,
 * reasoned list below. A page that is not in the table would open for anyone signed
 * in, and the user could land on a page that then refuses them.
 */
const NOT_IN_TABLE: Record<string, string> = {
  "/login": "Public: runs before a user has grants.",
  "/register-company": "Public: runs before a user has grants.",
  "/activate/:token": "Public: runs before a user has grants.",
  "/forgot-password": "Public: runs before a user has grants.",
  "/join": "Public: a candidate's pre-joining form; they have no account yet (package 21).",
  "/workspaces/new": "CreateWorkspacePage is out of scope for UI-01 (identity sign-in flow); RequireAuth only.",
  "/": "Redirect to the role's landing page.",
  "/payroll": "Redirect to the first payroll screen the person can open (structure first).",
  "*": "Not-found page.",
};

type Props = { path?: string; children?: ReactNode };

function flatten(routes: RouteObject[]): RouteObject[] {
  return routes.flatMap((r) => [r, ...flatten(r.children ?? [])]);
}

function routes(): RouteObject[] {
  const tree = AppRouter() as ReactElement<Props>;
  return flatten(createRoutesFromChildren(tree.props.children));
}

describe("route table completeness", () => {
  it("walks the real router (sanity: it finds many routes)", () => {
    expect(routes().length).toBeGreaterThan(80);
  });

  it("every registered route is in ROUTE_ACCESS and guarded with its own path, or listed with a reason", () => {
    const table = ROUTE_ACCESS as Record<string, unknown>;
    const problems: string[] = [];
    for (const r of routes()) {
      const path = r.path ?? "";
      const el = r.element;
      if (isValidElement(el) && el.type === Navigate) continue; // redirect, renders no page
      if (path in NOT_IN_TABLE) continue;
      if (!(path in table)) {
        problems.push(`${path}: missing from ROUTE_ACCESS`);
        continue;
      }
      const guardPath = isValidElement(el) ? (el.props as Props).path : undefined;
      if (guardPath !== path) problems.push(`${path}: not wrapped in <Protected path="${path}">`);
    }
    expect(problems).toEqual([]);
  });

  it("the reasoned exceptions are real routes (the list does not rot)", () => {
    const paths = new Set(routes().map((r) => r.path));
    for (const p of Object.keys(NOT_IN_TABLE)) expect(paths.has(p)).toBe(true);
  });
});
