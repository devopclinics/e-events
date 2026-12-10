# Before the Nikah — launch and series

The Compass website is opt-in through the public website content's
`readiness_compass` flag on the `modern-professional` family. Its fixed script
has a dedicated CSP hash. No participant data is collected by that script;
registration uses the native Festio RSVP endpoint and existing GuestHub.
Changing to another template restores that template's renderer and CSP.

The January 2, 2027 launch is free, 10:00 AM–4:30 PM America/Chicago, Houston.
Exact venue, facilitators and February–June dates remain unconfirmed. The ten
follow-on seminars are proposed themes, not scheduled event occurrences.
The launch's `setup_preferences.learning_series` records the series identity,
launch event and planned months without inventing dates or enrolling launch
participants into future sessions.

Registration uses one response per adult. Native RSVP settings require email,
allow optional phone, prohibit additional invitees, and use the welcome flow.
`registration_acknowledgements` in event setup names the exact event-owned
questions and accepted answers for age and educational-event conduct. Both
are enforced server-side. Missing/cross-event rule questions fail closed.
Photo permission, future messages and interest in later sessions are separate
optional answers. None is treated as affirmative when omitted or declined.
No private readiness scores or evaluator scoring keys are published.

The public invite projection exposes only `registration_profile=adult_learning`,
not the private setup metadata, so the native form uses Your details / Your
curiosity / Review and the Compass palette. Other RSVP flows retain their
existing labels and presentation.

Website content/publication remains owned by Festio's Website Studio and its
revision-controlled public-site service. Dates/timezone and venue derive from
the associated event. Update the launch event before publishing changed facts.
Final venue announcements and subsequent seminar invitations must use the
appropriate event/optional consent audiences. Registration-linked curiosity
answers are not anonymous; any anonymous evaluation is separate.


Audit follow-up: the public requirements projection exposes only the question ID,
accepted answer and guest-facing explanation. Declined eligibility displays an
inline message and blocks progression as well as server submission. The form
and review show the event's start and end time. Learning-series text questions
use multiline controls with explicit label wrapping.

The learning flow offers explicit Save draft, Resume saved draft and Delete
saved draft actions. Drafts are browser-local, event-scoped and expire after
seven days; expired records are removed on the next visit to the form. No draft
is restored automatically, emailed or sent to the registration API. Successful
registration deletes the stored copy. Saving requires an explicit guest action,
and the UI advises against saving personal answers on shared devices.
