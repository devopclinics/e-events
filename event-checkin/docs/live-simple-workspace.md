# Simple Festio Live workspace

The default organizer Live entry now provides Prepare, Present and Answers,
with Before / During / After activity queues. Existing advanced tools remain at
`/live-redesign?advanced=1`; existing `tab` and `present` deep links retain their
previous behavior. Existing presenter links retain their previous console unless
opened with `workspace=1`.

## Preparing and running activities

A named empty draft is valid. The simple editor supports single/multiple choice,
rating, open text, word cloud, Q&A and quiz. A draft's prompt, options, private note
and availability are saved in one transaction. Nothing reaches guests until an
explicit Open or Publish. Publishing validates the question and creates its
question/options together. Published content is immutable in this workspace;
create a new draft for a different question. Revision checks reject stale edits.

Each activity is anonymous by default, with explicit optional per-submission names, and reuses Live's activity-specific
anonymous participant implementation. Guest participation/discovery do not expose
the private draft configuration or display token. The private answer and CSV
endpoints do not join registration identity/contact columns. Names are selected only when explicitly supplied for that submission. CSV values are escaped
against spreadsheet formulas. Historical identified activities remain accessible
through Advanced and are not silently relabeled as anonymous.

Dates use the event's IANA timezone. The worker opens/closes explicitly published
availability windows; it never schedules empty drafts. Submission paths enforce
the window even when the worker is delayed. Manual Open/Close cancels automatic
window control. Draft/published revisions are serialized with row locks.

Opening/closing responses does not change a projector. Screen commands target
only the operator-selected display, disable automatic following, and preserve
other channels. Reading answers and selecting another activity are private
operations. Open-text activity answers must be approved before featuring; hiding retracts its copies
from displays showing that exact response. Projector previews use observer mode
and do not claim a device slot. A published presentation run can also be selected
and operated from Present; full presentation editing remains in More tools.

## Anonymous parent and speaker questions

Team access can create a seven-day anonymous parent question link. The parent
form defaults to anonymous and offers an optional Include my name choice; it has no email, phone or guest registration field. It offers the event's
active speakers, All speakers, Participants and Event team, excluding moderators/facilitators from the named speaker list. An optional event preference `live_question_speaker_ids` can further restrict this list. Anonymous submissions discard any supplied name server-side; named submissions store only the name expressly entered. These submissions reuse the core
`SpeakerQuestion` inbox and create no Guest or attendance rows. Retries preserve
the submission ID. Inputs and active speaker ownership are checked server-side;
submissions are rate limited. Parent links remain usable after an event ends,
until expiry, but are unavailable for cancelled/blocked/disabled events.

The Answers view includes Speaker & parent questions. Every question enters the
answer queue immediately, without moderator review. Presenters and moderators
can show any question on a selected projector and mark it answered. Hiding it
from the projector keeps it in the queue. Core issues a short-lived signed
display authorization for the exact text/event; Live verifies it without a
synchronous core callback or a shared database. Simple Live Q&A also enters its
public question queue immediately; showing a question on the projector remains
an explicit action. Parent question queues load chronologically with pagination.

Existing GuestHub speaker questions remain anonymous by default. Setting the
existing event setup preference `speaker_questions_anonymous_only=true` also
forces anonymous storage server-side and removes the named-submission option in
GuestHub, while preserving other events' existing choice.

## Team access

- Organizer: current authorized event admin, including team-link creation.
- Presenter: prepare simple activities, read answers, run activities/programmes
  and displays; show questions and mark them answered without a review step.
- Moderator: read queues, approve/feature/hide responses; no activity creation.
- Speaker: create activities, edit their own or assigned unpublished drafts and read their
  anonymous results; read only questions addressed to explicitly assigned named
  speakers and mark those questions answered or unanswered. Control their own or assigned activities and the projector through scoped
  workspace actions, with no access to legacy staff APIs.

Speaker links carry a separate workspace-only identity kind, activity IDs and
named speaker IDs. The server enforces the scope; UI visibility does not grant
permissions. Expiry and the core link resolver remain authoritative. Parent
question links cannot be exchanged as staff links.

## Verification and release

Run core tests `test_live_parent_questions.py`, `test_speaker_questions.py` and
`test_engagement_join_codes.py`. Run the engagement suite; the new real-PostgreSQL
acceptance file requires `WORKSPACE_TEST_DATABASE_URL` pointing to a disposable
migrated database. Frontend helpers are covered by
`node --test src/components/live/simpleWorkspace.test.mjs`.

