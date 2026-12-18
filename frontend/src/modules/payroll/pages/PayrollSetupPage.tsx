import { useState, useEffect } from "react";
import { useSearchParams, useNavigate } from "react-router-dom";
import {
  listStructures,
  createStructure,
  getStructure,
  updateStructure,
  deleteStructure,
  assignEmployeeSalary,
  suggestStructures,
  listSupportedRegions,
  getStatutoryConfig,
  updateStatutoryConfig,
  listPtSlabs,
  listTaxSlabs,
  type SalaryStructureListItem,
  type SalaryComponentInput,
  type StructureSuggestion,
  type ComponentRounding,
  type RegionStateItem,
  type StatutoryConfig,
  type PtSlab,
  type TaxSlab,
} from "../api";
import {
  listEmployees,
  listDepartments,
  listGroups,
  listPeopleList,
  type Employee,
} from "../../hr/api";
import { listLocations } from "../../identity/api";
import { useToast } from "../../../app/toast-context";
import { useCan } from "../../../app/useCan";
import { useCanEdit } from "../../../app/useCanEdit";
import { parseApiError } from "../../../shared/api/errors";
import { formatDate } from "../../../shared/utils/date";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { useMoney } from "../../../shared/hooks/useMoney";

const SUPPORTED_COUNTRIES = [
  { code: "IN", name: "India" },
  { code: "US", name: "United States" },
  { code: "AU", name: "Australia" },
  { code: "GB", name: "United Kingdom" },
];

/** WP40: a choice in the structure's "who it is for" lists. */
interface ScopeOption {
  id: string;
  name: string;
}

const ROUNDING_LABELS: Record<ComponentRounding, string> = {
  cent: "To the cent",
  unit_nearest: "To the nearest whole amount",
  unit_up: "Up to the next whole amount",
};

const MATCH_LABELS: Record<string, string> = {
  location: "location",
  department: "department",
  group: "group",
  level: "level",
};

/** The fields the statutory settings screen may change (the server refuses any other). */
const STATUTORY_EDITABLE = [
  "pf_enabled",
  "pf_restrict_to_ceiling",
  "esi_enabled",
  "pt_enabled",
  "pt_state",
  "pt_state_source",
  "pt_exempt_states",
  "lwf_enabled",
  "lwf_employee_amount",
  "lwf_months",
  "tds_enabled",
  "default_tax_regime",
] as const;

