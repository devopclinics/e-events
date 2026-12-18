# Shared invitation reviews

Open **Messaging → Invitation requests → Share review access** for the selected event. Choose **Create protected review link**. Copy the link and share the six-digit PIN separately with the event planners. Neither enabling the link nor resetting the PIN approves requests or sends messages.

The planner opens the link without a Festio account, enters their name and PIN, and sees only this event's invitation requests. Search names/phones, filter by status, view saved form answers, select one or multiple pending requests, then confirm **Approve & invite by SMS** or **Decline**.

Approval uses the same transaction and SMS scheduling path as the signed-in organizer screen. It creates or matches the invited guest and queues the personal invitation once; it does not complete RSVP, reserve a place, issue admission or bypass capacity/waiting-list rules. Decline sends no SMS. Guest-list and request screens show the same saved records.

## Controls and access

- Links expire after 30 days. Expired links can be re-enabled with a new PIN.
- Review sessions last up to eight hours and use an HttpOnly, SameSite=Strict cookie scoped to the link path; TLS sessions also use Secure.
- PINs use salted scrypt hashes; session secrets are hashed at rest. Only a newly generated PIN is returned to the organizer.
- PIN attempts are rate limited and subject to a durable per-link lockout. Ten bad attempts lock the PIN for 15 minutes; an administrator can reset it.
- Resetting the PIN, disabling the link or changing its authorizer invalidates existing sessions. Reviewer-provided names, decisions and request IDs are recorded in shared review history.
- The authorizer must retain active guest-management access. Approval and unlock also recheck messaging permission. Event state and invitation-only registration remain enforced.
- The page and APIs use no-store/no-referrer/noindex headers. The page uses a hashed-script/style Content Security Policy and cannot be framed.
- Link access does not include the full guest list, personal registration links/QR passes, event settings, request-form configuration or other events.

Share only within the event team. Reviewers cannot create additional review links or reset the PIN from the shared page. Organizer controls remain in the signed-in event workspace.
