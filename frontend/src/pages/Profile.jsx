import { useEffect, useRef, useState } from 'react'
import { useAuth } from '../context/AuthContext'

// resume_keywords is a structured dict from the backend. Manual additions live
// under "additional"; the other categories come from resume extraction.
// Application details used by "Apply with ScholarSync" to prefill forms.
const DETAIL_FIELDS = [
  ['phone', 'Phone', 'tel', 'e.g. 9876543210'],
  ['location', 'City / location', 'text', 'e.g. Ahmedabad'],
  ['graduation_year', 'Graduation year', 'text', 'e.g. 2026'],
  ['github', 'GitHub URL', 'url', 'https://github.com/you'],
  ['linkedin', 'LinkedIn URL', 'url', 'https://linkedin.com/in/you'],
  ['portfolio', 'Portfolio / website', 'url', 'https://'],
]

// Questions ScholarSync will never answer for you. Anything you write here is
// pre-filled into forms but always shown as "Needs review" first.
const ANSWER_FIELDS = [
  ['why_hire', 'Why should we hire you?'],
  ['why_join', 'Why do you want to join this company?'],
  ['expected_stipend', 'Expected stipend'],
  ['availability', 'Availability / start date'],
  ['relocation', 'Willing to relocate?'],
  ['notice_period', 'Notice period'],
  ['years_experience', 'Years of experience'],
]

const KEYWORD_CATEGORIES = [
  ['technical_skills', 'Technical skills'],
  ['soft_skills', 'Soft skills'],
  ['summary_keywords', 'From profile summary'],
  ['projects_keywords', 'From projects'],
  ['experience_keywords', 'From experience'],
  ['additional', 'Added manually'],
]

function normalizeKeywords(raw) {
  if (Array.isArray(raw)) return { additional: raw || [] }
  const obj = raw || {}
  const out = {}
  KEYWORD_CATEGORIES.forEach(([key]) => { out[key] = obj[key] || [] })
  return out
}

