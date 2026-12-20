import { render, screen, fireEvent } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { PayrunSixStepShell } from '../PayrunSixStepShell';
import { ToastProvider } from '../../../../app/toast-context';

describe('PayrunSixStepShell', () => {
  it('renders 6 steps, country-driven step 6, and disables Finalize until 6 of 6', () => {
    render(
      <ToastProvider>
      <PayrunSixStepShell
        periodLabel="DEC-2026"
        isFinalized={false}
        canOperate={true}
        canConfigure={true}
        statutoryComponents={['PT', 'EPF', 'TDS']}
        completedStepKeys={['leaves_attendance']}
        onCompleteStep={vi.fn()}
        onPreview={vi.fn()}
        onReviewAll={vi.fn()}
        onFinalize={vi.fn()}
      />
      </ToastProvider>
    );

    expect(screen.getByText('Progress: 1 of 6 steps completed')).toBeInTheDocument();
    expect(screen.getByText('Override (PT, EPF, TDS)')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Finalize Payroll' })).toBeDisabled();
  });

  it('collapses to FINALIZED badge and shows Unlock for configure permission', () => {
    const onUnlock = vi.fn();
    render(
      <ToastProvider>
      <PayrunSixStepShell
        periodLabel="DEC-2026"
        isFinalized={true}
        finalizedBy="Asha"
        finalizedAt="2026-12-19"
        canOperate={true}
        canConfigure={true}
        completedStepKeys={[]}
        onCompleteStep={vi.fn()}
        onPreview={vi.fn()}
        onReviewAll={vi.fn()}
        onFinalize={vi.fn()}
        onUnlock={onUnlock}
      />
      </ToastProvider>
    );

    expect(screen.getByText('FINALIZED')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Unlock' }));
    expect(screen.getByLabelText('Unlock reason')).toBeInTheDocument();
  });
});

