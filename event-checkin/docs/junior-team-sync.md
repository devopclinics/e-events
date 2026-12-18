# Junior Platform team sync

Open **Festio Juniors → Team → Team sync**. This is separate from participant, outing and shift sources.

1. Paste a Google Sheet link containing the correct tab `gid`. Give it a label, then choose **Connect & preview**. The existing grouped JP team sheet is supported directly; a separate tab is optional.
2. Review **New**, **Review contact**, **Needs attention** and **Matches**. New valid identities are selected by default. Existing contacts are never selected by default.
3. Confirm the selected people, then choose **Apply reviewed people**. Imports send no invitations. New staff have only their guide and own shifts until an administrator assigns permissions or groups.
4. Turn on **Continuous checks** to check the tab every 60 seconds. Turn on **Auto-add valid new people only** to quietly add future valid new identities. Existing changes continue to need review.
5. Send welcome invitations separately from the Team directory when ready.

## Template

Download a CSV template in **Template & file upload**. Columns:

| Column | Meaning |
| --- | --- |
| Name | Required full name |
| Email | Required, separate sign-in email per person |
| Phone | Optional; include country code for international numbers |
| Staff type | Teacher or Volunteer; this is a designation, not access |
| Team | Optional source label; does not assign a Festio group |

A file upload is reviewed once. A connected Google Sheet is checked continuously when enabled. Disconnect the sheet before uploading a file; disconnecting never removes staff.

## Protection rules

- Source roles, access-granted columns and source team labels cannot grant permissions, classroom assignments, group membership or shifts.
- Existing contact changes need an explicit reviewed selection. Updating a phone clears saved channel permissions for that profile.
- Missing source rows never remove staff. Previously linked but removed staff are not recreated automatically.
- Shared phone numbers are not an identity match. Ambiguous new identities and reused sign-in emails are held for manual review.
- Duplicate teacher and volunteer rows with the same identity are combined; teacher designation takes precedence.
- Incomplete rows do not create pending staff or overwrite existing pending records.
- A failed read keeps the last snapshot. Auto-add rechecks the connecting administrator's access before making changes.
- Requests are event scoped, audited and idempotent. A changed sheet or saved roster invalidates the reviewed preview.
