# Staff awaiting names or contact details

Name-only and phone-only planning records are stored under the owning event's
`setup_preferences.junior_pending_staff`. They have their own UUID and version,
and do not create User, Membership, EventUser, JuniorVolunteerProfile, access
grants, guests or invitation records.

Junior Platform Team shows them in Awaiting contact details. Administrators
can create, update and remove them. A name or phone is required for a planning
record; a name and valid email are required before sign-in access can activate.
Phone numbers use E.164. Adding an email uses the existing canonical team
provisioning service. An email already assigned to a different record in the
same event is rejected without overwriting that person's name or permissions.

All mutations use the existing event lock, administrator check, event-scoped
lookups and audit. Creation uses the standard request-id/fingerprint mechanism;
updates and deletion require a current version. Contact updates, activation
and removal never queue invitations. Organizers send invitations separately
from the active team roster. Pending UUIDs are not selectable as message or
shift recipients and do not count as active staff in attendance reports.

The Team heading includes active plus pending records; the subtitle keeps the
active teacher/volunteer counts and the pending count distinct. Other events
retain an empty list until an administrator creates planning records.
