import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import AdminExportDialog from '../components/AdminExportDialog'

vi.mock('../api/client', () => ({ api: { get: vi.fn() } }))

const OPTIONS = {
  formats: [{ id: 'xlsx', label: 'Excel (.xlsx)' }, { id: 'pdf', label: 'PDF' }],
  sections: [
    { id: 'summary', label: 'Summary', description: 'Key totals' },
    { id: 'opportunities', label: 'Opportunities', description: 'Listings' },
    { id: 'users', label: 'Users', description: 'No email or phone' },
  ],
}

const fileResponse = (name = 'scholarsync_export_20261102_1200.pdf') => ({
  ok: true,
  status: 200,
  blob: () => Promise.resolve(new Blob(['x'])),
  headers: { get: () => `attachment; filename="${name}"` },
})

beforeEach(() => {
  api.get.mockResolvedValue(OPTIONS)
  globalThis.fetch = vi.fn().mockResolvedValue(fileResponse())
  URL.createObjectURL = vi.fn(() => 'blob:x')
  URL.revokeObjectURL = vi.fn()
})
afterEach(() => vi.clearAllMocks())

describe('Admin export dialog', () => {
  it('asks which format the admin wants and does not pick one for them', async () => {
    render(<AdminExportDialog onClose={() => {}} />)
    expect(await screen.findByText('Which format do you want?')).toBeInTheDocument()
    expect(screen.getByLabelText('Excel (.xlsx)')).not.toBeChecked()
    expect(screen.getByLabelText('PDF')).not.toBeChecked()
    expect(screen.getByRole('button', { name: 'Export' })).toBeDisabled()
  })

  it('exports in the chosen format with every data set ticked by default', async () => {
    render(<AdminExportDialog onClose={() => {}} />)
    await userEvent.click(await screen.findByLabelText('PDF'))
    await userEvent.click(screen.getByRole('button', { name: 'Export' }))
    await waitFor(() => expect(fetch).toHaveBeenCalledWith(
      '/api/admin/export/?fmt=pdf&sections=summary,opportunities,users', { credentials: 'include' }))
    expect(await screen.findByText(/Downloaded scholarsync_export_20261102_1200\.pdf/)).toBeInTheDocument()
  })

  it('lets the admin untick data sets and blocks an empty export', async () => {
    render(<AdminExportDialog onClose={() => {}} />)
    await userEvent.click(await screen.findByLabelText('Excel (.xlsx)'))
    await userEvent.click(screen.getByLabelText(/Users/))
    await userEvent.click(screen.getByRole('button', { name: 'Export' }))
    await waitFor(() => expect(fetch).toHaveBeenCalledWith(
      '/api/admin/export/?fmt=xlsx&sections=summary,opportunities', { credentials: 'include' }))

    await userEvent.click(screen.getByLabelText(/Summary/))
    await userEvent.click(screen.getByLabelText(/Opportunities/))
    expect(screen.getByRole('button', { name: 'Export' })).toBeDisabled()
  })

  it('shows the server error when the export fails', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({ ok: false, status: 403, json: () => Promise.resolve({ error: 'forbidden' }) })
    render(<AdminExportDialog onClose={() => {}} />)
    await userEvent.click(await screen.findByLabelText('PDF'))
    await userEvent.click(screen.getByRole('button', { name: 'Export' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('forbidden')
  })

  it('says what is never exported', async () => {
    render(<AdminExportDialog onClose={() => {}} />)
    expect(await screen.findByText(/never exported/)).toBeInTheDocument()
  })
})