export function PayrollSetupPage() {
  const { notify } = useToast();
  const { money, mark } = useMoney();
  // Each control follows its endpoint's guard: structures list (view) and
  // create/edit/delete (configure); salary assign and its suggestions (payroll.salary
  // operate); statutory config read (view) and save (configure).
  const structuresAccess = useCanEdit("payroll.structures", "company");
  const statutoryAccess = useCanEdit("payroll.statutory_config", "company");
  const canAssignSalary = useCan("payroll.salary", "operate", "company");
  /** A configured ceiling in the company's currency, or a dash when it is not set. */
  const formatCeiling = (value: string | null | undefined): string => {
    const n = Number(value);
    if (!value || Number.isNaN(n)) return "—";
    return money(n, "0");
  };
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const initialTab = (searchParams.get("tab") as "structures" | "statutory" | "pt_slabs" | "tax_slabs") || "structures";
  const [chosenTab, setActiveTab] = useState<"structures" | "statutory" | "pt_slabs" | "tax_slabs">(initialTab);
  // A tab whose list the person cannot read is not offered; fall back to one they can.
  const tabAllowed = (t: typeof chosenTab) =>
    t === "structures" ? structuresAccess.canView : t === "statutory" ? statutoryAccess.canView : true;
  const activeTab: typeof chosenTab = tabAllowed(chosenTab)
    ? chosenTab
    : tabAllowed("structures")
      ? "structures"
      : tabAllowed("statutory")
        ? "statutory"
        : "pt_slabs";

  const returnTo = searchParams.get("returnTo");
  const autoOpenNew = searchParams.get("new") === "true";

  useEffect(() => {
    const tabParam = searchParams.get("tab") as any;
    if (tabParam && ["structures", "statutory", "pt_slabs", "tax_slabs"].includes(tabParam)) {
      setActiveTab(tabParam);
    }
  }, [searchParams]);

  // Structures state
  const [structures, setStructures] = useState<SalaryStructureListItem[]>([]);
  const [loadingStructures, setLoadingStructures] = useState(true);
  const [showStructureModal, setShowStructureModal] = useState(autoOpenNew);
  // Set while editing an existing structure; null means the form creates a new one (BUG-046).
  const [editingStructureId, setEditingStructureId] = useState<string | null>(null);
  // The edition this edit started from, sent back on save so a page left open
  // cannot quietly overwrite someone else's newer change.
  const [editingStructureVersion, setEditingStructureVersion] = useState<number | null>(null);
  const [structIsActive, setStructIsActive] = useState(true);
  const [loadingStructure, setLoadingStructure] = useState(false);
  const [structureToDelete, setStructureToDelete] = useState<SalaryStructureListItem | null>(null);
  const [deletingStructure, setDeletingStructure] = useState(false);

  // Form for New Structure
  const [structName, setStructName] = useState("");
  const [structCountry, setStructCountry] = useState("IN");
  const [structLevel, setStructLevel] = useState("");
  // WP40: who the structure is for, and the lists to choose from.
  const [scopeLocations, setScopeLocations] = useState<string[]>([]);
  const [scopeDepartments, setScopeDepartments] = useState<string[]>([]);
  const [scopeGroups, setScopeGroups] = useState<string[]>([]);
  const [restrictToScope, setRestrictToScope] = useState(false);
  const [locationOptions, setLocationOptions] = useState<ScopeOption[]>([]);
  const [departmentOptions, setDepartmentOptions] = useState<ScopeOption[]>([]);
  const [groupOptions, setGroupOptions] = useState<ScopeOption[]>([]);
  const [gradeOptions, setGradeOptions] = useState<{ code: string; name: string }[]>([]);
  const [suggestions, setSuggestions] = useState<StructureSuggestion[] | null>(null);
  const [regions, setRegions] = useState<RegionStateItem[]>([]);
  const [components, setComponents] = useState<SalaryComponentInput[]>([
    {
      code: "BASIC",
      name: "Basic Pay",
      type: "earning",
      calculation_type: "percentage",
      value: "50.00",
      percentage_of: "ctc",
      is_taxable: true,
      is_statutory: true,
      display_order: 1,
    },
    {
      code: "HRA",
      name: "House Rent Allowance",
      type: "earning",
      calculation_type: "percentage",
      value: "50.00",
      percentage_of: "basic",
      is_taxable: true,
      is_statutory: false,
      display_order: 2,
    },
    {
      code: "SPECIAL",
      name: "Special Allowance",
      type: "earning",
      calculation_type: "balance",
      is_taxable: true,
      is_statutory: false,
      display_order: 3,
    },
  ]);

  // Salary Assignment Modal state
  const [showAssignModal, setShowAssignModal] = useState(false);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [selectedEmpId, setSelectedEmpId] = useState("");
  const [selectedStructId, setSelectedStructId] = useState("");
  const [assignCtc, setAssignCtc] = useState("600000.00");
  const [assignHourlyRate, setAssignHourlyRate] = useState("");
  const [assignReason, setAssignReason] = useState("");
  const [assignEffectiveFrom, setAssignEffectiveFrom] = useState(
    new Date().toISOString().split("T")[0]
  );
  const [assigning, setAssigning] = useState(false);

  // Statutory state
  const [statConfig, setStatConfig] = useState<StatutoryConfig | null>(null);
  const [loadingStat, setLoadingStat] = useState(false);
  const [savingStat, setSavingStat] = useState(false);

  // Slabs state
  const [ptSlabs, setPtSlabs] = useState<PtSlab[]>([]);
  const [taxSlabs, setTaxSlabs] = useState<TaxSlab[]>([]);

  useEffect(() => {
    if (structuresAccess.canView) fetchStructures();
    if (canAssignSalary) fetchEmployees();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [structuresAccess.canView, canAssignSalary]);

  useEffect(() => {
    if (activeTab === "statutory") {
      fetchStatutoryConfig();
    } else if (activeTab === "pt_slabs") {
      listPtSlabs("Gujarat").then(setPtSlabs);
    } else if (activeTab === "tax_slabs") {
      listTaxSlabs("IN", "2026-2027", "new").then(setTaxSlabs);
    }
  }, [activeTab]);

  useEffect(() => {
    if (!showStructureModal) return;
    let live = true;
    Promise.allSettled([
      listLocations(),
      listDepartments({ page: 1, limit: 100 }),
      listGroups(),
      listPeopleList("grades"),
    ]).then(([locs, depts, groups, grades]) => {
      if (!live) return;
      if (locs.status === "fulfilled") setLocationOptions(locs.value.map((l) => ({ id: l.id, name: l.name })));
      if (depts.status === "fulfilled") setDepartmentOptions(depts.value.items.map((d) => ({ id: d.id, name: d.name })));
      if (groups.status === "fulfilled") setGroupOptions(groups.value.map((g) => ({ id: g.id, name: g.name })));
      if (grades.status === "fulfilled")
        setGradeOptions(
          grades.value.filter((g) => g.is_active).map((g) => ({ code: g.code ?? g.name, name: g.name })),
        );
    });
    return () => {
      live = false;
    };
  }, [showStructureModal]);

  useEffect(() => {
    setSuggestions(null);
    if (!selectedEmpId) return;
    let live = true;
    suggestStructures(selectedEmpId)
      .then((list) => {
        if (!live) return;
        setSuggestions(list);
        // Pick the best fit when nothing is chosen yet, or the choice is not offered.
        setSelectedStructId((current) =>
          current && list.some((s) => s.id === current) ? current : (list.find((s) => s.fits)?.id ?? ""),
        );
      })
      .catch(() => {
        if (live) setSuggestions(null);
      });
    return () => {
      live = false;
    };
  }, [selectedEmpId]);

  async function fetchStructures() {
    setLoadingStructures(true);
    try {
      const res = await listStructures();
      setStructures(res.items);
    } catch {
      notify("Failed to load salary structures", "error");
    } finally {
      setLoadingStructures(false);
    }
  }

  async function fetchEmployees() {
    try {
      const res = await listEmployees({ page: 1, limit: 100 });
      setEmployees(res.items);
    } catch {
      // ignore
    }
  }

  async function fetchStatutoryConfig() {
    setLoadingStat(true);
    try {
      const data = await getStatutoryConfig();
      setStatConfig(data);
      listSupportedRegions()
        .then(setRegions)
        .catch(() => setRegions([]));
    } catch {
      notify("Failed to load statutory settings", "error");
    } finally {
      setLoadingStat(false);
    }
  }

  function openCreateStructure() {
    setEditingStructureVersion(null);
    setEditingStructureId(null);
    setStructIsActive(true);
    setStructLevel("");
    setScopeLocations([]);
    setScopeDepartments([]);
    setScopeGroups([]);
    setRestrictToScope(false);
    setShowStructureModal(true);
  }

  async function openEditStructure(row: SalaryStructureListItem) {
    setLoadingStructure(true);
    try {
      const full = await getStructure(row.id);
      setEditingStructureId(full.id);
      setEditingStructureVersion(full.version);
      setStructName(full.name);
      setStructCountry(full.country);
      setStructLevel(full.level || "");
      setStructIsActive(full.is_active);
      setScopeLocations(full.location_ids ?? []);
      setScopeDepartments(full.department_ids ?? []);
      setScopeGroups(full.group_ids ?? []);
      setRestrictToScope(full.restrict_to_scope ?? false);
      setComponents(
        full.components.map((c, idx) => ({
          code: c.code,
          name: c.name,
          type: c.type,
          calculation_type: c.calculation_type,
          value: c.value ?? null,
          percentage_of: c.percentage_of ?? null,
          is_taxable: c.is_taxable,
          is_statutory: c.is_statutory,
          display_order: c.display_order ?? idx + 1,
          in_pf_wage: c.in_pf_wage ?? false,
          in_esi_wage: c.in_esi_wage ?? true,
          is_prorated: c.is_prorated ?? true,
          rounding: c.rounding ?? "cent",
          hide_when_zero: c.hide_when_zero ?? false,
          payslip_name: c.payslip_name ?? null,
        }))
      );
      setShowStructureModal(true);
    } catch (err) {
      notify(parseApiError(err).message, "error");
    } finally {
      setLoadingStructure(false);
    }
  }

  async function handleDeleteStructure() {
    if (!structureToDelete) return;
    setDeletingStructure(true);
    try {
      await deleteStructure(structureToDelete.id);
      notify("Salary structure deleted.", "success");
      setStructureToDelete(null);
      fetchStructures();
    } catch (err) {
      // The server refuses with 409 while employees are assigned to it.
      const parsed = parseApiError(err);
      notify(parsed.message, parsed.status === 409 ? "warning" : "error");
    } finally {
      setDeletingStructure(false);
    }
  }

  async function handleCreateStructure(e: React.FormEvent) {
    e.preventDefault();
    if (!structName.trim()) {
      notify("Please enter structure name", "error");
      return;
    }

    // Validate total percentage-based CTC allocation (direct + derived from Basic)
    const basicComp = components.find((c) => c.code === "BASIC");
    const basicVal = basicComp && basicComp.calculation_type === "percentage" && basicComp.percentage_of === "ctc"
      ? Number(basicComp.value) || 0
      : 0;

    let directCtcPercent = 0;
    let basicDerivedCtcPercent = 0;
    for (const c of components) {
      if (c.calculation_type === "percentage") {
        if (c.percentage_of === "ctc") {
          directCtcPercent += Number(c.value) || 0;
        } else if (c.percentage_of === "basic") {
          basicDerivedCtcPercent += ((Number(c.value) || 0) * basicVal) / 100;
        }
      }
    }
    const hasBalance = components.some((c) => c.calculation_type === "balance");
    const totalAllocated = directCtcPercent + basicDerivedCtcPercent;
    
    if (hasBalance) {
      if (totalAllocated > 100) {
        notify(`Total percentage allocation is ${totalAllocated.toFixed(1)}% of CTC, which exceeds 100%. Please adjust percentages.`, "error");
        return;
      }
    } else {
      // Custom structure without an auto-balance component must sum to exactly 100%
      if (Math.abs(totalAllocated - 100) > 0.05) {
        notify(`Total percentage allocation is ${totalAllocated.toFixed(1)}% of CTC. It must equal exactly 100.0% (or include a Special Allowance 'Balance of CTC' component).`, "error");
        return;
      }
    }

    const scope = {
      location_ids: scopeLocations,
      department_ids: scopeDepartments,
      group_ids: scopeGroups,
      restrict_to_scope: restrictToScope,
    };
    try {
      if (editingStructureId) {
        await updateStructure(editingStructureId, {
          name: structName,
          level: structLevel || null,
          is_active: structIsActive,
          components,
          ...scope,
          ...(editingStructureVersion !== null ? { version: editingStructureVersion } : {}),
        });
        notify("Salary structure updated. Issued payslips are unchanged.", "success");
        setShowStructureModal(false);
        setEditingStructureId(null);
        setEditingStructureVersion(null);
        setStructName("");
        fetchStructures();
        return;
      }
      const created = await createStructure({
        name: structName,
        country: structCountry,
        level: structLevel || null,
        components,
        ...scope,
      });
      notify("Salary structure created successfully", "success");
      setShowStructureModal(false);
      setStructName("");
      fetchStructures();

      if (returnTo) {
        navigate(`${returnTo}?structureId=${created.id}`);
      }
    } catch (err: unknown) {
      const parsed = parseApiError(err);
      // A stale edit keeps the modal open with the typing intact, so the
      // person can reload and apply the same change again.
      notify(
        parsed.message || (editingStructureId ? "Failed to update structure" : "Failed to create structure"),
        parsed.status === 409 ? "warning" : "error"
      );
    }
  }

  async function handleAssignSalary(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedEmpId || !selectedStructId) {
      notify("Please select employee and structure", "error");
      return;
    }
    const selectedEmp = employees.find((e) => e.id === selectedEmpId);
    const isHourlyEmp = selectedEmp?.employment_type === "contract" || selectedEmp?.employment_type === "freelancer";

    setAssigning(true);
    try {
      await assignEmployeeSalary(selectedEmpId, {
        structure_id: selectedStructId,
        ctc: assignCtc,
        effective_from: assignEffectiveFrom,
        // Required by the server when the employee already has a salary (a revision).
        revision_reason: assignReason.trim() || undefined,
        hourly_rate: isHourlyEmp && assignHourlyRate.trim() ? assignHourlyRate.trim() : undefined,
      });
      notify("Salary assigned successfully", "success");
      setAssignReason("");
      setAssignHourlyRate("");
      setShowAssignModal(false);
    } catch (err: unknown) {
      const parsed = parseApiError(err);
      notify(parsed.message || "Failed to assign salary", parsed.status === 409 ? "warning" : "error");
    } finally {
      setAssigning(false);
    }
  }

  // WP27: what the company's country has. Missing from an older server: India's set.
  const offered = statConfig?.offered_schemes ?? ["epf", "esi", "income_tax", "lwf", "professional_tax"];
  const has = (scheme: string) => offered.includes(scheme);
  const SWITCH_SCHEME: Record<string, string> = {
    pf_enabled: "epf",
    pf_restrict_to_ceiling: "epf",
    esi_enabled: "esi",
    pt_enabled: "professional_tax",
    pt_state: "professional_tax",
    pt_state_source: "professional_tax",
    pt_exempt_states: "professional_tax",
    lwf_enabled: "lwf",
    lwf_employee_amount: "lwf",
    lwf_months: "lwf",
    tds_enabled: "income_tax",
    default_tax_regime: "income_tax",
  };
  const offersSwitch = (key: string) => has(SWITCH_SCHEME[key]);
  // The presets fill the provident-fund and professional-tax settings: shown only where
  // the country has them (the server says which).
  const offersPresets = has("epf");
  // WP32: the country's own schemes, switched on here by key, labelled by the server.
  const schemeSwitches = statConfig?.scheme_switches ?? {};
  const schemeKeys = Object.keys(schemeSwitches).sort();

  async function handleSaveStatutory(e: React.FormEvent) {
    e.preventDefault();
    if (!statConfig) return;
    setSavingStat(true);
    try {
      // Only what this screen edits: the server forbids read-only fields such as the
      // country, the rates in force or the offered schemes.
      const editable = Object.fromEntries(
        STATUTORY_EDITABLE.filter((key) => offersSwitch(key) && statConfig[key] !== undefined).map((key) => [
          key,
          statConfig[key],
        ]),
      ) as Partial<StatutoryConfig>;
      if (schemeKeys.length > 0) editable.scheme_switches = schemeSwitches;
      // WP44: the registration numbers the country has, and the tax deductor where there is
      // income tax. An empty box clears the number.
      for (const f of statConfig.employer_id_fields ?? []) {
        (editable as Record<string, unknown>)[f.key] = (statConfig as unknown as Record<string, string | null>)[f.key] || null;
      }
      if (has("income_tax")) {
        for (const key of ["tds_circle", "deductor_name", "deductor_designation"] as const) {
          editable[key] = statConfig[key] || null;
        }
      }
      // An empty state means none (by work location the company state is only a fallback).
      if ("pt_state" in editable) {
        (editable as Record<string, unknown>).pt_state = statConfig.pt_state || null;
      }
      const updated = await updateStatutoryConfig(editable as StatutoryConfig);
      setStatConfig(updated);
      notify("Statutory configuration updated successfully", "success");
    } catch (err) {
      notify(parseApiError(err).message || "Failed to update statutory configuration", "error");
    } finally {
      setSavingStat(false);
    }
  }

  function addComponentLine() {
    setComponents([
      ...components,
      {
        code: `COMP_${components.length + 1}`,
        name: "Allowance",
        type: "earning",
        calculation_type: "fixed",
        value: "1000.00",
        is_taxable: true,
        is_statutory: false,
        display_order: components.length + 1,
      },
    ]);
  }

  function removeComponentLine(index: number) {
    setComponents(components.filter((_, i) => i !== index));
  }

  // Dedicated Full-Page View for Creating / Editing Salary Structure (Zoho Payroll standard)
  // Saving a structure (POST/PUT /payroll/structures) needs configure.
  if (showStructureModal && structuresAccess.canConfigure) {
    const basicComp = components.find((c) => c.code === "BASIC");
    const basicVal = basicComp && basicComp.calculation_type === "percentage" && basicComp.percentage_of === "ctc"
      ? Number(basicComp.value) || 0
      : 0;

    let directCtcPercent = 0;
    let basicDerivedCtcPercent = 0;
    let hasBalance = false;

    for (const c of components) {
      if (c.calculation_type === "percentage") {
        if (c.percentage_of === "ctc") {
          directCtcPercent += Number(c.value) || 0;
        } else if (c.percentage_of === "basic") {
          const derived = ((Number(c.value) || 0) * basicVal) / 100;
          basicDerivedCtcPercent += derived;
        }
      } else if (c.calculation_type === "balance") {
        hasBalance = true;
      }
    }

    const totalAllocated = directCtcPercent + basicDerivedCtcPercent;
    const balanceRemaining = Math.max(0, 100 - totalAllocated);

    return (
      <div style={{ background: "#f8fafc", minHeight: "100vh", padding: "1.75rem 2.5rem" }}>
        {/* Top Breadcrumb & Header Bar */}
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1.5rem" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "12px" }}>
            <button
              type="button"
              onClick={() => setShowStructureModal(false)}
              style={{
                background: "#ffffff",
                border: "1px solid #cbd5e1",
                borderRadius: "6px",
                width: "34px",
                height: "34px",
                display: "inline-flex",
                alignItems: "center",
                justifyContent: "center",
                cursor: "pointer",
                color: "#475569",
              }}
              title="Return to Payroll Setup"
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                <polyline points="15 18 9 12 15 6" />
              </svg>
            </button>
            <div>
              <h1 style={{ fontSize: "1.35rem", fontWeight: 700, color: "#0f172a", margin: 0 }}>
                {editingStructureId ? "Edit Salary Structure" : "Create Salary Structure"}
              </h1>
              <p style={{ margin: "2px 0 0", fontSize: "0.82rem", color: "#64748b" }}>
                Define annual CTC allocation, earnings, deductions, and statutory compliance components.
              </p>
            </div>
          </div>

          <div style={{ display: "flex", gap: "10px" }}>
            <button
              type="button"
              className="btn btn-ghost"
              data-esc-back
              onClick={() => {
                setShowStructureModal(false);
                setEditingStructureId(null);
              }}
              style={{ border: "1px solid #cbd5e1", borderRadius: "6px", padding: "7px 16px", background: "#ffffff" }}
            >
              Cancel
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={handleCreateStructure}
              style={{ background: "#2563eb", borderColor: "#2563eb", borderRadius: "6px", padding: "7px 22px", fontWeight: 600 }}
            >
              {editingStructureId ? "Save Changes" : "Save Salary Structure"}
            </button>
          </div>
        </div>

        {/* 2-Column Structured Layout (Form on Left / Allocation Visualizer on Right) */}
        <div style={{ display: "grid", gridTemplateColumns: "1fr 340px", gap: "2rem", alignItems: "start", maxWidth: "1280px" }}>
          {/* Left Column: Form Details & Components */}
          <div style={{ display: "flex", flexDirection: "column", gap: "1.5rem" }}>
            {/* Basic Info Card */}
            <div style={{ background: "#ffffff", borderRadius: "10px", border: "1px solid #e2e8f0", padding: "1.75rem", boxShadow: "0 1px 3px rgba(0, 0, 0, 0.04)" }}>
              <h3 style={{ margin: "0 0 1.25rem 0", fontSize: "1rem", fontWeight: 700, color: "#0f172a", borderBottom: "1px solid #f1f5f9", paddingBottom: "10px" }}>
                Basic Information
              </h3>
              <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr 1fr", gap: "1rem" }}>
                <div>
                  <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", display: "block", marginBottom: "6px" }}>
                    Structure Name <span style={{ color: "#ef4444" }}>*</span>
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. Standard Full-time India Structure"
                    value={structName}
                    onChange={(e) => setStructName(e.target.value)}
                    style={{ padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem", width: "100%" }}
                    required
                  />
                </div>
                <div>
                  <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", display: "block", marginBottom: "6px" }}>
                    Country <span style={{ color: "#ef4444" }}>*</span>
                  </label>
                  <select
                    value={structCountry}
                    onChange={(e) => setStructCountry(e.target.value)}
                    style={{ padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem", width: "100%", background: "#f8fafc" }}
                  >
                    {SUPPORTED_COUNTRIES.map((c) => (
                      <option key={c.code} value={c.code}>
                        {c.name} ({c.code})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", display: "block", marginBottom: "6px" }}>
                    Level (grade)
                  </label>
                  <select
                    aria-label="Level (grade)"
                    value={structLevel}
                    onChange={(e) => setStructLevel(e.target.value)}
                    style={{ padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem", width: "100%", background: "#f8fafc" }}
                  >
                    <option value="">Any level</option>
                    {gradeOptions.map((g) => (
                      <option key={g.code} value={g.code}>
                        {g.name} ({g.code})
                      </option>
                    ))}
                    {structLevel && !gradeOptions.some((g) => g.code === structLevel) && (
                      <option value={structLevel}>{structLevel} (not one of your grades)</option>
                    )}
                  </select>
                </div>
              </div>
            </div>

            {/* WP40: who the structure is for */}
            <div style={{ background: "#ffffff", borderRadius: "10px", border: "1px solid #e2e8f0", padding: "1.75rem", boxShadow: "0 1px 3px rgba(0, 0, 0, 0.04)" }}>
              <h3 style={{ margin: "0 0 0.35rem 0", fontSize: "1rem", fontWeight: 700, color: "#0f172a" }}>Who it is for</h3>
              <p style={{ margin: "0 0 1rem", fontSize: "0.78rem", color: "#64748b" }}>
                Leave a list empty to mean everyone. A person fits when they are in every list you fill in. The salary screen suggests the structures that fit first.
              </p>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: "1rem" }}>
                {(
                  [
                    ["Locations", locationOptions, scopeLocations, setScopeLocations],
                    ["Departments", departmentOptions, scopeDepartments, setScopeDepartments],
                    ["Groups", groupOptions, scopeGroups, setScopeGroups],
                  ] as const
                ).map(([title, options, picked, setPicked]) => (
                  <fieldset key={title} aria-label={title} style={{ border: "1px solid #e2e8f0", borderRadius: "6px", padding: "8px 10px", maxHeight: "160px", overflowY: "auto" }}>
                    <legend style={{ fontSize: "0.78rem", fontWeight: 600, color: "#334155", padding: "0 4px" }}>{title}</legend>
                    {options.length === 0 && <span style={{ fontSize: "0.78rem", color: "#94a3b8" }}>None set up yet</span>}
                    {options.map((o) => (
                      <label key={o.id} style={{ display: "flex", gap: "6px", alignItems: "center", fontSize: "0.82rem" }}>
                        <input
                          type="checkbox"
                          checked={picked.includes(o.id)}
                          onChange={(e) =>
                            setPicked(e.target.checked ? [...picked, o.id] : picked.filter((x) => x !== o.id))
                          }
                        />
                        {o.name}
                      </label>
                    ))}
                  </fieldset>
                ))}
              </div>
              <label style={{ display: "flex", gap: "6px", alignItems: "center", fontSize: "0.84rem", marginTop: "0.9rem" }}>
                <input type="checkbox" checked={restrictToScope} onChange={(e) => setRestrictToScope(e.target.checked)} />
                Only people who fit may be given this structure
              </label>
            </div>

            {/* Components Breakdown Card */}
            <div style={{ background: "#ffffff", borderRadius: "10px", border: "1px solid #e2e8f0", padding: "1.75rem", boxShadow: "0 1px 3px rgba(0, 0, 0, 0.04)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1.25rem", borderBottom: "1px solid #f1f5f9", paddingBottom: "10px" }}>
                <div>
                  <h3 style={{ margin: 0, fontSize: "1rem", fontWeight: 700, color: "#0f172a" }}>
                    Components Breakdown
                  </h3>
                  <p style={{ margin: "2px 0 0", fontSize: "0.78rem", color: "#64748b" }}>
                    Assign percentage or fixed values to calculate monthly salary breakdown from CTC.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={addComponentLine}
                  style={{
                    background: "#eff6ff",
                    color: "#2563eb",
                    border: "1px solid #bfdbfe",
                    borderRadius: "6px",
                    padding: "6px 14px",
                    fontSize: "0.82rem",
                    fontWeight: 600,
                    cursor: "pointer",
                    display: "inline-flex",
                    alignItems: "center",
                    gap: "6px",
                  }}
                >
                  <span>+</span> Add Custom Allowance
                </button>
              </div>

              <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
                {components.map((comp, idx) => (
                  <div
                    key={idx}
                    style={{
                      border: "1px solid #e2e8f0",
                      borderRadius: "8px",
                      padding: "1rem 1.25rem",
                      background: idx < 3 ? "#ffffff" : "#fafafa",
                      transition: "all 0.15s ease",
                    }}
                  >
                    <div style={{ display: "grid", gridTemplateColumns: "100px 1.5fr 1.2fr auto", gap: "12px", alignItems: "center" }}>
                      <div>
                        <label style={{ fontSize: "0.72rem", textTransform: "uppercase", fontWeight: 700, color: "#64748b", display: "block", marginBottom: "4px" }}>
                          Code
                        </label>
                        <input
                          type="text"
                          value={comp.code}
                          disabled={idx < 3}
                          onChange={(e) => {
                            const updated = [...components];
                            updated[idx].code = e.target.value.toUpperCase();
                            setComponents(updated);
                          }}
                          style={{
                            padding: "6px 10px",
                            borderRadius: "6px",
                            border: "1px solid #cbd5e1",
                            fontSize: "0.82rem",
                            background: idx < 3 ? "#f1f5f9" : "#ffffff",
                            fontWeight: 600,
                            fontFamily: "monospace",
                            width: "100%",
                          }}
                        />
                      </div>

                      <div>
                        <label style={{ fontSize: "0.72rem", textTransform: "uppercase", fontWeight: 700, color: "#64748b", display: "block", marginBottom: "4px" }}>
                          Component Name
                        </label>
                        <input
                          type="text"
                          value={comp.name}
                          onChange={(e) => {
                            const updated = [...components];
                            updated[idx].name = e.target.value;
                            setComponents(updated);
                          }}
                          style={{
                            padding: "6px 10px",
                            borderRadius: "6px",
                            border: "1px solid #cbd5e1",
                            fontSize: "0.84rem",
                            fontWeight: 600,
                            width: "100%",
                          }}
                        />
                      </div>

                      <div>
                        <label style={{ fontSize: "0.72rem", textTransform: "uppercase", fontWeight: 700, color: "#64748b", display: "block", marginBottom: "4px" }}>
                          Calculation Method
                        </label>
                        <select
                          value={comp.calculation_type}
                          onChange={(e) => {
                            const updated = [...components];
                            const newType = e.target.value as any;
                            updated[idx].calculation_type = newType;
                            if (newType === "balance") {
                              updated[idx].value = null;
                              updated[idx].percentage_of = null;
                            } else if (newType === "percentage") {
                              // If switching to percentage, default to 50.00% (or 20.00% for custom allowance), never 1000.00
                              const prevNum = Number(updated[idx].value);
                              updated[idx].value = (!prevNum || prevNum > 100) ? (idx === 0 ? "50.00" : "20.00") : String(prevNum);
                              updated[idx].percentage_of = updated[idx].percentage_of || "ctc";
                            } else {
                              // Fixed Rupee
                              const prevNum = Number(updated[idx].value);
                              updated[idx].value = (!prevNum || prevNum <= 100) ? "1000.00" : String(prevNum);
                              updated[idx].percentage_of = null;
                            }
                            setComponents(updated);
                          }}
                          style={{
                            padding: "6px 10px",
                            borderRadius: "6px",
                            border: "1px solid #cbd5e1",
                            fontSize: "0.84rem",
                            width: "100%",
                            background: "#ffffff",
                          }}
                        >
                          <option value="percentage">% Percentage</option>
                          <option value="fixed">Fixed amount ({mark})</option>
                          <option value="balance">Balance of CTC</option>
                        </select>
                      </div>

                      {idx > 2 ? (
                        <div style={{ paddingTop: "18px" }}>
                          <button
                            type="button"
                            onClick={() => removeComponentLine(idx)}
                            style={{
                              background: "#fee2e2",
                              color: "#dc2626",
                              border: "1px solid #fecaca",
                              borderRadius: "6px",
                              padding: "6px 10px",
                              fontSize: "0.78rem",
                              cursor: "pointer",
                              fontWeight: 600,
                            }}
                            title="Remove allowance component"
                          >
                            Remove
                          </button>
                        </div>
                      ) : (
                        <div style={{ width: "32px" }} />
                      )}
                    </div>

                    {/* Method details row */}
                    {comp.calculation_type === "percentage" && (
                      <div
                        style={{
                          marginTop: "10px",
                          display: "grid",
                          gridTemplateColumns: "1fr 1fr",
                          gap: "1rem",
                          background: "#f0f7ff",
                          padding: "8px 12px",
                          borderRadius: "6px",
                          border: "1px solid #dbeafe",
                        }}
                      >
                        <div>
                          <label style={{ fontSize: "0.72rem", fontWeight: 600, color: "#1e40af", display: "block", marginBottom: "4px" }}>
                            Percentage Value (%) *
                          </label>
                          <input
                            type="number"
                            step="0.01"
                            min="0"
                            max="100"
                            value={comp.value || ""}
                            onChange={(e) => {
                              const updated = [...components];
                              updated[idx].value = e.target.value;
                              setComponents(updated);
                            }}
                            placeholder="e.g. 50.00"
                            style={{ padding: "5px 8px", borderRadius: "5px", border: "1px solid #cbd5e1", fontSize: "0.82rem", width: "100%" }}
                            required
                          />
                        </div>
                        <div>
                          <label style={{ fontSize: "0.72rem", fontWeight: 600, color: "#1e40af", display: "block", marginBottom: "4px" }}>
                            Percentage Calculated Of *
                          </label>
                          <select
                            value={comp.percentage_of || "ctc"}
                            onChange={(e) => {
                              const updated = [...components];
                              updated[idx].percentage_of = e.target.value as any;
                              setComponents(updated);
                            }}
                            style={{ padding: "5px 8px", borderRadius: "5px", border: "1px solid #cbd5e1", fontSize: "0.82rem", width: "100%", background: "#ffffff" }}
                          >
                            <option value="ctc">% of Annual CTC</option>
                            <option value="basic">% of Basic Pay</option>
                          </select>
                        </div>
                      </div>
                    )}

                    {comp.calculation_type === "fixed" && (
                      <div style={{ marginTop: "10px", maxWidth: "260px" }}>
                        <label style={{ fontSize: "0.72rem", fontWeight: 600, color: "#334155", display: "block", marginBottom: "4px" }}>
                          Fixed Monthly Amount ({mark}) *
                        </label>
                        <input
                          type="number"
                          step="0.01"
                          min="0"
                          value={comp.value || ""}
                          onChange={(e) => {
                            const updated = [...components];
                            updated[idx].value = e.target.value;
                            setComponents(updated);
                          }}
                          placeholder="e.g. 2000.00"
                          style={{ padding: "6px 10px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.84rem", width: "100%" }}
                          required
                        />
                      </div>
                    )}

                    {comp.calculation_type === "balance" && (
                      <div style={{ marginTop: "8px", fontSize: "0.78rem", color: "#059669", display: "flex", alignItems: "center", gap: "6px" }}>
                        <span>ℹ️</span>
                        <span>Auto-computed residual component: absorbs whatever remains of the CTC so the total sums to exactly 100%.</span>
                      </div>
                    )}

                    {comp.type === "earning" && (
                      <details style={{ marginTop: "10px" }}>
                        <summary style={{ fontSize: "0.78rem", fontWeight: 600, color: "#334155", cursor: "pointer" }}>
                          Payroll settings for {comp.code}
                        </summary>
                        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "8px 16px", marginTop: "8px", fontSize: "0.82rem" }}>
                          {(
                            [
                              ["is_taxable", "Taxable (counts for income tax)", true],
                              ["in_pf_wage", "Counts toward the provident-fund wage", false],
                              ["in_esi_wage", "Counts toward the state-insurance wage", true],
                              ["is_prorated", "Cut for unpaid days", true],
                              ["hide_when_zero", "Hide on the payslip when zero", false],
                            ] as const
                          ).map(([field, label, fallback]) => {
                            const locked = field === "is_prorated" && comp.calculation_type === "balance";
                            return (
                              <label key={field} style={{ display: "flex", gap: "6px", alignItems: "center", color: locked ? "#94a3b8" : undefined }}>
                                <input
                                  type="checkbox"
                                  disabled={locked}
                                  checked={locked ? true : (comp[field] ?? fallback)}
                                  onChange={(e) => {
                                    const updated = [...components];
                                    updated[idx] = { ...updated[idx], [field]: e.target.checked };
                                    setComponents(updated);
                                  }}
                                />
                                {label}
                              </label>
                            );
                          })}
                          <label style={{ display: "flex", flexDirection: "column", gap: "4px" }}>
                            <span>Rounding</span>
                            <select
                              aria-label={`Rounding for ${comp.code}`}
                              disabled={comp.calculation_type === "balance"}
                              value={comp.calculation_type === "balance" ? "cent" : (comp.rounding ?? "cent")}
                              onChange={(e) => {
                                const updated = [...components];
                                updated[idx] = { ...updated[idx], rounding: e.target.value as ComponentRounding };
                                setComponents(updated);
                              }}
                              style={{ padding: "5px 8px", borderRadius: "5px", border: "1px solid #cbd5e1" }}
                            >
                              {(Object.keys(ROUNDING_LABELS) as ComponentRounding[]).map((r) => (
                                <option key={r} value={r}>
                                  {ROUNDING_LABELS[r]}
                                </option>
                              ))}
                            </select>
                          </label>
                          <label style={{ display: "flex", flexDirection: "column", gap: "4px" }}>
                            <span>Name on the payslip</span>
                            <input
                              type="text"
                              aria-label={`Name on the payslip for ${comp.code}`}
                              placeholder={comp.name}
                              value={comp.payslip_name ?? ""}
                              maxLength={100}
                              onChange={(e) => {
                                const updated = [...components];
                                updated[idx] = { ...updated[idx], payslip_name: e.target.value.trim() ? e.target.value : null };
                                setComponents(updated);
                              }}
                              style={{ padding: "5px 8px", borderRadius: "5px", border: "1px solid #cbd5e1" }}
                            />
                          </label>
                        </div>
                        {comp.calculation_type === "balance" && (
                          <p style={{ margin: "6px 0 0", fontSize: "0.75rem", color: "#64748b" }}>
                            The balance always follows unpaid days and is rounded to the cent, because it absorbs the other lines&apos; rounding.
                          </p>
                        )}
                      </details>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Right Column: Sticky Allocation Visualizer & Summary */}
          <div style={{ position: "sticky", top: "1.5rem", display: "flex", flexDirection: "column", gap: "1rem" }}>
            <div style={{ background: "#ffffff", borderRadius: "10px", border: "1px solid #e2e8f0", padding: "1.5rem", boxShadow: "0 1px 3px rgba(0, 0, 0, 0.04)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.75rem" }}>
                <span style={{ fontSize: "0.78rem", textTransform: "uppercase", fontWeight: 700, color: "#64748b" }}>
                  CTC Allocation (100%)
                </span>
                <span style={{ fontSize: "0.82rem", fontWeight: 700, color: totalAllocated > 100 ? "#dc2626" : totalAllocated === 100 ? "#16a34a" : "#2563eb" }}>
                  {totalAllocated.toFixed(1)}% Allocated
                </span>
              </div>

              {/* Progress Bar */}
              <div style={{ height: "10px", borderRadius: "5px", background: "#e2e8f0", display: "flex", overflow: "hidden", marginBottom: "1rem" }}>
                {basicVal > 0 && (
                  <div
                    title={`Basic Pay: ${basicVal}% of CTC`}
                    style={{ width: `${Math.min(100, basicVal)}%`, background: "#2563eb" }}
                  />
                )}
                {basicDerivedCtcPercent > 0 && (
                  <div
                    title={`HRA / Derived: ${basicDerivedCtcPercent.toFixed(1)}% of CTC`}
                    style={{ width: `${Math.min(100 - basicVal, basicDerivedCtcPercent)}%`, background: "#38bdf8" }}
                  />
                )}
                {hasBalance && balanceRemaining > 0 && (
                  <div
                    title={`Special Allowance Balance: ${balanceRemaining.toFixed(1)}% of CTC`}
                    style={{ width: `${balanceRemaining}%`, background: "#10b981" }}
                  />
                )}
              </div>

              {/* Legend */}
              <div style={{ display: "flex", flexDirection: "column", gap: "8px", fontSize: "0.8rem", color: "#334155" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <span style={{ display: "flex", alignItems: "center", gap: "6px" }}>
                    <span style={{ width: "10px", height: "10px", borderRadius: "50%", background: "#2563eb" }} />
                    <span>Basic Pay</span>
                  </span>
                  <span style={{ fontWeight: 600 }}>{basicVal}%</span>
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <span style={{ display: "flex", alignItems: "center", gap: "6px" }}>
                    <span style={{ width: "10px", height: "10px", borderRadius: "50%", background: "#38bdf8" }} />
                    <span>House Rent Allowance (HRA)</span>
                  </span>
                  <span style={{ fontWeight: 600 }}>{basicDerivedCtcPercent.toFixed(1)}%</span>
                </div>
                {hasBalance && (
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <span style={{ display: "flex", alignItems: "center", gap: "6px" }}>
                      <span style={{ width: "10px", height: "10px", borderRadius: "50%", background: "#10b981" }} />
                      <span>Special Allowance (Residual)</span>
                    </span>
                    <span style={{ fontWeight: 600 }}>{balanceRemaining.toFixed(1)}%</span>
                  </div>
                )}
              </div>

              {/* Notice */}
              <div style={{ marginTop: "1.25rem", padding: "10px 12px", borderRadius: "6px", background: "#f8fafc", border: "1px solid #e2e8f0", fontSize: "0.78rem", color: "#64748b", lineHeight: 1.4 }}>
                💡 <strong>Statutory Standard:</strong> Keeping Basic Pay at 40-50% optimizes statutory contributions (EPF & ESI) while ensuring optimal take-home salary.
              </div>
            </div>

            <div style={{ display: "flex", gap: "10px" }}>
              <button
                type="button"
                className="btn btn-primary"
                onClick={handleCreateStructure}
                style={{ width: "100%", background: "#2563eb", borderColor: "#2563eb", borderRadius: "6px", padding: "10px", fontWeight: 600 }}
              >
                Save Salary Structure
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  // MAIN PAYROLL SETUP PAGE
  return (
    <div style={{ background: "#f8fafc", minHeight: "100vh", padding: "1.5rem 2.5rem" }}>
      {/* Page Header */}
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1.5rem" }}>
        <div>
          <h1 style={{ fontSize: "1.35rem", fontWeight: 700, color: "#0f172a", margin: 0 }}>
            Payroll Setup
          </h1>
          <p style={{ margin: "2px 0 0", fontSize: "0.84rem", color: "#64748b" }}>
            Manage salary structures, employee assignments, and statutory configs
          </p>
        </div>
        <div style={{ display: "flex", gap: "10px" }}>
          {canAssignSalary && (
          <button
            type="button"
            className="btn btn-outline"
            onClick={() => setShowAssignModal(true)}
            style={{ background: "#ffffff", border: "1px solid #cbd5e1", borderRadius: "6px", fontWeight: 600, color: "#334155" }}
          >
            Assign Employee Salary
          </button>
          )}
          {structuresAccess.canConfigure && (
          <button
            type="button"
            className="btn btn-primary"
            onClick={openCreateStructure}
            style={{ background: "#2563eb", borderColor: "#2563eb", borderRadius: "6px", fontWeight: 600 }}
          >
            + Create Structure
          </button>
          )}
        </div>
      </div>

      {/* Segmented Top Tabs */}
      <div style={{ display: "flex", gap: "2rem", borderBottom: "1px solid #e2e8f0", marginBottom: "1.5rem" }}>
        {[
          ...(tabAllowed("structures") ? [{ id: "structures", label: "Salary Structures" }] : []),
          ...(tabAllowed("statutory") ? [{ id: "statutory", label: "Statutory Config" }] : []),
          ...(has("professional_tax") ? [{ id: "pt_slabs", label: "PT Slabs" }] : []),
          ...(has("income_tax") ? [{ id: "tax_slabs", label: "Tax Slabs" }] : []),
        ].map((tab) => (
          <button
            key={tab.id}
            type="button"
            className={`tab-btn ${activeTab === tab.id ? "active fw-bold" : ""}`}
            onClick={() => setActiveTab(tab.id as typeof activeTab)}
            style={{
              background: "transparent",
              border: "none",
              padding: "0.75rem 0",
              fontSize: "0.95rem",
              fontWeight: activeTab === tab.id ? 700 : 500,
              color: activeTab === tab.id ? "#2563eb" : "#64748b",
              borderBottom: activeTab === tab.id ? "2.5px solid #2563eb" : "2.5px solid transparent",
              cursor: "pointer",
            }}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Tab 1: Salary Structures */}
      {activeTab === "structures" && (
        <div style={{ background: "#ffffff", borderRadius: "10px", border: "1px solid #e2e8f0", overflow: "hidden", boxShadow: "0 1px 3px rgba(0, 0, 0, 0.04)" }}>
          {loadingStructures ? (
            <div style={{ padding: "2.5rem", textAlign: "center", color: "#64748b" }}>Loading structures…</div>
          ) : structures.length === 0 ? (
            <div style={{ padding: "3rem", textAlign: "center", color: "#94a3b8" }}>
              <div style={{ fontSize: "2rem", marginBottom: "0.5rem" }}>🏢</div>
              <h4>No salary structures defined yet</h4>
              {structuresAccess.canConfigure && (
                <p className="text-muted text-sm">Click "+ Create Structure" to define compensation allocations.</p>
              )}
            </div>
          ) : (
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.85rem" }}>
              <thead>
                <tr style={{ borderBottom: "1px solid #e2e8f0", color: "#64748b", fontSize: "0.72rem", textTransform: "uppercase", letterSpacing: "0.04em", textAlign: "left", background: "#f8fafc" }}>
                  <th style={{ padding: "12px 16px" }}>STRUCTURE NAME</th>
                  <th style={{ padding: "12px 16px" }}>COUNTRY</th>
                  <th style={{ padding: "12px 16px" }}>LEVEL</th>
                  <th style={{ padding: "12px 16px" }}>COMPONENTS</th>
                  <th style={{ padding: "12px 16px" }}>STATUS</th>
                  <th style={{ padding: "12px 16px" }}>LAST CHANGED</th>
                  <th style={{ padding: "12px 16px", textAlign: "right" }}>ACTIONS</th>
                </tr>
              </thead>
              <tbody>
                {structures.map((s) => (
                  <tr key={s.id} style={{ borderBottom: "1px solid #f1f5f9" }}>
                    <td style={{ padding: "14px 16px", fontWeight: 600, color: "#0f172a" }}>{s.name}</td>
                    <td style={{ padding: "14px 16px", color: "#475569" }}>{s.country}</td>
                    <td style={{ padding: "14px 16px", color: "#475569" }}>{s.level || "—"}</td>
                    <td style={{ padding: "14px 16px", color: "#475569" }}>{s.component_count} components</td>
                    <td style={{ padding: "14px 16px" }}>
                      <span
                        style={{
                          background: s.is_active ? "#dcfce7" : "#f1f5f9",
                          color: s.is_active ? "#15803d" : "#64748b",
                          fontSize: "0.75rem",
                          fontWeight: 700,
                          padding: "2px 8px",
                          borderRadius: "4px",
                        }}
                      >
                        {s.is_active ? "Active" : "Inactive"}
                      </span>
                    </td>
                    {/* Who touched this last. Until now that lived only in the
                        audit log, which few people open. */}
                    <td style={{ padding: "14px 16px", color: "#475569" }}>
                      <div>{formatDate(s.updated_at)}</div>
                      <span className="text-xs text-muted">
                        {s.updated_by_email ?? s.created_by_email ?? "before this was recorded"}
                      </span>
                    </td>
                    <td style={{ padding: "14px 16px", textAlign: "right", whiteSpace: "nowrap" }}>
                      {/* BUG-046: the API has had edit and delete all along; the table had no way in. */}
                      {structuresAccess.canConfigure && (<>
                      <button
                        type="button"
                        className="btn btn-sm btn-outline"
                        disabled={loadingStructure}
                        onClick={() => openEditStructure(s)}
                        style={{ marginRight: "8px" }}
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm btn-outline"
                        onClick={() => setStructureToDelete(s)}
                        style={{ color: "#b91c1c", borderColor: "#fecaca" }}
                      >
                        Delete
                      </button>
                      </>)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      <ConfirmDialog
        open={Boolean(structureToDelete)}
        title="Delete salary structure?"
        message={`"${structureToDelete?.name ?? ""}" will be removed. A structure that employees are assigned to cannot be deleted.`}
        confirmLabel="Delete"
        danger
        busy={deletingStructure}
        onConfirm={handleDeleteStructure}
        onCancel={() => setStructureToDelete(null)}
      />

      {/* Tab 2: Statutory Config */}
      {activeTab === "statutory" && (
        <div style={{ background: "#ffffff", borderRadius: "10px", border: "1px solid #e2e8f0", padding: "2rem", maxWidth: "760px", boxShadow: "0 1px 3px rgba(0, 0, 0, 0.04)" }}>
          {loadingStat || !statConfig ? (
            <p>Loading statutory configuration…</p>
          ) : !statutoryAccess.canConfigure ? (
            // PUT /payroll/statutory-config needs configure: a view grant reads the values.
            <dl aria-label="Statutory settings" className="stack gap-2" style={{ margin: 0, fontSize: "0.86rem", color: "#334155" }}>
              {schemeKeys.map((key) => (
                <div key={key} style={{ display: "flex", gap: "8px" }}>
                  <dt style={{ fontWeight: 600 }}>{statConfig.scheme_labels?.[key] ?? key}:</dt>
                  <dd style={{ margin: 0 }}>{schemeSwitches[key] ? "On" : "Off"}</dd>
                </div>
              ))}
              {has("epf") && (<>
                <div style={{ display: "flex", gap: "8px" }}>
                  <dt style={{ fontWeight: 600 }}>EPF:</dt>
                  <dd style={{ margin: 0 }}>{statConfig.pf_enabled ? "On" : "Off"}</dd>
                </div>
                <div style={{ display: "flex", gap: "8px" }}>
                  <dt style={{ fontWeight: 600 }}>Restrict to statutory wage ceiling ({formatCeiling(statConfig.pf_wage_ceiling)}):</dt>
                  <dd style={{ margin: 0 }}>{statConfig.pf_restrict_to_ceiling ? "Yes" : "No"}</dd>
                </div>
              </>)}
              {has("esi") && (
                <div style={{ display: "flex", gap: "8px" }}>
                  <dt style={{ fontWeight: 600 }}>ESI (coverage threshold {formatCeiling(statConfig.esi_wage_ceiling)} gross):</dt>
                  <dd style={{ margin: 0 }}>{statConfig.esi_enabled ? "On" : "Off"}</dd>
                </div>
              )}
              {has("professional_tax") && (<>
                <div style={{ display: "flex", gap: "8px" }}>
                  <dt style={{ fontWeight: 600 }}>Professional tax charged by:</dt>
                  <dd style={{ margin: 0 }}>
                    {statConfig.pt_state_source === "work_location" ? "Each employee's work-location state" : "One state for the whole company"}
                  </dd>
                </div>
                <div style={{ display: "flex", gap: "8px" }}>
                  <dt style={{ fontWeight: 600 }}>PT state:</dt>
                  <dd style={{ margin: 0 }}>{statConfig.pt_state || "—"}</dd>
                </div>
                {statConfig.pt_state_source === "work_location" && (
                  <div style={{ display: "flex", gap: "8px" }}>
                    <dt style={{ fontWeight: 600 }}>States with no professional tax:</dt>
                    <dd style={{ margin: 0 }}>{(statConfig.pt_exempt_states ?? []).join(", ") || "—"}</dd>
                  </div>
                )}
              </>)}
              {has("income_tax") && (
                <div style={{ display: "flex", gap: "8px" }}>
                  <dt style={{ fontWeight: 600 }}>Default tax regime:</dt>
                  <dd style={{ margin: 0 }}>{statConfig.default_tax_regime === "old" ? "Old Regime (with deductions)" : "New Regime (Section 115BAC)"}</dd>
                </div>
              )}
              {(statConfig.employer_id_fields ?? []).map((f) => (
                <div key={f.key} style={{ display: "flex", gap: "8px" }}>
                  <dt style={{ fontWeight: 600 }}>{f.label}:</dt>
                  <dd style={{ margin: 0 }}>{(statConfig as unknown as Record<string, string | null>)[f.key] || "—"}</dd>
                </div>
              ))}
              {has("income_tax") && (<>
                <div style={{ display: "flex", gap: "8px" }}>
                  <dt style={{ fontWeight: 600 }}>TDS circle / AO code:</dt>
                  <dd style={{ margin: 0 }}>{statConfig.tds_circle || "—"}</dd>
                </div>
                <div style={{ display: "flex", gap: "8px" }}>
                  <dt style={{ fontWeight: 600 }}>Tax deductor&apos;s name:</dt>
                  <dd style={{ margin: 0 }}>{statConfig.deductor_name || "—"}</dd>
                </div>
                <div style={{ display: "flex", gap: "8px" }}>
                  <dt style={{ fontWeight: 600 }}>Tax deductor&apos;s designation:</dt>
                  <dd style={{ margin: 0 }}>{statConfig.deductor_designation || "—"}</dd>
                </div>
              </>)}
            </dl>
          ) : (
            <form onSubmit={handleSaveStatutory} className="stack gap-4">
              {!["epf", "esi", "professional_tax", "income_tax"].some(has) && (
                <p role="note" style={{ margin: 0, padding: "12px 16px", background: "#f8fafc", borderRadius: "8px", border: "1px solid #e2e8f0", fontSize: "0.86rem", color: "#334155" }}>
                  Payroll in {statConfig.country_name ?? "your country"} has no provident fund, ESI, professional tax or income tax.
                  {has("eosb") && " End-of-service gratuity is worked out in each leaver's full and final settlement."}
                </p>
              )}
              {schemeKeys.length > 0 && (
                <fieldset style={{ border: "1px solid #e2e8f0", borderRadius: "8px", padding: "12px 16px", margin: 0 }}>
                  <legend style={{ fontSize: "0.95rem", fontWeight: 600, color: "#0f172a", padding: "0 6px" }}>
                    Contributions in {statConfig.country_name ?? "your country"}
                  </legend>
                  {schemeKeys.map((key) => (
                    <label key={key} style={{ display: "flex", alignItems: "center", gap: "8px", fontSize: "0.86rem", cursor: "pointer", padding: "4px 0" }}>
                      <input
                        type="checkbox"
                        checked={Boolean(schemeSwitches[key])}
                        onChange={(e) =>
                          setStatConfig({ ...statConfig, scheme_switches: { ...schemeSwitches, [key]: e.target.checked } })
                        }
                        style={{ accentColor: "#2563eb" }}
                      />
                      <span>Enable {statConfig.scheme_labels?.[key] ?? key}</span>
                    </label>
                  ))}
                  <p style={{ margin: "6px 0 0", fontSize: "0.8rem", color: "#64748b" }}>
                    Rates come from the platform's rate table. A scheme that covers nationals only needs each employee's nationality on their profile.
                  </p>
                </fieldset>
              )}
              {offersPresets && (
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  flexWrap: "wrap",
                  gap: "12px",
                  padding: "12px 16px",
                  background: "#f0fdf4",
                  borderRadius: "8px",
                  border: "1px solid #bbf7d0",
                }}
              >
                <div>
                  <strong style={{ fontSize: "0.95rem", color: "#166534" }}>Auto-Localize Statutory Configuration</strong>
                  <p style={{ margin: "2px 0 0", fontSize: "0.8rem", color: "#15803d" }}>
                    Load the statutory rates (EPF, ESI, PT slabs) currently stored for your registered jurisdiction in the platform rates table.
                  </p>
                </div>
                <button
                  type="button"
                  className="btn btn-sm btn-outline"
                  onClick={() => {
                    setStatConfig({
                      ...statConfig,
                      pf_enabled: true,
                      pf_restrict_to_ceiling: true,
                      esi_enabled: true,
                      pt_state: "Gujarat",
                      default_tax_regime: "new",
                    });
                    notify("Auto-populated regional statutory defaults (India / Gujarat: EPF + ESI + PT)", "success");
                  }}
                  style={{ background: "#ffffff", border: "1px solid #86efac", color: "#166534", fontWeight: 600 }}
                >
                  ⚡ Auto-Populate Regional Slabs
                </button>
              </div>
              )}

              {has("epf") && (<>
              <h3 style={{ margin: "1rem 0 0.5rem", fontSize: "0.98rem", color: "#0f172a" }}>EPF Settings (Employee Provident Fund)</h3>
              <div style={{ display: "flex", gap: "2rem" }}>
                <label style={{ display: "flex", alignItems: "center", gap: "6px", fontSize: "0.85rem", cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={statConfig.pf_enabled}
                    onChange={(e) => setStatConfig({ ...statConfig, pf_enabled: e.target.checked })}
                    style={{ accentColor: "#2563eb" }}
                  />
                  <span>Enable EPF</span>
                </label>
                <label style={{ display: "flex", alignItems: "center", gap: "6px", fontSize: "0.85rem", cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={statConfig.pf_restrict_to_ceiling}
                    onChange={(e) => setStatConfig({ ...statConfig, pf_restrict_to_ceiling: e.target.checked })}
                    style={{ accentColor: "#2563eb" }}
                  />
                  {/* The ceiling and threshold come from the company's own
                      statutory config, never from a number typed in here. */}
                  <span>Restrict to Statutory Wage Ceiling ({formatCeiling(statConfig.pf_wage_ceiling)})</span>
                </label>
              </div>

              </>)}

              {has("esi") && (<>
              <h3 style={{ margin: "1rem 0 0.5rem", fontSize: "0.98rem", color: "#0f172a" }}>ESI Settings (Employee State Insurance)</h3>
              <label style={{ display: "flex", alignItems: "center", gap: "6px", fontSize: "0.85rem", cursor: "pointer" }}>
                <input
                  type="checkbox"
                  checked={statConfig.esi_enabled}
                  onChange={(e) => setStatConfig({ ...statConfig, esi_enabled: e.target.checked })}
                  style={{ accentColor: "#2563eb" }}
                />
                <span>Enable ESI (Coverage threshold {formatCeiling(statConfig.esi_wage_ceiling)} gross)</span>
              </label>

              </>)}

              {(has("professional_tax") || has("income_tax")) && (<>
              <h3 style={{ margin: "1rem 0 0.5rem", fontSize: "0.98rem", color: "#0f172a" }}>Professional Tax & TDS</h3>
              <div className="grid grid-2 gap-4">
                {has("professional_tax") && (() => {
                  const states = regions.find((r) => r.code === statConfig.country)?.states ?? [];
                  const byLocation = statConfig.pt_state_source === "work_location";
                  const exempt = statConfig.pt_exempt_states ?? [];
                  return (
                    <div style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
                      <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", display: "flex", flexDirection: "column", gap: "4px" }}>
                        Charge professional tax by
                        <select
                          value={statConfig.pt_state_source ?? "company"}
                          onChange={(e) =>
                            setStatConfig({ ...statConfig, pt_state_source: e.target.value as "company" | "work_location" })
                          }
                          style={{ padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem", background: "#f8fafc" }}
                        >
                          <option value="company">One state for the whole company</option>
                          <option value="work_location">Each employee&apos;s work-location state</option>
                        </select>
                      </label>
                      <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", display: "flex", flexDirection: "column", gap: "4px" }}>
                        {byLocation ? "Fallback state (for people whose location has no state)" : "PT State"}
                        <select
                          value={statConfig.pt_state ?? ""}
                          onChange={(e) => setStatConfig({ ...statConfig, pt_state: e.target.value })}
                          style={{ padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem", background: "#f8fafc" }}
                        >
                          <option value="">{byLocation ? "No fallback" : "-- Choose a state --"}</option>
                          {statConfig.pt_state && !states.includes(statConfig.pt_state) && (
                            <option value={statConfig.pt_state}>{statConfig.pt_state}</option>
                          )}
                          {states.map((st) => (
                            <option key={st} value={st}>
                              {st}
                            </option>
                          ))}
                        </select>
                      </label>
                      {byLocation && (
                        <fieldset aria-label="States with no professional tax" style={{ border: "1px solid #e2e8f0", borderRadius: "6px", padding: "8px 10px", maxHeight: "180px", overflowY: "auto" }}>
                          <legend style={{ fontSize: "0.78rem", fontWeight: 600, color: "#334155", padding: "0 4px" }}>
                            States with no professional tax
                          </legend>
                          <p style={{ margin: "0 0 6px", fontSize: "0.75rem", color: "#64748b" }}>
                            People working in a ticked state pay none. A state that is neither ticked nor has rates on file stops the payroll run, so nobody is left out by mistake.
                          </p>
                          {states.map((st) => (
                            <label key={st} style={{ display: "flex", gap: "6px", alignItems: "center", fontSize: "0.82rem" }}>
                              <input
                                type="checkbox"
                                checked={exempt.includes(st)}
                                onChange={(e) =>
                                  setStatConfig({
                                    ...statConfig,
                                    pt_exempt_states: e.target.checked ? [...exempt, st] : exempt.filter((x) => x !== st),
                                  })
                                }
                              />
                              {st}
                            </label>
                          ))}
                        </fieldset>
                      )}
                    </div>
                  );
                })()}
                {has("income_tax") && (
                <div>
                  <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", display: "block", marginBottom: "4px" }}>
                    Default Tax Regime
                  </label>
                  <select
                    value={statConfig.default_tax_regime}
                    onChange={(e) => setStatConfig({ ...statConfig, default_tax_regime: e.target.value })}
                    style={{ padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem", width: "100%", background: "#f8fafc" }}
                  >
                    <option value="new">New Regime (Section 115BAC)</option>
                    <option value="old">Old Regime (with deductions)</option>
                  </select>
                </div>
                )}
              </div>
              </>)}

              {((statConfig.employer_id_fields ?? []).length > 0 || has("income_tax")) && (
                <fieldset style={{ border: "1px solid #e2e8f0", borderRadius: "8px", padding: "12px 16px", margin: "1rem 0 0" }}>
                  <legend style={{ fontSize: "0.95rem", fontWeight: 600, color: "#0f172a", padding: "0 6px" }}>
                    Registration numbers
                  </legend>
                  <p style={{ margin: "0 0 10px", fontSize: "0.8rem", color: "#64748b" }}>
                    Printed on statutory filings and tax certificates. Leave a box empty if the company is not registered.
                  </p>
                  <div className="grid grid-2 gap-4">
                    {(statConfig.employer_id_fields ?? []).map((f) => (
                      <label key={f.key} style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", display: "flex", flexDirection: "column", gap: "4px" }}>
                        {f.label}
                        <input
                          type="text"
                          value={(statConfig as unknown as Record<string, string | null>)[f.key] ?? ""}
                          onChange={(e) => setStatConfig({ ...statConfig, [f.key]: e.target.value.toUpperCase() })}
                          title={f.hint}
                          autoComplete="off"
                          style={{ padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem", background: "#f8fafc", textTransform: "uppercase" }}
                        />
                      </label>
                    ))}
                    {has("income_tax") && (
                      <>
                        <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", display: "flex", flexDirection: "column", gap: "4px" }}>
                          TDS circle / AO code
                          <input
                            type="text"
                            maxLength={100}
                            value={statConfig.tds_circle ?? ""}
                            onChange={(e) => setStatConfig({ ...statConfig, tds_circle: e.target.value })}
                            style={{ padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem", background: "#f8fafc" }}
                          />
                        </label>
                        <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", display: "flex", flexDirection: "column", gap: "4px" }}>
                          Tax deductor&apos;s name
                          <input
                            type="text"
                            maxLength={100}
                            value={statConfig.deductor_name ?? ""}
                            onChange={(e) => setStatConfig({ ...statConfig, deductor_name: e.target.value })}
                            style={{ padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem", background: "#f8fafc" }}
                          />
                        </label>
                        <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", display: "flex", flexDirection: "column", gap: "4px" }}>
                          Tax deductor&apos;s designation
                          <input
                            type="text"
                            maxLength={100}
                            value={statConfig.deductor_designation ?? ""}
                            onChange={(e) => setStatConfig({ ...statConfig, deductor_designation: e.target.value })}
                            style={{ padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem", background: "#f8fafc" }}
                          />
                        </label>
                      </>
                    )}
                  </div>
                </fieldset>
              )}

              <div style={{ marginTop: "1rem" }}>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={savingStat}
                  style={{ background: "#2563eb", borderColor: "#2563eb", borderRadius: "6px", padding: "8px 24px", fontWeight: 600 }}
                >
                  {savingStat ? "Saving…" : "Save Statutory Config"}
                </button>
              </div>
            </form>
          )}
        </div>
      )}

      {/* Tab 3: PT Slabs */}
      {activeTab === "pt_slabs" && (
        <div style={{ background: "#ffffff", borderRadius: "10px", border: "1px solid #e2e8f0", overflow: "hidden", boxShadow: "0 1px 3px rgba(0, 0, 0, 0.04)" }}>
          <div style={{ padding: "1.25rem 1.5rem", borderBottom: "1px solid #f1f5f9" }}>
            <h3 style={{ margin: 0, fontSize: "1rem", fontWeight: 700, color: "#0f172a" }}>Professional Tax Slabs (Gujarat)</h3>
            <p style={{ margin: "2px 0 0", fontSize: "0.78rem", color: "#64748b" }}>Applicable state statutory tax schedules.</p>
          </div>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.85rem" }}>
            <thead>
              <tr style={{ borderBottom: "1px solid #e2e8f0", color: "#64748b", fontSize: "0.72rem", textTransform: "uppercase", letterSpacing: "0.04em", textAlign: "left", background: "#f8fafc" }}>
                <th style={{ padding: "12px 16px" }}>MONTHLY INCOME RANGE</th>
                <th style={{ padding: "12px 16px" }}>MONTHLY TAX ({mark})</th>
                <th style={{ padding: "12px 16px" }}>REMARKS</th>
              </tr>
            </thead>
            <tbody>
              {ptSlabs.map((s) => (
                <tr key={s.id} style={{ borderBottom: "1px solid #f1f5f9" }}>
                  <td style={{ padding: "14px 16px", color: "#0f172a", fontWeight: 600 }}>
                    {money(s.income_min, "auto")} {s.income_max ? `- ${money(s.income_max, "auto")}` : "and above"}
                  </td>
                  <td style={{ padding: "14px 16px", fontWeight: 700, color: "#2563eb" }}>{money(s.monthly_amount)}</td>
                  <td style={{ padding: "14px 16px", color: "#64748b" }}>{s.source_note || "Standard Gujarat PT Schedule"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Tab 4: Tax Slabs */}
      {activeTab === "tax_slabs" && (
        <div style={{ background: "#ffffff", borderRadius: "10px", border: "1px solid #e2e8f0", overflow: "hidden", boxShadow: "0 1px 3px rgba(0, 0, 0, 0.04)" }}>
          <div style={{ padding: "1.25rem 1.5rem", borderBottom: "1px solid #f1f5f9" }}>
            <h3 style={{ margin: 0, fontSize: "1rem", fontWeight: 700, color: "#0f172a" }}>Income Tax Slabs (FY 2026-27 / New Regime 115BAC)</h3>
            <p style={{ margin: "2px 0 0", fontSize: "0.78rem", color: "#64748b" }}>Source: Income Tax Portal FY 2026-27 (Confirmed unchanged from Budget 2026).</p>
          </div>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.85rem" }}>
            <thead>
              <tr style={{ borderBottom: "1px solid #e2e8f0", color: "#64748b", fontSize: "0.72rem", textTransform: "uppercase", letterSpacing: "0.04em", textAlign: "left", background: "#f8fafc" }}>
                <th style={{ padding: "12px 16px" }}>INCOME SLAB</th>
                <th style={{ padding: "12px 16px" }}>TAX RATE</th>
                <th style={{ padding: "12px 16px" }}>CESS</th>
                <th style={{ padding: "12px 16px" }}>CITATION</th>
              </tr>
            </thead>
            <tbody>
              {taxSlabs.map((s) => (
                <tr key={s.id} style={{ borderBottom: "1px solid #f1f5f9" }}>
                  <td style={{ padding: "14px 16px", fontWeight: 600, color: "#0f172a" }}>
                    {money(s.min_income, "auto")} {s.max_income ? `- ${money(s.max_income, "auto")}` : "and above"}
                  </td>
                  <td style={{ padding: "14px 16px", fontWeight: 700, color: "#0f172a" }}>{s.rate_percent}%</td>
                  <td style={{ padding: "14px 16px", color: "#475569" }}>{s.cess_percent}%</td>
                  <td style={{ padding: "14px 16px", color: "#64748b", fontSize: "0.78rem" }}>{s.source_note || "IT Portal"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Polished Assign Salary Modal */}
      {showAssignModal && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            background: "rgba(15, 23, 42, 0.6)",
            backdropFilter: "blur(4px)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            zIndex: 1000,
            padding: "1rem",
          }}
          onClick={() => setShowAssignModal(false)}
        >
          <div
            style={{
              width: "100%",
              maxWidth: 500,
              background: "#ffffff",
              padding: "2rem",
              borderRadius: "12px",
              boxShadow: "0 20px 25px -5px rgba(0, 0, 0, 0.1), 0 10px 10px -5px rgba(0, 0, 0, 0.04)",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1.25rem", borderBottom: "1px solid #f1f5f9", paddingBottom: "10px" }}>
              <h3 style={{ margin: 0, fontSize: "1.1rem", fontWeight: 700, color: "#0f172a" }}>
                Assign Salary Structure
              </h3>
              <button
                type="button"
                onClick={() => setShowAssignModal(false)}
                style={{ background: "transparent", border: "none", color: "#64748b", cursor: "pointer" }}
              >
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
              </button>
            </div>

            <form onSubmit={handleAssignSalary} style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
              <div>
                <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", display: "block", marginBottom: "4px" }}>
                  Employee <span style={{ color: "#ef4444" }}>*</span>
                </label>
                <select
                  value={selectedEmpId}
                  onChange={(e) => setSelectedEmpId(e.target.value)}
                  style={{ width: "100%", padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem", background: "#f8fafc" }}
                  required
                >
                  <option value="">-- Choose Employee --</option>
                  {employees.map((emp) => (
                    <option key={emp.id} value={emp.id}>
                      {emp.first_name} {emp.last_name || ""} ({emp.employee_code})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", display: "block", marginBottom: "4px" }}>
                  Salary Structure <span style={{ color: "#ef4444" }}>*</span>
                </label>
                <select
                  value={selectedStructId}
                  onChange={(e) => setSelectedStructId(e.target.value)}
                  style={{ width: "100%", padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem", background: "#f8fafc" }}
                  required
                >
                  <option value="">-- Choose Structure --</option>
                  {suggestions
                    ? suggestions.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.name}
                          {s.fits
                            ? s.matched_on.length
                              ? ` — fits (${s.matched_on.map((m) => MATCH_LABELS[m] ?? m).join(", ")})`
                              : " — for everyone"
                            : " — not set for this person"}
                        </option>
                      ))
                    : structures.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.name} ({s.component_count} components)
                        </option>
                      ))}
                </select>
                {suggestions && (
                  <p style={{ margin: "4px 0 0", fontSize: "0.75rem", color: "#64748b" }}>
                    Structures that fit this person come first. Structures limited to other people are not offered.
                  </p>
                )}
              </div>

              {(() => {
                const selectedEmp = employees.find((e) => e.id === selectedEmpId);
                const isHourlyEmp = selectedEmp?.employment_type === "contract" || selectedEmp?.employment_type === "freelancer";
                return (
                  <div style={{ display: "grid", gridTemplateColumns: isHourlyEmp ? "1fr 1fr 1fr" : "1fr 1fr", gap: "12px" }}>
                    <div>
                      <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", display: "block", marginBottom: "4px" }}>
                        Annual CTC ({mark}) <span style={{ color: "#ef4444" }}>*</span>
                      </label>
                      <input
                        type="number"
                        step="0.01"
                        min="0"
                        placeholder="e.g. 1200000"
                        value={assignCtc}
                        onChange={(e) => setAssignCtc(e.target.value)}
                        style={{ width: "100%", padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem" }}
                        required
                      />
                    </div>
                    {isHourlyEmp && (
                      <div>
                        <label htmlFor="assign-hourly-rate" style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", display: "block", marginBottom: "4px" }}>
                          Hourly Rate ({mark}/hr)
                        </label>
                        <input
                          id="assign-hourly-rate"
                          type="number"
                          step="0.01"
                          min="0"
                          placeholder="e.g. 500.00"
                          value={assignHourlyRate}
                          onChange={(e) => setAssignHourlyRate(e.target.value)}
                          style={{ width: "100%", padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem" }}
                        />
                      </div>
                    )}
                    <div>
                      <label style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", display: "block", marginBottom: "4px" }}>
                        Effective From <span style={{ color: "#ef4444" }}>*</span>
                      </label>
                      <input
                        type="date"
                        value={assignEffectiveFrom}
                        onChange={(e) => setAssignEffectiveFrom(e.target.value)}
                        style={{ width: "100%", padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem" }}
                        required
                      />
                    </div>
                  </div>
                );
              })()}
              <div style={{ marginTop: "12px" }}>
                <label
                  htmlFor="assign-revision-reason"
                  style={{ fontSize: "0.82rem", fontWeight: 600, color: "#334155", display: "block", marginBottom: "4px" }}
                >
                  Reason for revision (needed if the employee already has a salary)
                </label>
                <input
                  id="assign-revision-reason"
                  type="text"
                  maxLength={500}
                  value={assignReason}
                  onChange={(e) => setAssignReason(e.target.value)}
                  placeholder="e.g. Annual increment"
                  style={{ width: "100%", padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", fontSize: "0.86rem" }}
                />
              </div>

              <div style={{ display: "flex", justifyContent: "flex-end", gap: "8px", marginTop: "1.25rem", paddingTop: "1rem", borderTop: "1px solid #f1f5f9" }}>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => setShowAssignModal(false)}
                  style={{ border: "1px solid #cbd5e1", borderRadius: "6px" }}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="btn btn-primary btn-sm"
                  disabled={assigning}
                  style={{ background: "#2563eb", borderColor: "#2563eb", borderRadius: "6px", padding: "6px 16px" }}
                >
                  {assigning ? "Saving…" : "Save"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
