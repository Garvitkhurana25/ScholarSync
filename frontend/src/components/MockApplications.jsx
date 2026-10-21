import { useState } from 'react';

export function MockScholarshipForm() {
  const [status, setStatus] = useState('');

  const handleSubmit = (e) => {
    e.preventDefault();
    setStatus('Application Submitted Successfully!');
  };

  return (
    <div className="max-w-md mx-auto mt-10 p-6 border rounded-lg shadow-sm bg-white">
      <h2 className="text-xl font-bold mb-4">External Portal: State Scholarship</h2>
      <form onSubmit={handleSubmit} className="space-y-4">
        <input id="applicant-name" type="text" placeholder="Full Legal Name" className="w-full border p-2 rounded" required />
        <input id="applicant-email" type="email" placeholder="University Email" className="w-full border p-2 rounded" required />
        <input id="applicant-gpa" type="number" step="0.01" placeholder="Current GPA" className="w-full border p-2 rounded" required />
        <button id="submit-scholarship" type="submit" className="w-full bg-green-600 text-white p-2 rounded hover:bg-green-700">Submit Application</button>
      </form>
      {status && <p className="mt-4 text-green-600 font-bold" id="success-message">{status}</p>}
    </div>
  );
}

export function MockInternshipForm() {
  const [status, setStatus] = useState('');

  const handleSubmit = (e) => {
    e.preventDefault();
    setStatus('Internship Application Received!');
  };

  return (
    <div className="max-w-md mx-auto mt-10 p-6 border rounded-lg shadow-sm bg-white">
      <h2 className="text-xl font-bold mb-4">External Portal: TechCorp Internship</h2>
      <form onSubmit={handleSubmit} className="space-y-4">
        <input name="first_name" type="text" placeholder="First Name" className="w-full border p-2 rounded" required />
        <input name="last_name" type="text" placeholder="Last Name" className="w-full border p-2 rounded" required />
        <input name="github_link" type="url" placeholder="GitHub Profile URL" className="w-full border p-2 rounded" required />
        <button name="apply_btn" type="submit" className="w-full bg-blue-600 text-white p-2 rounded hover:bg-blue-700">Apply Now</button>
      </form>
      {status && <p className="mt-4 text-blue-600 font-bold" id="success-message">{status}</p>}
    </div>
  );
}