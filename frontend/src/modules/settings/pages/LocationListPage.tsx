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

  return (
    <div className="flex flex-col h-full bg-slate-50">
      <PageHeader
        title="Work Locations"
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
        <div className="max-w-6xl mx-auto bg-white rounded-xl shadow-sm border border-slate-200 overflow-hidden">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 font-medium">
              <tr>
                <th className="px-6 py-4">Name</th>
                <th className="px-6 py-4">Code</th>
                <th className="px-6 py-4">Address</th>
                <th className="px-6 py-4">Primary</th>
                <th className="px-6 py-4">Status</th>
                {canConfigure && <th className="px-6 py-4">Actions</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {isLoading ? (
                <tr>
                  <td colSpan={canConfigure ? 6 : 5} className="px-6 py-8 text-center text-slate-400">
                    Loading locations...
                  </td>
                </tr>
              ) : locations.length === 0 ? (
                <tr>
                  <td colSpan={canConfigure ? 6 : 5} className="px-6 py-12 text-center">
                    <div className="text-page-title mb-2">🏢</div>
                    <p className="text-slate-500 font-medium">No locations found</p>
                    <p className="text-slate-400 mt-1">Get started by creating your first branch.</p>
                  </td>
                </tr>
              ) : (
                locations.map((loc) => (
                  <tr key={loc.id} className="hover:bg-slate-50 transition-colors">
                    <td className="px-6 py-4">
                      <p className="font-medium text-slate-900">{loc.name}</p>
                    </td>
                    <td className="px-6 py-4">
                      <span className="inline-flex px-2 py-1 bg-slate-100 text-slate-700 text-xs font-medium rounded-md">
                        {loc.code}
                      </span>
                    </td>
                    <td className="px-6 py-4">
                      <p className="text-slate-600">
                        {[loc.address_line1, loc.city, loc.state].filter(Boolean).join(", ") ||
                          "No address provided"}
                      </p>
                      <p className="text-slate-400 text-xs mt-0.5">{loc.country}</p>
                    </td>
                    <td className="px-6 py-4">
                      {loc.is_primary ? (
                        <span className="inline-flex px-2.5 py-1 bg-indigo-50 text-indigo-700 text-xs font-medium rounded-full border border-indigo-100">
                          Head Office
                        </span>
                      ) : (
                        <span className="text-slate-400 text-sm">—</span>
                      )}
                    </td>
                    <td className="px-6 py-4">{loc.is_active ? "Active" : "Inactive"}</td>
                    {canConfigure && (
                    <td className="px-6 py-4">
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
                    </td>
                    )}
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
