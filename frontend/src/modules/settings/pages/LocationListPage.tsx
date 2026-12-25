import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  deactivateLocation,
  listLocations,
  reactivateLocation,
  setHeadOffice,
  type CompanyLocation,
} from "../../identity/api";
import { PageHeader } from "../../../shared/components/PageHeader";
import { parseApiError } from "../../../shared/api/errors";
import { useCan } from "../../../app/useCan";
import { DataTable, type DataTableColumn } from "../../../shared/ui/DataTable";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";

/**
 * Work locations. 1.10 adds edit, set as head office, and deactivate / reactivate. The
 * head office cannot be deactivated (choose another head office first), so it has no
 * deactivate button; the server refuses it either way. Every change needs configure on
 * company.locations at company scope; without it the list is read-only.
 */
export function LocationListPage() {
  const canConfigure = useCan("company.locations", "configure", "company");
  const [locations, setLocations] = useState<CompanyLocation[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    try {
      setLocations(await listLocations());
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setIsLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await load();
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }

  const columns: DataTableColumn<CompanyLocation>[] = [
    { key: "name", header: "Name", render: (loc) => <p className="font-medium text-slate-900">{loc.name}</p> },
    {
      key: "code",
      header: "Code",
      render: (loc) => (
        <span className="inline-flex px-2 py-1 bg-slate-100 text-slate-700 text-xs font-medium rounded-md">{loc.code}</span>
      ),
    },
    {
      key: "address",
      header: "Address",
      render: (loc) => (
        <>
          <p className="text-slate-600">
            {[loc.address_line1, loc.city, loc.state].filter(Boolean).join(", ") || "No address provided"}
          </p>
          <p className="text-slate-400 text-xs mt-0.5">{loc.country}</p>
        </>
      ),
    },
    {
      key: "is_primary",
      header: "Primary",
      render: (loc) =>
        loc.is_primary ? (
          <span className="inline-flex px-2.5 py-1 bg-indigo-50 text-indigo-700 text-xs font-medium rounded-full border border-indigo-100">
            Head Office
          </span>
        ) : (
          <span className="text-slate-400 text-sm">—</span>
        ),
    },
    { key: "is_active", header: "Status", render: (loc) => (loc.is_active ? "Active" : "Inactive") },
    ...(canConfigure
      ? [
          {
            key: "actions",
            header: "Actions",
            render: (loc: CompanyLocation) => (
              <div className="flex gap-3 text-sm">
                <Link to={`/settings/locations/${loc.id}/edit`} aria-label={`Edit ${loc.name}`}>
                  Edit
                </Link>
                {loc.is_active && !loc.is_primary && (
                  <>
                    <button type="button" onClick={() => void act(() => setHeadOffice(loc.id))}>
                      Set as head office
                    </button>
                    <button type="button" aria-label={`Deactivate ${loc.name}`} onClick={() => void act(() => deactivateLocation(loc.id))}>
                      Deactivate
                    </button>
                  </>
                )}
                {!loc.is_active && (
                  <button type="button" aria-label={`Reactivate ${loc.name}`} onClick={() => void act(() => reactivateLocation(loc.id))}>
                    Reactivate
                  </button>
                )}
              </div>
            ),
          },
        ]
      : []),
  ];
  const list = useListView({ entity: "locations", columns, rows: locations, rowKey: (loc: CompanyLocation) => loc.id });

  return (
    <div className="flex flex-col h-full bg-slate-50">
      <PageHeader
        action={
          canConfigure ? (
            <Link
              to="/settings/locations/new"
              className="inline-flex items-center gap-2 px-4 py-2 bg-indigo-600 !text-white text-sm font-medium rounded-lg hover:bg-indigo-700 transition-colors shadow-sm"
            >
              <span>+</span> Add Location
            </Link>
          ) : undefined
        }
      />

      <div className="p-8 flex-1 overflow-auto">
        {error && (
          <div role="alert" className="max-w-6xl mx-auto mb-4 p-4 rounded-xl bg-red-50 border border-red-100 text-red-600 text-sm">
            {error}
          </div>
        )}
        <div className="max-w-6xl mx-auto">
          <ListHeader list={list} />
          {isLoading ? (
            <p className="px-6 py-8 text-center text-slate-400">Loading locations...</p>
          ) : (
            <DataTable<CompanyLocation>
              columns={list.columns}
              rows={list.rows}
              rowKey={(loc) => loc.id}
              layout={list.layout}
              onResize={list.setWidth}
              emptyTitle="No locations found"
              emptyDescription="Get started by creating your first branch."
            />
          )}
        </div>
      </div>
    </div>
  );
}
