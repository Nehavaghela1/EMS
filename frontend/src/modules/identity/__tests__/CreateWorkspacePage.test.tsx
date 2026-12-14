import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { CreateWorkspacePage } from '../pages/CreateWorkspacePage'
import * as apiModule from '../api'
import * as AuthContextModule from '../../../app/auth-context'
import * as payrollApi from '../../payroll/api'
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"

describe('Sub-feature 1.5: CreateWorkspacePage', () => {
  const mockEstablishSession = vi.fn()

  beforeEach(() => {
    vi.clearAllMocks()
    // The countries and their defaults come from the server (/regions), work prompt 34.
    vi.spyOn(payrollApi, 'listSupportedRegions').mockResolvedValue([
      { code: 'IN', name: 'India', states: [], currency: 'INR', timezone: 'Asia/Kolkata', date_format: 'DD/MM/YYYY' },
      { code: 'AE', name: 'United Arab Emirates', states: [], currency: 'AED', timezone: 'Asia/Dubai', date_format: 'DD/MM/YYYY' },
    ])
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({
      status: 'authenticated',
      user: {
        id: 'user-1',
        email: 'owner@acme.com',
        role: 'owner',
        company_id: 'comp-1',
        is_active: true,
        must_change_password: false,
        employee: null,
        permissions: [],
      },
      login: vi.fn(),
      establishSession: mockEstablishSession,
      logout: vi.fn(),
      sessionExpired: false,
    })
  })

  function renderCreateWorkspacePage() {
    return render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={['/create-workspace']}>
          <CreateWorkspacePage />
        </MemoryRouter>
      </QueryClientProvider>
    )
  }

  it('renders Step 1 with company name, country, and subdomain inputs', () => {
    renderCreateWorkspacePage()
    expect(screen.getByRole('heading', { name: /create new workspace/i })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /legal entity details/i })).toBeInTheDocument()
    expect(screen.getByPlaceholderText(/infiria tech pvt ltd/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /next step →/i })).toBeInTheDocument()
  })

  it('advances through Step 1 to Step 2 and Step 3', async () => {
    const user = userEvent.setup()
    renderCreateWorkspacePage()

    // Step 1
    await user.type(screen.getByPlaceholderText(/infiria tech pvt ltd/i), 'New Corp')
    await user.selectOptions(await screen.findByLabelText('Country'), await screen.findByRole('option', { name: 'India (IN)' }))
    await user.click(screen.getByRole('button', { name: /next step →/i }))

    // Step 2
    expect(await screen.findByRole('heading', { name: /regional settings/i })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /next step →/i }))

    // Step 3
    expect(await screen.findByRole('heading', { name: /starter defaults/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /launch workspace/i })).toBeInTheDocument()
  })

  it('submits form at Step 3 and calls createWorkspace with form data', async () => {
    const user = userEvent.setup()
    vi.spyOn(apiModule, 'createWorkspace').mockResolvedValueOnce({
      company: {
        id: 'new-comp-id',
        name: 'New Corp',
        code: 'NC-001',
      },
      access_token: 'new-workspace-jwt',
      token_type: 'bearer',
    } as any)
    mockEstablishSession.mockResolvedValueOnce(undefined)

    renderCreateWorkspacePage()

    // Step 1
    await user.type(screen.getByPlaceholderText(/infiria tech pvt ltd/i), 'New Corp')
    await user.selectOptions(await screen.findByLabelText('Country'), await screen.findByRole('option', { name: 'India (IN)' }))
    await user.click(screen.getByRole('button', { name: /next step →/i }))

    // Step 2
    expect(await screen.findByRole('heading', { name: /regional settings/i })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /next step →/i }))

    // Step 3
    expect(await screen.findByRole('heading', { name: /starter defaults/i })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /launch workspace/i }))

    await waitFor(() => {
      expect(apiModule.createWorkspace).toHaveBeenCalledWith(
        expect.objectContaining({
          company_name: 'New Corp',
          country: 'IN',
          currency: 'INR',
          timezone: 'Asia/Kolkata',
          date_format: 'DD/MM/YYYY',
          seed_departments: true,
          seed_shift: true,
        })
      )
      expect(mockEstablishSession).toHaveBeenCalledWith('new-workspace-jwt')
    })
  })

  it('WP34: a UAE workspace takes its currency and timezone from the server, never India\'s', async () => {
    const user = userEvent.setup()
    vi.spyOn(apiModule, 'createWorkspace').mockResolvedValueOnce({
      company: { id: 'ae', name: 'Gulf Co', code: 'GC-001' },
      access_token: 'jwt-ae',
      token_type: 'bearer',
    } as unknown as apiModule.CreateWorkspaceResponse)
    mockEstablishSession.mockResolvedValueOnce(undefined)
    renderCreateWorkspacePage()

    await user.type(screen.getByPlaceholderText(/infiria tech pvt ltd/i), 'Gulf Co')
    await user.selectOptions(
      await screen.findByLabelText('Country'),
      await screen.findByRole('option', { name: 'United Arab Emirates (AE)' })
    )
    await user.click(screen.getByRole('button', { name: /next step →/i }))
    expect(await screen.findByLabelText('Base Currency')).toHaveValue('AED')
    expect(screen.getByLabelText('Timezone')).toHaveValue('Asia/Dubai')
    expect(screen.queryByText(/INR|Kolkata|₹/)).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /next step →/i }))
    await user.click(await screen.findByRole('button', { name: /launch workspace/i }))

    await waitFor(() =>
      expect(apiModule.createWorkspace).toHaveBeenCalledWith(
        expect.objectContaining({ country: 'AE', currency: 'AED', timezone: 'Asia/Dubai' })
      )
    )
  })
})
