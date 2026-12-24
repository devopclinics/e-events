# JP name tags

In Juniors → Children, click **Print name tags** beside **Find a junior** at the top of the roster. Inside a child record, use **Print name tag** for that child.

Choose any of the four approved layouts:

- **A · Name first:** large name, prominent classroom band and QR on the right.
- **B · Classroom first:** classroom header, name and prominent participant ID.
- **C · Clean outline:** outlined border/classroom with lighter solid coverage.
- **D · Portrait badge:** vertical card with a centred QR.

A sample preview updates as layout, colours and included details change. The preview uses clearly marked fictional details and an invalid preview QR. Downloaded tags use freshly read child details and their original badge QR; preview sample data is never substituted. Red and black is the default; **Black only** supports ordinary monochrome rolls. QR codes remain black in every design.

Choose a **Classroom**, then **Select all shown**, or tick individual children. **All classrooms** includes all children available to the current staff role. Switching classrooms clears the selection. The current roster classroom filter is preselected. Current classroom assignments are checked again during generation; a changed assignment stops that batch for review. Filenames include the layout letter and classroom.

## Paper and finished size

All four designs have the standard ID-card face: **85.60 × 53.98 mm**, or **53.98 × 85.60 mm** in portrait.

- **Brother 62 mm roll** is the default for the supplied QL-820NWB. PDF pages are 85.6 × 62 mm for A–C and 62 × 85.6 mm for D. The standard-size card face is centred on the roll with dotted trim guides. Set a 62 mm roll and 85.6 mm cut length, print at **actual size / 100%**, then trim the extra width to the guides.
- **Exact ID card** exports the card face without roll margins or trim guides. Use matching card media, a card printer or a separate print workflow.

For red-and-black printing on the Brother, load **DK-2251 Black/Red** stock and select **Black/Red** in the printer settings. The app supplies a red/black PDF; browser access does not silently change operating-system printer settings. Standard black-only stock cannot reproduce the red areas.

**Download PDF** supports advance printing or transfer to a print station. **Print** opens the PDF in a new tab and requests the PDF print dialog. If the popup is blocked, the PDF downloads instead. The browser device needs a supported printer connection for direct output.

Name and participant ID are always displayed. Classroom/group and QR are optional. A missing participant ID is explicitly labelled; no ID is invented. A missing QR blocks generation while the QR option is enabled. Guardians' contact information and medical details are excluded. Printing does not admit a child, record a movement or send a message; pickup checks remain required.

## Verification

`node tests/junior-name-tags.test.mjs` checks Chromium and WebKit at phone/desktop widths, all four previews, red/black and monochrome rendering, both paper profiles, PDF dimensions, real names/IDs, long/Unicode names, classroom filtering, stale-room rejection, popup fallback, missing QR recovery and nested dialogs. `JP_TAG_ARTIFACT_DIR` saves synthetic rendered cards/PDFs. `JP_TAG_BROWSERS=chromium` can limit the browser set; `JP_TAG_WEBKIT_EXECUTABLE` supports an existing configured WebKit runtime. Physical output still requires a sample on the supplied printer and stock.

## Renaming a classroom

Use **Juniors → Settings → Classrooms → Rename classroom** for an existing room.
Choose its current name, enter the new name, then select **Preview rename**.
Review the linked child, staff, shift, team-group, membership and inventory counts,
then select **Apply classroom rename**. Add another rename to apply related changes
in one transaction. Save or reset ordinary classroom-list edits before opening this tool.

Renaming updates current assignments and future unattended shifts. Name tags use the
updated child classroom automatically. Programme group mappings and managed team
membership baselines are updated together. The old full label becomes an event-local
schedule alias, so connected sheets, CSV imports and saved drafts resolve to the
current name without creating the old classroom again. Repeated renames retain the
alias chain. To use a previous name again, rename the current classroom back to it.

An existing destination requires explicit **Merge the existing empty duplicate
classroom** selection and must have no active assignments, schedule rows, staff
scopes, other programme-group mapping or outstanding inventory. This fixes an
accidentally added duplicate; it does not combine two occupied classrooms.

Finish pickup, staff checkout, pending handovers and outstanding stock returns first.
An in-flight reminder or queued staff message containing the old name also blocks
renaming. A stale preview must be reviewed again. Apply is audited and retryable
without duplicating updates or sending messages. Attendance, movement and inventory
transaction history, sent messages, child screening and guardian records are retained.
A classroom rename does not select children for special accommodation.
