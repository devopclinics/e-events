import { useState } from 'react'

export default function InvitationContactAccess({ event }) {
  const [contact, setContact] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  async function submit(e) {
    e.preventDefault()
    if (busy) return
    setBusy(true); setError(''); setMessage('')
    try {
      const response = await fetch(`/api/invite/${encodeURIComponent(event.id)}/invitation-access`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ contact: contact.trim() }),
      })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : 'Could not request your invitation. Please try again.')
      setMessage(data.message)
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  return <section className="rounded-3xl border border-slate-200 bg-white p-6 text-left" aria-labelledby="invitation-access-title">
    <p className="text-xs font-bold uppercase tracking-widest text-emerald-700">Your invitation</p>
    <h2 id="invitation-access-title" className="mt-2 text-2xl font-bold text-slate-800">Find your invitation</h2>
    <p className="mt-3 text-sm leading-relaxed text-slate-600">Registration is by invitation only. Enter the phone number or email address on your invitation to receive your personal registration link.</p>
    {message ? <div className="invitation-delivery-confirmation mt-5 rounded-2xl bg-emerald-50 p-4" role="status"><h3 className="text-2xl font-extrabold text-emerald-900">Check your messages or email</h3><p className="mt-3 text-base font-semibold leading-relaxed text-emerald-900">{message}</p><button type="button" className="mt-4 font-semibold underline" onClick={() => setMessage('')}>Try another phone or email</button></div> : <form className="mt-5" onSubmit={submit}>
      <label htmlFor="invitation-contact" className="block text-sm font-bold text-slate-800">Invited phone number or email</label>
      <input id="invitation-contact" type="text" autoComplete="on" required maxLength={255} value={contact} disabled={busy} onChange={e => setContact(e.target.value)} placeholder="+1 832 555 0123 or you@example.com" className="mt-2 block w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-base text-slate-900" />
      <p className="mt-2 text-xs text-slate-500">Use the country code for numbers outside the US or Canada. By requesting a link by phone, you agree to receive a text with your access link. Message and data rates may apply.</p>
      <button type="submit" disabled={busy} className="mt-5 w-full rounded-xl bg-emerald-900 px-5 py-3 font-bold text-white disabled:opacity-60">{busy ? 'Requesting your link…' : 'Send my registration link'}</button>
    </form>}
    {error && <p role="alert" className="mt-4 text-sm text-red-700">{error}</p>}
    <p className="mt-5 text-xs leading-relaxed text-slate-500">Already have your personal invitation link? Open it to continue. Not on the list or need help? Contact the organizer.</p>
  </section>
}
