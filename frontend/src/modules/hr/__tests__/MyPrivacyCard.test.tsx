import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AxiosError, type AxiosResponse } from "axios";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as hrApi from "../api";
import type { MyPrivacy, PrivacyFieldChoice } from "../api";
import { MyPrivacyCard } from "../components/MyPrivacyCard";

const LABELS = {
  hidden: "Hidden from everyone",
  hr: "HR and admins only",
  manager: "Their manager and HR",
  department: "Their department",
  location: "Their work location",
  company: "The whole company",
  employee_chooses: "Each employee chooses",
};

function field(over: Partial<PrivacyFieldChoice> & Pick<PrivacyFieldChoice, "field">): PrivacyFieldChoice {
  return {
    choice: null,
    company_rule: "employee_chooses",
    effective: "company",
    options: ["hidden", "hr", "manager", "department", "location", "company"],
    labels: LABELS,
    ...over,
  };
}

function apiError(status: number, message: string): AxiosError {
  const response = { status, data: { error: { code: "error", message } } } as AxiosResponse;
  return new AxiosError(message, "ERR_BAD_RESPONSE", undefined, undefined, response);
}

const PRIVACY: MyPrivacy = {
  fields: [
    field({ field: "birthday" }),
    field({ field: "work_anniversary", company_rule: "hidden", effective: "hidden", options: [] }),
    field({
      field: "mobile_number",
      company_rule: "department",
      effective: "department",
      options: ["hr", "manager", "department"],
    }),
  ],
};

function renderCard() {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MyPrivacyCard />
    </QueryClientProvider>,
  );
}

describe("My privacy: who sees my birthday, anniversary and mobile number", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("offers only the audiences the server allows and says what each means", async () => {
    vi.spyOn(hrApi, "getMyPrivacy").mockResolvedValue(PRIVACY);
    renderCard();
    const mobile = await screen.findByLabelText("Mobile number");
    const offered = Array.from((mobile as HTMLSelectElement).options).map((o) => o.value);
    expect(offered).toEqual(["hr", "manager", "department"]);
    expect(screen.getByText("Your department sees it, with your manager and HR.")).toBeInTheDocument();
    // A field the company fixes is shown, not offered.
    expect(screen.queryByLabelText("Work anniversary")).not.toBeInTheDocument();
    expect(screen.getByText("Only you. Nobody else sees it, HR included.")).toBeInTheDocument();
    expect(screen.getByText("Your company sets this; you cannot change it.")).toBeInTheDocument();
  });

  it("saves my pick for that one field", async () => {
    vi.spyOn(hrApi, "getMyPrivacy").mockResolvedValue(PRIVACY);
    const save = vi.spyOn(hrApi, "updateMyPrivacy").mockResolvedValue({
      fields: [field({ field: "birthday", choice: "manager", effective: "manager" }), ...PRIVACY.fields.slice(1)],
    });
    renderCard();
    await userEvent.selectOptions(await screen.findByLabelText("Birthday"), "manager");
    expect(save).toHaveBeenCalledWith({ birthday: "manager" });
    expect(await screen.findByText("Your manager and HR see it.")).toBeInTheDocument();
  });

  it("shows the server's refusal", async () => {
    vi.spyOn(hrApi, "getMyPrivacy").mockResolvedValue(PRIVACY);
    vi.spyOn(hrApi, "updateMyPrivacy").mockRejectedValue(apiError(422, "Your company does not let you choose this audience."));
    renderCard();
    await userEvent.selectOptions(await screen.findByLabelText("Birthday"), "hidden");
    expect(await screen.findByText("Your company does not let you choose this audience.")).toBeInTheDocument();
  });

  it("says when the choices cannot be loaded", async () => {
    vi.spyOn(hrApi, "getMyPrivacy").mockRejectedValue(apiError(500, "Something went wrong."));
    renderCard();
    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong.");
  });
});
