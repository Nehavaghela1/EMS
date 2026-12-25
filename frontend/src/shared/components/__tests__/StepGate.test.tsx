import { render, screen, fireEvent } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { StepGate } from '../StepGate';

describe('StepGate', () => {
  const baseSteps = [
    {
      key: 's1',
      title: 'Step One',
      description: 'First step',
      completed: true,
      lastChangedBy: 'Asha',
      lastChangedAt: '2026-12-19',
    },
    {
      key: 's2',
      title: 'Step Two',
      description: 'Second step',
      completed: false,
    },
  ];

  it('renders progress bar, ticks, last changed by, and disables primary action with hover reason', () => {
    const onOpen = vi.fn();
    const onPrimary = vi.fn();

    render(
      <StepGate
        steps={baseSteps}
        onOpenStep={onOpen}
        primaryActionLabel="Finalize"
        onPrimaryAction={onPrimary}
      />
    );

    expect(screen.getByText('Progress: 1 of 2 steps completed')).toBeInTheDocument();
    expect(screen.getByText('50%')).toBeInTheDocument();
    expect(screen.getByText(/Last changed by Asha/)).toBeInTheDocument();
    expect(screen.getByText('Not started yet')).toBeInTheDocument();

    const btn = screen.getByRole('button', { name: 'Finalize' });
    expect(btn).toBeDisabled();
    expect(btn.parentElement).toHaveAttribute(
      'title',
      'Complete all 2 steps (1 of 2 done) to continue.'
    );

    fireEvent.click(screen.getByText('Step Two'));
    expect(onOpen).toHaveBeenCalledWith('s2');
  });

  it('enables primary action when all steps are complete', () => {
    const onPrimary = vi.fn();
    render(
      <StepGate
        steps={baseSteps.map((s) => ({ ...s, completed: true }))}
        onOpenStep={vi.fn()}
        primaryActionLabel="Finalize"
        onPrimaryAction={onPrimary}
      />
    );

    const btn = screen.getByRole('button', { name: 'Finalize' });
    expect(btn).not.toBeDisabled();
    fireEvent.click(btn);
    expect(onPrimary).toHaveBeenCalledTimes(1);
  });

  it('never says "Not started yet" on a completed step that has no lastChangedBy (B1)', () => {
    render(
      <StepGate
        steps={[
          { key: 'done', title: 'Done step', completed: true },
          { key: 'todo', title: 'Open step', completed: false },
        ]}
        onOpenStep={vi.fn()}
        primaryActionLabel="Finalize"
        onPrimaryAction={vi.fn()}
      />
    );
    const done = screen.getByRole('button', { name: /Done step/ });
    const todo = screen.getByRole('button', { name: /Open step/ });
    expect(done).not.toHaveTextContent('Not started yet');
    expect(done).toHaveTextContent('Completed');
    expect(todo).toHaveTextContent('Not started yet');
  });
});

