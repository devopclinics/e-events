# Guest name tags

In **Guests**, choose **Print name tags**. Inside a guest's details, **Print name tag** selects that person only. An event-specific printing page is also available at `/guest-name-tags?event={event_id}`; it requires the usual Festio login and guest-export permissions.

Only confirmed, non-test guests with an assigned table and a complete name are available. Choose a table, optionally search by name, select individual guests or **Select all shown**, then choose **Print** or **Download PDF**. Changing the table clears the selection. The table list and guest names are read through the minimal read-only name-tag endpoint guarded by the existing Export guest data permission.

The generator reads current records again before preparing any PDF and immediately before releasing it for print/download. If a selected guest is removed, declines, loses their table, changes name/table, or the event's printed title/date changes, generation stops and the list refreshes for review. It does not silently print stale details or substitute preview names. Seat-number-only changes do not require a new name/table-code tag.

Both layouts use an 85.6 × 53.98 mm card face:

- **A · Name first** — large name above the table-code band (default).
- **B · Table code first** — larger table-code band above the name.

The approved design prints the event heading/date, full name and saved table code. It does not add the word TABLE, gender/direction labels, contact information, seat numbers or QR codes. The fictional on-screen sample is labelled and never included in downloaded tags. Event names containing a centre dot use the final segment as the heading and preceding text as the footer; otherwise the event name is the heading. Dates follow the event timezone.

**Brother 62 mm roll** is the default: each PDF page is 85.6 × 62 mm with the standard card face centred and dotted trim guides. Choose 62 mm roll stock, an 85.6 mm cut length and actual size / 100%. **Exact ID card** exports 85.6 × 53.98 mm pages for matching media. All artwork is black-only; no red stock is required.

Print opens a PDF in a new tab and requests its print dialog. A blocked popup falls back to a PDF download with an explanation. Direct printing needs a device/browser with a supported printer connection; PDF download supports transfer to a print station. No physical printer is exercised by browser/PDF tests.

Generation uses read-only requests. It does not change table assignments, RSVP, check-in, consent or messaging. Junior Platform keeps its existing, separate name-tag workflow and badge rules.

`GUEST_TAG_BROWSERS=chromium node tests/guest-name-tags.test.mjs` runs the phone/desktop Chromium suite; omit the variable to include WebKit when its system libraries are available. `GUEST_TAG_ARTIFACT_DIR` saves fictional screenshots and sample PDFs.