Browser acceptance should use isolated event data and real service requests:
empty draft, completed question, explicit opening, guest anonymity, private
answers, scheduled availability, named-speaker parent submission, moderation,
projector feature/hide, scoped links, and narrow phone layouts. Verify the
rendered projector, not only the API receipt. Rehearse venue Wi-Fi and physical
presenter/projector devices separately.

The development browser fixture is kept outside the application source and must
never be packaged as a production authentication implementation. Production
promotion uses the existing scoped image/GitOps process after review of the
isolated preview. No finalized event questions are required to review this flow.


### Optional names and large join QR

Migration `0012_optional_attribution.sql` adds nullable per-response and Q&A name
columns with no identity backfill. Anonymous participant keys remain separate
from registration identity even when a participant supplies a name. Every name
choice is explicit; existing anonymous submissions are not reidentified. The
survey final-submit step applies the chosen attribution to that draft, and
completed simple-workspace submissions reject late autosaves. Open-text activity
answers still require review before display; audience and parent questions do not. Exports and private queues distinguish provided
names from anonymous submissions.

The projector join dock is enlarged from 3.15 to 11 container-width units; the
dedicated Join / QR screen uses a large square, unrotated QR. Verify its final
image bounds at projector and phone aspect ratios and physically rehearse scan
range at the venue; screenshot checks do not establish a real camera distance.

### Presenter question desk

Presenter and moderator team links default to the parent/speaker queue; speaker links default to Prepare.
`view=answers&source=speaker` also opens it directly. The question desk hides
activity phases and the activity sidebar, gives question cards a prominent
Show on projector action, and keeps the selected screen preview beside the queue.
On phones the preview starts collapsed. Search and answered/unanswered filters
apply to loaded questions; pagination and its scope remain visible. Other tabs
retain activity preparation, presentation and answer workflows.

### Parent question recipients

The parent form asks who should answer. A named speaker retains their speaker
ID; All speakers, Participants and Event team use a separate `recipient_type`
with no speaker ID. Existing questions default to `speakers`; the core schema
runner adds this non-null column with a server default. Recipient choice is
part of retry/idempotency validation. A participant or event-team question
cannot carry a speaker ID. Scoped speaker links retain their named-speaker
limits. The presenter queue filters and labels each recipient, and signed
display authorization preserves the recipient label on the projector.
Participants means the audience as a group; it does not identify or message
individual attendees. Submission creates no guest or registration.

### Editing prepared questions

Saved unpublished drafts remain directly editable. Prepare and Present expose
Edit as new draft for activities that have already been published or opened.
This reuses the authorized draft-creation API to copy the question, type, choices,
timing and notes into a new unpublished draft with a revised title. The original
activity, question IDs, answers and projector remain unchanged. Saving the revised
draft does not open responses. Scoped speakers can edit their own or assigned unpublished drafts and create revised copies of published activities they can access.

### QR welcome page

Broadcast QR links (`/l/:joinCode`) show an event welcome screen with the event
name and a primary Continue anonymously action. An optional display-name form is
collapsed initially. The anonymous action always sends an empty display name,
even if someone typed into the optional form; named entry requires its separate
submit action. The event-scoped anonymous session and device resume ID are
unchanged, and the existing guest activity experience opens after joining.
Personal pass links retain their existing path. The new public welcome endpoint
returns only the title of an enabled, non-cancelled event and applies the public
event communications policy; the short-code resolver contract is unchanged.

### Speaker-created activities

Speaker links can start without an assigned activity or named question queue.
New activities record the link subject as creator. The same link can list, edit
unpublished drafts and read answers for its own activities as well as explicitly
assigned activities. Another speaker link cannot access these activities unless
they are assigned to it; event and organization scope remain mandatory. Organizer
access is unchanged. Speaker links do not gain access to legacy staff APIs.

### Solo speaker operation

Speaker links can open/close their own or assigned activities, set up a projector,
and choose welcome, join, break, question and results scenes. Workspace display
controls validate the selected activity and question IDs against speaker scope,
clear automatic following and workflow assignments, and reject arbitrary result
snapshots or unrelated display settings. Whole-programme management remains with
the presenter/organizer. Speakers can select answers from their scoped activities
and show parent/audience questions addressed to their assigned named-speaker
queue. Question display proofs are bound to the exact requesting speaker link;
a speaker cannot reuse another operator's proof. Existing speaker links gain
these workspace controls without becoming legacy staff identities.