export default function Profile() {
  const { user, updateProfile, uploadResume, saveResumeSource, resumeStatus, runResumeBot, autofillFromResume, refresh } = useAuth()
  const profile = user?.profile || {}

  const [email, setEmail] = useState(user?.email || profile.email || '')
  const [fullName, setFullName] = useState(profile.full_name || '')
  const [institution, setInstitution] = useState(profile.institution || '')
  const [course, setCourse] = useState(profile.course || '')
  const [skills, setSkills] = useState(profile.skills || '')
  const [preferredTypes, setPreferredTypes] = useState(profile.preferred_opportunity_types || '')
  const [details, setDetails] = useState(() =>
    Object.fromEntries(DETAIL_FIELDS.map(([key]) => [key, profile[key] || ''])))
  const [answers, setAnswers] = useState(profile.application_answers || {})
  const [message, setMessage] = useState(null)
  const [error, setError] = useState(null)
  const [submitting, setSubmitting] = useState(false)

  const [resumeFile, setResumeFile] = useState(null)
  const [resumeUploading, setResumeUploading] = useState(false)
  const [resumeKeywords, setResumeKeywords] = useState(() => normalizeKeywords(profile.resume_keywords))
  const [keywordInput, setKeywordInput] = useState('')
  const [savingKeywords, setSavingKeywords] = useState(false)
  const fileInputRef = useRef(null)

  // Resume source folder(s) + disk status (fed by the RPA bot).
  const [resumeFolder, setResumeFolder] = useState(profile.resume_folder || '')
  const [extraResumeFolders, setExtraResumeFolders] = useState(profile.extra_resume_folders || [])
  const [folderSaving, setFolderSaving] = useState(false)
  const [status, setStatus] = useState(null)
  const [statusLoading, setStatusLoading] = useState(true)
  const [fetchingFromDisk, setFetchingFromDisk] = useState(false)

  const resumeName = profile.resume ? profile.resume.split('/').pop() : null

  const loadResumeStatus = async () => {
    try {
      const data = await resumeStatus()
      setStatus(data)
      // Seed the folder inputs from the resolved list (includes the Desktop
      // default) only when nothing is configured yet.
      if (!profile.resume_folder && !(profile.extra_resume_folders || []).length) {
        setResumeFolder(data.folders?.[0] || '')
        setExtraResumeFolders(data.folders?.slice(1) || [])
      }
    } catch {
      // non-fatal: folder status is informational
    } finally {
      setStatusLoading(false)
    }
  }

  useEffect(() => {
    // Deferred so the initial setState calls don't run synchronously in the
    // effect body (react-hooks/set-state-in-effect).
    const timer = setTimeout(loadResumeStatus, 0)
    return () => clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const handleSubmit = async (event) => {
    event.preventDefault()
    setSubmitting(true)
    setError(null)
    setMessage(null)
    try {
      await updateProfile({
        email,
        full_name: fullName,
        institution,
        course,
        skills,
        preferred_opportunity_types: preferredTypes,
        ...details,
        application_answers: answers,
      })
      setMessage('Profile saved. Matching has been re-run for your updated criteria.')
    } catch (err) {
      setError(err.message)
    } finally {
      setSubmitting(false)
    }
  }

  // Copy a profile response into the editable form state.
  const syncFromProfile = (p) => {
    if (p.email) setEmail(p.email)
    setFullName(p.full_name || '')
    setInstitution(p.institution || '')
    setCourse(p.course || '')
    setDetails(Object.fromEntries(DETAIL_FIELDS.map(([key]) => [key, p[key] || ''])))
  }

  const describeFilled = (filled) => {
    const names = Object.keys(filled || {})
    return names.length
      ? `Filled from your resume: ${names.map((n) => n.replace('_', ' ')).join(', ')}.`
      : 'Nothing new to fill — your profile already has every detail found in the resume.'
  }

  const handleAutofill = async (overwrite = false) => {
    setError(null)
    setMessage(null)
    try {
      const result = await autofillFromResume(overwrite)
      syncFromProfile(result)
      setMessage(describeFilled(result.autofilled))
    } catch (err) {
      setError(err.message)
    }
  }

  const handleResumeUpload = async () => {
    if (!resumeFile) return
    setResumeUploading(true)
    setError(null)
    setMessage(null)
    try {
      const formData = new FormData()
      formData.append('resume', resumeFile)
      const result = await uploadResume(formData)

      // The backend fills blank profile details (phone, email, links, education) from the resume.
      syncFromProfile(result)

      const keywords = normalizeKeywords(result.resume_keywords)
      setResumeKeywords(keywords)
      const total = KEYWORD_CATEGORIES.reduce((n, [k]) => n + (keywords[k] || []).length, 0)
      setMessage(
        `Resume uploaded and processed — ${total} keyword(s) extracted. Profile fields auto-filled! Matching re-run; check your Alerts.`,
      )
      setResumeFile(null)
      if (fileInputRef.current) fileInputRef.current.value = ''
    } catch (err) {
      setError(err.message)
    } finally {
      setResumeUploading(false)
    }
  }

  const handleSaveFolders = async () => {
    setFolderSaving(true)
    setError(null)
    setMessage(null)
    try {
      await saveResumeSource({
        resume_folder: resumeFolder,
        extra_resume_folders: extraResumeFolders,
      })
      setMessage('Folder paths saved. ScholarSync will look for your resume there.')
      await loadResumeStatus()
    } catch (err) {
      setError(err.message)
    } finally {
      setFolderSaving(false)
    }
  }

  const handleFetchFromDisk = async () => {
    setFetchingFromDisk(true)
    setError(null)
    setMessage(null)
    try {
      const result = await runResumeBot()
      if (result.success) {
        setMessage(
          `Resume fetched from ${result.picked_file || 'your folder'} and processed. Matching re-run; check your Alerts.`,
        )
        await Promise.all([refresh(), loadResumeStatus()])
        // The bot uploads through the SPA in its own browser: pull the filled details into this form.
        const filled = await autofillFromResume()
        syncFromProfile(filled)
      } else {
        setError(result.detail || 'The resume bot did not complete successfully.')
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setFetchingFromDisk(false)
    }
  }

  const addFolder = () => setExtraResumeFolders((prev) => [...prev, ''])

  const updateExtraFolder = (index, value) => {
    setExtraResumeFolders((prev) => prev.map((folder, i) => (i === index ? value : folder)))
  }

  const removeExtraFolder = (index) => {
    setExtraResumeFolders((prev) => prev.filter((_, i) => i !== index))
  }

  const addKeyword = () => {
    const keyword = keywordInput.trim().toLowerCase()
    if (!keyword) return
    setResumeKeywords((prev) => {
      const current = prev.additional || []
      return { ...prev, additional: current.includes(keyword) ? current : [...current, keyword] }
    })
    setKeywordInput('')
  }

  const removeKeyword = (category, keyword) => {
    setResumeKeywords((prev) => ({
      ...prev,
      [category]: (prev[category] || []).filter((k) => k !== keyword),
    }))
  }

  const keywordTotal = KEYWORD_CATEGORIES.reduce((n, [k]) => n + (resumeKeywords[k] || []).length, 0)

  const saveKeywords = async () => {
    setSavingKeywords(true)
    setError(null)
    setMessage(null)
    try {
      await updateProfile({ resume_keywords: resumeKeywords })
      setMessage('Keywords saved. Matching re-run; check your Alerts.')
    } catch (err) {
      setError(err.message)
    } finally {
      setSavingKeywords(false)
    }
  }

  return (
    <div className="max-w-2xl mx-auto mt-6">
      <h1 className="text-2xl font-bold mb-6">My Profile</h1>
      <div className="bg-linen p-8 rounded-lg border border-hairline shadow-sm">
        {error && <p className="mb-4 text-sm text-rust-500">{error}</p>}
        {message && <p className="mb-4 text-sm text-sage-600">{message}</p>}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-sm text-ink-500 mb-1">Email</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full bg-white border border-hairline rounded px-3 py-2 text-ink"
              required
            />
            <p className="text-xs text-ink-400 mt-1">Match alerts are emailed to this address.</p>
          </div>
          <div>
            <label className="block text-sm text-ink-500 mb-1">Full name</label>
            <input
              type="text"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="w-full bg-white border border-hairline rounded px-3 py-2 text-ink"
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-sm text-ink-500 mb-1">Institution</label>
              <input
                type="text"
                value={institution}
                onChange={(e) => setInstitution(e.target.value)}
                className="w-full bg-white border border-hairline rounded px-3 py-2 text-ink"
              />
            </div>
            <div>
              <label className="block text-sm text-ink-500 mb-1">Course / major</label>
              <input
                type="text"
                value={course}
                onChange={(e) => setCourse(e.target.value)}
                className="w-full bg-white border border-hairline rounded px-3 py-2 text-ink"
              />
            </div>
          </div>
          <div>
            <label className="block text-sm text-ink-500 mb-1">
              Skills / interests <span className="text-ink-400">(comma separated)</span>
            </label>
            <textarea
              value={skills}
              onChange={(e) => setSkills(e.target.value)}
              rows={3}
              placeholder="e.g. data science, marketing, python, civil engineering"
              className="w-full bg-white border border-hairline rounded px-3 py-2 text-ink"
            />
          </div>
          <div>
            <label className="block text-sm text-ink-500 mb-1">
              Preferred opportunity types <span className="text-ink-400">(comma separated)</span>
            </label>
            <input
              type="text"
              value={preferredTypes}
              onChange={(e) => setPreferredTypes(e.target.value)}
              placeholder="e.g. Scholarship, Internship"
              className="w-full bg-white border border-hairline rounded px-3 py-2 text-ink"
            />
          </div>
          <div className="border-t border-hairline pt-4">
            <h2 className="mb-1 font-semibold">Application details</h2>
            <p className="mb-3 text-xs text-ink-400">
              Used to prefill internship application forms. Nothing is invented — blank values are
              left for you to fill.
            </p>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              {DETAIL_FIELDS.map(([key, label, type, placeholder]) => (
                <div key={key}>
                  <label className="mb-1 block text-sm text-ink-500">{label}</label>
                  <input
                    type={type}
                    value={details[key]}
                    onChange={(e) => setDetails((d) => ({ ...d, [key]: e.target.value }))}
                    placeholder={placeholder}
                    className="w-full rounded border border-hairline bg-white px-3 py-2 text-ink"
                  />
                </div>
              ))}
            </div>
          </div>
          <div className="border-t border-hairline pt-4">
            <h2 className="mb-1 font-semibold">Saved answers</h2>
            <p className="mb-3 text-xs text-ink-400">
              Optional. Written by you, reused on applications, and always shown for review before
              anything is submitted.
            </p>
            <div className="space-y-3">
              {ANSWER_FIELDS.map(([key, label]) => (
                <div key={key}>
                  <label className="mb-1 block text-sm text-ink-500">{label}</label>
                  <textarea
                    rows={key === 'why_hire' || key === 'why_join' ? 3 : 1}
                    value={answers[key] || ''}
                    onChange={(e) => setAnswers((a) => ({ ...a, [key]: e.target.value }))}
                    className="w-full rounded border border-hairline bg-white px-3 py-2 text-ink"
                  />
                </div>
              ))}
            </div>
          </div>
          <button
            type="submit"
            disabled={submitting}
            className="bg-terra-500 hover:bg-terra-600 text-paper font-medium px-6 py-2 rounded disabled:opacity-50"
          >
            {submitting ? 'Saving...' : 'Save Profile'}
          </button>
        </form>

        <div className="mt-8 pt-6 border-t border-hairline">
          <h2 className="font-semibold mb-1">Resume</h2>
          <p className="text-sm text-ink-500 mb-3">
            ScholarSync can fetch your resume automatically from a folder on this PC, or you can upload a{' '}
            <strong>.pdf</strong> / <strong>.docx</strong> file manually.
          </p>

          <div className="rounded border border-hairline bg-paper-2 p-4 mb-4">
            <p className="text-sm text-ink-700 mb-1 font-medium">Resume source folder</p>
            <p className="text-xs text-ink-500 mb-3">
              Save your resume (<strong>.pdf</strong> or <strong>.docx</strong>) in the primary folder below
              (your Desktop by default). The newest one found is the one that gets fetched. Add more folders
              if your resume lives somewhere else.
            </p>

            <label className="block text-xs text-ink-500 mb-1">Primary folder</label>
            <input
              type="text"
              value={resumeFolder}
              onChange={(e) => setResumeFolder(e.target.value)}
              placeholder="C:\Users\You\Desktop"
              className="w-full bg-white border border-hairline rounded px-3 py-2 text-sm text-ink mb-2"
            />

            {extraResumeFolders.map((folder, index) => (
              <div key={index} className="flex items-center gap-2 mb-2">
                <input
                  type="text"
                  value={folder}
                  onChange={(e) => updateExtraFolder(index, e.target.value)}
                  placeholder="C:\Path\To\Resume\Folder"
                  className="flex-1 bg-white border border-hairline rounded px-3 py-2 text-sm text-ink"
                />
                <button
                  type="button"
                  onClick={() => removeExtraFolder(index)}
                  className="text-ink-400 hover:text-terra-600 text-lg leading-none px-1"
                  aria-label="Remove folder"
                >
                  ×
                </button>
              </div>
            ))}

            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={addFolder}
                className="text-sm text-terra-600 hover:text-terra-500"
              >
                + Add another folder
              </button>
              <button
                type="button"
                onClick={handleSaveFolders}
                disabled={folderSaving}
                className="bg-paper-2 hover:bg-terra-100 text-ink border border-hairline text-sm px-4 py-1.5 rounded disabled:opacity-40"
              >
                {folderSaving ? 'Saving...' : 'Save folder paths'}
              </button>
            </div>

            {statusLoading ? (
              <p className="text-xs text-ink-500 mt-3">Checking for a resume on disk…</p>
            ) : status?.newer_found ? (
              <div className="mt-3 rounded border border-honey-500 bg-honey-100 text-honey-600 text-sm px-3 py-2">
                {status.has_resume
                  ? 'A newer resume was found in your folder(s) — fetch it below to refresh your keywords.'
                  : 'A resume was found in your folder(s) — fetch it below to start matching.'}
              </div>
            ) : (
              status?.disk_path && (
                <p className="text-xs text-sage-600 mt-3">
                  ✓ On disk: {status.disk_path.split(/[\\/]/).pop()} — up to date.
                </p>
              )
            )}
          </div>

          <button
            type="button"
            onClick={handleFetchFromDisk}
            disabled={fetchingFromDisk || !resumeFolder}
            className="bg-sage-600 hover:bg-sage-500 text-paper text-sm font-medium px-4 py-2 rounded disabled:opacity-40"
          >
            {fetchingFromDisk ? 'Fetching from folder… (opens Chrome)' : 'Fetch latest resume from folder'}
          </button>
          {fetchingFromDisk && (
            <p className="text-xs text-ink-500 mt-2">
              The bot is opening your browser and File Explorer to pick up the newest resume. This can take
              about a minute.
            </p>
          )}

          <div className="mt-6 pt-4 border-t border-hairline">
            <p className="text-sm text-ink-500 mb-3">…or upload a file manually:</p>
            {resumeName && (
              <p className="text-sm text-sage-600 mb-3">
                ✓ Uploaded: {resumeName}
                {profile.resume_processed_at
                  ? ` (processed ${new Date(profile.resume_processed_at).toLocaleDateString()})`
                  : ''}
              </p>
            )}
            {resumeName && (
              <div className="mb-3 flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  onClick={() => handleAutofill(false)}
                  className="rounded border border-hairline px-3 py-1.5 text-sm text-ink-700 hover:border-terra-400/60"
                >
                  Fill details from resume
                </button>
                <button
                  type="button"
                  onClick={() => {
                    if (window.confirm('Replace your name, phone, links and education with what the resume says?')) handleAutofill(true)
                  }}
                  className="text-xs text-ink-400 underline hover:text-terra-400"
                >
                  Overwrite existing values
                </button>
                <span className="text-xs text-ink-400">Reads name, phone, email, city, LinkedIn, GitHub, degree, university and graduation year.</span>
              </div>
            )}
            <div className="flex items-center gap-3">
              <input
                ref={fileInputRef}
                type="file"
                accept=".pdf,.docx"
                onChange={(e) => setResumeFile(e.target.files?.[0] || null)}
                className="text-sm text-ink-700 file:mr-3 file:bg-terra-100 file:hover:bg-terra-200 file:text-terra-600 file:border-0 file:rounded file:px-3 file:py-1.5"
              />
              <button
                type="button"
                onClick={handleResumeUpload}
                disabled={!resumeFile || resumeUploading}
                className="bg-sage-600 hover:bg-sage-500 text-paper text-sm font-medium px-4 py-1.5 rounded disabled:opacity-40"
              >
                {resumeUploading ? 'Uploading...' : 'Upload Resume'}
              </button>
            </div>
          </div>

          {keywordTotal > 0 && (
            <div className="mt-6">
              <p className="text-sm text-ink-500 mb-3">
                Extracted keywords{' '}
                <span className="text-ink-400">(editable — used for matching)</span>
              </p>
              {KEYWORD_CATEGORIES.map(([key, label]) => {
                const list = resumeKeywords[key] || []
                if (!list.length) return null
                return (
                  <div key={key} className="mb-3">
                    <p className="text-xs uppercase tracking-wide text-ink-500 mb-1">{label}</p>
                    <div className="flex flex-wrap gap-2">
                      {list.map((keyword) => (
                        <span
                          key={keyword}
                          className="inline-flex items-center gap-1 bg-terra-50 border border-terra-200 text-terra-600 text-sm rounded-full px-3 py-1"
                        >
                          {keyword}
                          <button
                            type="button"
                            onClick={() => removeKeyword(key, keyword)}
                            className="text-terra-600 hover:text-terra-500 leading-none"
                            aria-label={`Remove ${keyword}`}
                          >
                            ×
                          </button>
                        </span>
                      ))}
                    </div>
                  </div>
                )
              })}
              <div className="flex items-center gap-2 mt-4">
                <input
                  type="text"
                  value={keywordInput}
                  onChange={(e) => setKeywordInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault()
                      addKeyword()
                    }
                  }}
                  placeholder="Add a keyword and press Enter"
                  className="bg-white border border-hairline rounded px-3 py-1.5 text-sm text-ink flex-1"
                />
                <button
                  type="button"
                  onClick={addKeyword}
                  className="bg-paper-2 hover:bg-terra-100 text-ink border border-hairline text-sm px-3 py-1.5 rounded"
                >
                  Add
                </button>
                <button
                  type="button"
                  onClick={saveKeywords}
                  disabled={savingKeywords}
                  className="bg-sage-600 hover:bg-sage-500 text-paper text-sm px-3 py-1.5 rounded disabled:opacity-40"
                >
                  {savingKeywords ? 'Saving...' : 'Save keywords'}
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}