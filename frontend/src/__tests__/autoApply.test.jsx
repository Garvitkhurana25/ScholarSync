import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import AutoApplyPanel from '../components/AutoApplyPanel'
import Applications from '../pages/Applications'

vi.mock('../api/client', () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn() } }))

const updateProfile = vi.fn().mockResolvedValue({})
const auth = vi.hoisted(() => ({ profile: {} }))
vi.mock('../context/AuthContext', () => ({
  useAuth: () => ({ user: { username: 'asha', profile: auth.profile }, updateProfile }),
}))

const internship = (over = {}) => ({
  id: 1, title: 'Python Developer Intern', company: 'Acme Labs', source: 'demo',
  match: { score: 92 }, auto_apply: { supported: true, label: 'Acme Careers (demo)' }, application: null, ...over,
})

const application = (over = {}) => ({
  id: 7, status: 'submitted', queued: false, auto: true, match_score: 90, website_label: 'Acme Careers (demo)',
  resume_name: 'resume.pdf', confirmation_message: 'Thank you for applying!', error_message: '',
  submitted_at: '2026-10-05T10:00:00Z', updated_at: '2026-10-05T10:00:00Z', counts: { needs_review: 0 },
  internship: { id: 1, title: 'Django Intern', company: 'ABC Technologies', source: 'demo' }, ...over,
})

const renderPanel = () => render(<MemoryRouter><AutoApplyPanel /></MemoryRouter>)
const renderHistory = () => render(<MemoryRouter><Applications /></MemoryRouter>)

beforeEach(() => {
  vi.clearAllMocks()
  auth.profile = { auto_apply_enabled: true, require_confirmation: true, resume: 'resumes/asha.pdf' }
})

describe('Auto Apply panel', () => {
  it('lists only supported internships with website, resume and match score', async () => {
    api.get.mockResolvedValue([internship(), internship({ id: 2, title: 'Hidden', auto_apply: { supported: false } })])
    renderPanel()
    expect(await screen.findByText('Python Developer Intern')).toBeInTheDocument()
    expect(screen.queryByText('Hidden')).not.toBeInTheDocument()
    expect(screen.getByText('Acme Careers (demo)')).toBeInTheDocument()
    expect(screen.getByText('Match: 92%')).toBeInTheDocument()
    expect(screen.getByText('Ready')).toBeInTheDocument()
  })

  it('the Apply Automatically button starts the application with one click', async () => {
    api.get.mockResolvedValue([internship()])
    api.post.mockResolvedValue({ results: [{ internship_id: 1, result: 'queued', message: 'Queued' }] })
    renderPanel()
    await userEvent.click(await screen.findByRole('button', { name: 'Apply Automatically' }))
    expect(api.post).toHaveBeenCalledWith('/applications/start/', { internship_ids: [1] })
    expect(await screen.findByText(/1 application started/)).toBeInTheDocument()
  })

  it('shows Running while the bot works and Submitted with a success message afterwards', async () => {
    api.get.mockResolvedValue([internship({ application: { id: 7, status: 'preparing', queued: false } })])
    const { unmount } = renderPanel()
    expect(await screen.findByText('Running')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Apply Automatically' })).toBeDisabled()
    unmount()

    api.get.mockResolvedValue([internship({
      application: { id: 7, status: 'submitted', queued: false, confirmation_message: 'Application received' },
    })])
    renderPanel()
    expect(await screen.findByText(/Application Submitted Successfully/)).toBeInTheDocument()
    expect(screen.getByText('Already Applied')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Apply Automatically' })).not.toBeInTheDocument()
  })

  it('displays the failure reason and offers Retry', async () => {
    api.get.mockResolvedValue([internship({
      application: { id: 7, status: 'failed', queued: false, error_message: 'Submit button not found' },
    })])
    renderPanel()
    expect(await screen.findByText(/Reason: Submit button not found/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })

  it('asks the student to upload a resume and does not allow applying without one', async () => {
    auth.profile = { auto_apply_enabled: true, require_confirmation: true, resume: null }
    api.get.mockResolvedValue([internship()])
    renderPanel()
    expect(await screen.findByText('Please upload your resume in your profile')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Apply Automatically' })).toBeDisabled()
  })

  it('shows an API error from starting', async () => {
    api.get.mockResolvedValue([internship()])
    api.post.mockRejectedValue(new Error('Auto Apply is switched off in your settings.'))
    renderPanel()
    await userEvent.click(await screen.findByRole('button', { name: 'Apply Automatically' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('switched off')
  })

  it('reviews several selected internships before one batch start', async () => {
    api.get.mockResolvedValue([internship(), internship({ id: 2, title: 'Web Developer Intern', company: 'Northwind' })])
    api.post.mockResolvedValue({ results: [] })
    renderPanel()
    await userEvent.click(await screen.findByLabelText('Select Python Developer Intern'))
    await userEvent.click(screen.getByLabelText('Select Web Developer Intern'))
    await userEvent.click(screen.getByRole('button', { name: /Review selected \(2\)/ }))
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByText(/Northwind/)).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Start Auto Apply' }))
    expect(api.post).toHaveBeenCalledWith('/applications/start/', { internship_ids: [1, 2] })
  })

  it('saves the confirmation setting', async () => {
    api.get.mockResolvedValue([internship()])
    renderPanel()
    await userEvent.click(await screen.findByRole('switch', { name: /Require confirmation/ }))
    expect(updateProfile).toHaveBeenCalledWith({ require_confirmation: false })
  })
})

describe('Application history', () => {
  it('renders the history table with status and confirmation', async () => {
    api.get.mockResolvedValue([application()])
    renderHistory()
    expect(await screen.findByText('Django Intern')).toBeInTheDocument()
    for (const heading of ['Internship', 'Company', 'Website', 'Applied Date', 'Resume', 'Status', 'Confirmation', 'Actions']) {
      expect(screen.getByRole('columnheader', { name: heading })).toBeInTheDocument()
    }
    expect(screen.getByText('ABC Technologies')).toBeInTheDocument()
    expect(screen.getByText('resume.pdf')).toBeInTheDocument()
    expect(screen.getByText('Thank you for applying!')).toBeInTheDocument()
    expect(screen.getAllByText('Submitted').length).toBeGreaterThan(0)
  })

  it('shows the error and a Retry button that calls the retry API', async () => {
    api.get.mockResolvedValue([application({ id: 9, status: 'blocked', error_message: 'Human/security verification required' })])
    api.post.mockResolvedValue({})
    renderHistory()
    expect(await screen.findByText(/Human\/security verification required/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/applications/9/retry/'))
  })

  it('displays a retry failure', async () => {
    api.get.mockResolvedValue([application({ id: 9, status: 'failed', error_message: 'Submit button not found' })])
    api.post.mockRejectedValue(new Error('Automatic apply is not available for this website.'))
    renderHistory()
    await userEvent.click(await screen.findByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('not available')
  })

  it('has no Retry for a submitted application', async () => {
    api.get.mockResolvedValue([application()])
    renderHistory()
    await screen.findByText('Django Intern')
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
  })
})
