import { render, screen } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { LocationListPage } from '../pages/LocationListPage'
import * as apiModule from '../../identity/api'
import * as AuthContextModule from "../../../app/auth-context"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

/** Package 20: the list header loads saved views through react-query. */
function testQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

describe('Sub-feature 1.6: LocationListPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    // The owner: every grant (UI-01 gates each control on its permission).
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: { id: "u1", email: "o@acme.test", role: "owner", company_id: "c1", is_active: true, must_change_password: false, employee: null, permissions: [] } as AuthContextModule.CurrentUser,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
  })

  function renderLocationListPage() {
    return render(
      <QueryClientProvider client={testQueryClient()}><MemoryRouter initialEntries={['/settings/locations']}>
        <LocationListPage />
      </MemoryRouter></QueryClientProvider>
    )
  }

  it('renders loading state initially and then shows empty state if no locations', async () => {
    vi.spyOn(apiModule, 'listLocations').mockResolvedValueOnce([])
    renderLocationListPage()

    expect(screen.getByText(/loading locations/i)).toBeInTheDocument()
    expect(await screen.findByText(/no locations found/i)).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: /work locations/i, level: 1 })).toBeNull()
    expect(screen.getByRole('link', { name: /\+ add location/i })).toHaveAttribute(
      'href',
      '/settings/locations/new'
    )
  })

  it('renders list of locations with Head Office badge for primary location', async () => {
    vi.spyOn(apiModule, 'listLocations').mockResolvedValueOnce([
      {
        id: 'loc-1',
        name: 'Headquarters',
        code: 'HQ-01',
        address_line1: '123 Tech Park',
        city: 'Bengaluru',
        state: 'Karnataka',
        country: 'IN',
        is_primary: true,
        is_active: true,
      } as any,
      {
        id: 'loc-2',
        name: 'Regional Office',
        code: 'RO-02',
        address_line1: '456 Commercial Street',
        city: 'Mumbai',
        state: 'Maharashtra',
        country: 'IN',
        is_primary: false,
        is_active: true,
      } as any,
    ])

    renderLocationListPage()

    expect(await screen.findByText('Headquarters')).toBeInTheDocument()
    expect(screen.getByText('HQ-01')).toBeInTheDocument()
    expect(screen.getByText('Head Office')).toBeInTheDocument()

    expect(screen.getByText('Regional Office')).toBeInTheDocument()
    expect(screen.getByText('RO-02')).toBeInTheDocument()
  })
})
