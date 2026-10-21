import { Link } from 'react-router-dom'

const ROWS = [
  ['name', 'Name'],
  ['email', 'Email'],
  ['phone', 'Phone'],
  ['location', 'Location'],
  ['university', 'University'],
  ['degree', 'Degree'],
  ['graduation_year', 'Graduation year'],
  ['github', 'GitHub'],
  ['linkedin', 'LinkedIn'],
  ['portfolio', 'Portfolio'],
]

// Shows only the last digits of the phone number.
function maskPhone(phone) {
  if (!phone) return ''
  return phone.length <= 4 ? phone : `${'•'.repeat(phone.length - 4)}${phone.slice(-4)}`
}

export default function CandidateInformation({ candidate, showEdit = true }) {
  if (!candidate) return null
  return (
    <div>
      <dl className="grid gap-x-8 gap-y-2 sm:grid-cols-2">
        {ROWS.map(([key, label]) => {
          const value = key === 'phone' ? maskPhone(candidate[key]) : candidate[key]
          return (
            <div key={key} className="flex gap-3 text-sm">
              <dt className="w-32 shrink-0 text-ink-400">{label}</dt>
              <dd className={`min-w-0 break-words ${value ? 'text-ink' : 'text-rust-500'}`}>
                {value || 'Not set'}
              </dd>
            </div>
          )
        })}
        <div className="flex gap-3 text-sm sm:col-span-2">
          <dt className="w-32 shrink-0 text-ink-400">Skills</dt>
          <dd className="flex flex-wrap gap-1.5">
            {candidate.skills?.length
              ? candidate.skills.map((s) => (
                <span key={s} className="rounded-full border border-hairline bg-paper-2 px-2 py-0.5 text-xs text-ink-700">{s}</span>
              ))
              : <span className="text-rust-500">Not set</span>}
          </dd>
        </div>
        {(candidate.experience?.length > 0 || candidate.projects?.length > 0) && (
          <div className="flex gap-3 text-sm sm:col-span-2">
            <dt className="w-32 shrink-0 text-ink-400">From resume</dt>
            <dd className="text-ink-700">
              {candidate.experience?.length > 0 && <p>Experience: {candidate.experience.join(', ')}</p>}
              {candidate.projects?.length > 0 && <p>Projects: {candidate.projects.join(', ')}</p>}
            </dd>
          </div>
        )}
      </dl>
      {showEdit && (
        <Link to="/profile" className="mt-4 inline-block text-sm font-medium text-terra-400 hover:text-terra-500">
          Edit Profile →
        </Link>
      )}
    </div>
  )
}
