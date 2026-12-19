import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { OverrideField } from '../OverrideField';

describe('OverrideField', () => {
  it('renders system value, final value, scope, and audit info', () => {
    render(
      <OverrideField
        label="LOP Days"
        systemValue="2.0"
        overrideValue="1.0"
        finalValue="1.0"
        comment="Approved half-day"
        scope="this_period_only"
        actorName="Asha"
        updatedAt="2026-12-19"
        onSave={vi.fn()}
      />
    );

    expect(screen.getByTestId('override-system-value')).toHaveTextContent('2.0');
    expect(screen.getByTestId('override-final-value')).toHaveTextContent('1.0');
    expect(screen.getByTestId('override-scope')).toHaveTextContent('this period only');
    expect(screen.getByTestId('override-audit')).toHaveTextContent('By Asha · 2026-12-19');
  });

  it('requires a comment before saving', async () => {
    const onSave = vi.fn();
    render(
      <OverrideField
        systemValue={500}
        overrideValue={null}
        finalValue={500}
        scope="standing"
        onSave={onSave}
      />
    );

    expect(screen.getByTestId('override-scope')).toHaveTextContent('standing');
    const saveBtn = screen.getByRole('button', { name: /save override/i });
    expect(saveBtn).toBeDisabled();

    fireEvent.change(screen.getByLabelText('Override value'), { target: { value: '200' } });
    fireEvent.change(screen.getByLabelText('Override comment'), { target: { value: 'PT exemption' } });
    expect(saveBtn).not.toBeDisabled();

    fireEvent.click(saveBtn);
    await waitFor(() => {
      expect(onSave).toHaveBeenCalledWith({ overrideValue: '200', comment: 'PT exemption' });
    });
  });

  it('calls onDelete when delete override is clicked', async () => {
    const onDelete = vi.fn();
    render(
      <OverrideField
        systemValue={100}
        overrideValue={50}
        finalValue={50}
        comment="Manual"
        scope="this_period_only"
        onSave={vi.fn()}
        onDelete={onDelete}
      />
    );

    fireEvent.click(screen.getByRole('button', { name: /delete override/i }));
    await waitFor(() => {
      expect(onDelete).toHaveBeenCalledTimes(1);
    });
  });
});

