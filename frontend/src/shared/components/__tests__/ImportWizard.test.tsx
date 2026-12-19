import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { ImportWizard } from '../ImportWizard';

describe('ImportWizard', () => {
  const columns = [
    { key: 'employee_code', label: 'Employee Code', required: true },
    { key: 'lop_days', label: 'LOP Days', required: true },
  ];

  it('renders instructions, required columns, and download template link', () => {
    const onDownload = vi.fn();
    render(
      <ImportWizard
        title="Import LOP"
        columns={columns}
        onDownloadTemplate={onDownload}
        onValidate={vi.fn()}
        onCommit={vi.fn()}
      />
    );

    expect(screen.getByText('Import LOP')).toBeInTheDocument();
    expect(screen.getByText('Employee Code')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /download excel template/i }));
    expect(onDownload).toHaveBeenCalledTimes(1);
  });

  it('walks through upload -> match -> preview -> commit', async () => {
    const onValidate = vi.fn().mockResolvedValue({
      validCount: 1,
      errorCount: 1,
      rows: [
        { rowNumber: 2, action: 'overwrite', data: { employee_code: 'E01', lop_days: 1 } },
        {
          rowNumber: 3,
          action: 'error',
          data: { employee_code: 'E99', lop_days: -2 },
          errors: ['LOP cannot be negative'],
        },
      ],
    });
    const onCommit = vi.fn().mockResolvedValue({ importedCount: 1, failedCount: 0 });

    render(
      <ImportWizard
        columns={columns}
        onDownloadTemplate={vi.fn()}
        onValidate={onValidate}
        onCommit={onCommit}
      />
    );

    const file = new File(['code,lop\nE01,1'], 'lop.csv', { type: 'text/csv' });
    fireEvent.change(screen.getByLabelText(/upload template file/i), {
      target: { files: [file] },
    });

    fireEvent.click(screen.getByRole('button', { name: /next: match columns/i }));
    fireEvent.click(screen.getByRole('button', { name: /next: preview data/i }));

    await waitFor(() => {
      expect(screen.getByText('LOP cannot be negative')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /import 1 rows/i }));
    await waitFor(() => {
      expect(screen.getByTestId('import-commit-summary')).toHaveTextContent(
        'Imported 1 rows. Failed: 0.'
      );
    });
  });
});

