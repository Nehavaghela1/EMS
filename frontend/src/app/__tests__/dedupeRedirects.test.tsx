import { describe, it, expect } from "vitest";
import { isValidElement, type ReactElement, type ReactNode } from "react";
import { Navigate, createRoutesFromChildren, type RouteObject } from "react-router-dom";
import { AppRouter } from "../router";

/**
 * Dedupe branch: a path that served a duplicate screen keeps resolving, as a redirect to
 * the screen that replaced it. Read from the real router.
 */
type Props = { path?: string; to?: string; replace?: boolean; children?: ReactNode };

function flatten(routes: RouteObject[]): RouteObject[] {
  return routes.flatMap((r) => [r, ...flatten(r.children ?? [])]);
}

function route(path: string): RouteObject | undefined {
  const tree = AppRouter() as ReactElement<Props>;
  return flatten(createRoutesFromChildren(tree.props.children)).find((r) => r.path === path);
}

describe("dedupe redirects", () => {
  it.each([
    ["/performance/review", "/performance/reviews"],
    // Left as they were (already redirects before this branch).
    ["/payroll/runs", "/payroll/run"],
    ["/payroll/payment-information", "/payroll/payslip"],
  ])("%s redirects to %s with replace", (from, to) => {
    const el = route(from)?.element;
    expect(isValidElement(el) && el.type === Navigate).toBe(true);
    const props = (el as ReactElement<Props>).props;
    expect(props.to).toBe(to);
    expect(props.replace).toBe(true);
  });

  it("the screens that were kept are still real routes", () => {
    for (const p of ["/performance", "/performance/reviews", "/performance/review/:employeeId", "/performance/appraisal-cycles", "/performance/appraisal-cycles/:id", "/payroll/run"]) {
      const el = route(p)?.element;
      expect(el, p).toBeTruthy();
      expect(isValidElement(el) && el.type === Navigate, p).toBe(false);
    }
  });
});
