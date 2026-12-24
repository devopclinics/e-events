# JP name tags

In Juniors → Children, use **Print name tags** in the roster footer. Search/filter first to limit the available batch, or leave the roster unfiltered to select from all children accessible to your staff role. **Select all shown** selects the listed records. In an individual child record, use **Print name tag**.

Name and participant ID are included. Classroom/group and the existing child badge QR are optional. Select **Download PDF** for advance printing or transfer to another device. **Print** opens the PDF in a new tab and requests the browser PDF print dialog. If the popup is blocked, the PDF is downloaded instead. Device/browser support determines whether the native print dialog opens automatically; the PDF viewer's Print action remains available.

The PDF contains one 100 × 62 mm page per child, designed for a Brother QL-820NWB with a 62 mm continuous roll and 100 mm cut length. Configure that media in the printer driver and print at actual size / 100%, without fitting to Letter/A4. Other roll sizes need a matching layout. The browser device must have a supported printer connection or send the downloaded PDF to a configured print station. Universal direct printing and silent printing are not provided by the browser workflow.

Current child details and existing QR images are read through the existing authorized child-detail endpoint at generation time. No admission, movement or message is created by printing. Medical and guardian contact details are excluded. A missing participant ID is explicitly labeled; no ID is invented. A missing QR blocks generation when QR is selected.

Verification: `node tests/junior-name-tags.test.mjs` runs Chromium and WebKit at phone/desktop widths. `JP_TAG_BROWSERS=chromium` restricts execution when WebKit system dependencies are unavailable. `JP_TAG_PDF=/absolute/output.pdf` also writes a synthetic sample. Physical printer setup, roll dimensions and output still require an on-device sample test.
