from ..services.guest_demographics import normalize_gender, gender_answers
from ..services.guest_identity import imported_guest_alias
from ..auth import require_guest_export_access
import csv
import html
import io
import re
import uuid
import httpx
from collections import defaultdict
from datetime import datetime
from urllib.parse import urlparse
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, BackgroundTasks, Response, Body, Form
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import delete, select, func
from sqlalchemy.exc import IntegrityError
from ..database import get_db
from ..timeutil import to_event_local
from sqlalchemy import or_
from . import broadcast
from ..models import (
    AttendanceRecord,
    ConsentSignature,
    EventFormSubmission,
    EventConsentAuthority,
    EmailDeliveryEvent,
    Event,
    EventMessage,
    EventMessageDeliveryLog,
    EventMessageRead,
    EventMessageThread,
    ExperienceEvent,
    FeedbackSubmission,
    Guest,
    GuestProfileAudit,
    GuestExperienceProgress,
    GuestMenuChoice,
    Household,
    MessageCreditLedger,
    GuestShipment,
    GuestTag,
    GuestTagLink,
    RSVPAnswer,
    RSVPQuestion,
    ScanEvent,
    ScheduledCommunicationDelivery,
    SeatingTable,
    TableGroup,
    TicketType,
    User,
    EventUser,
    EventUserSection,
    EventReminderSend,
    GuestMealFulfillment,
    GuestMealService,
    GuestPushSubscription,
    InboundEmail,
    PushOutbox,
)
from ..schemas import GuestOut, GuestCreate, GuestUpdate, BulkAssignGroupRequest, ScanResult, ScanCheckoutRequest, WalkInRegister, HouseholdOut, HouseholdCreate, BulkAssignHouseholdRequest, GuestDuplicateGroup, MergeDuplicatesRequest
from ..auth import require_guest_manage_access, require_guest_view_access, require_official
from ..entitlements import assert_within_guest_cap, guest_limit, can_use_paid_channels, last_credit_ledger_id, reserve_message_credit
from ..channels import channels_for_flow
from services.qr_service import generate_qr_bytes
from services.email_service import send_invite_email, send_manual_invite_email, send_simple_email, build_calendar_attachment
from services.outbound_safety import recipient_allowed
from ..template_resolve import load_overrides, channel_text as template_channel_text, email_override as template_email_override, channel_text_or_default as template_channel_or_default, email_or_default as template_email_or_default
from services.templates import TEMPLATE_DEFS, build_context as build_template_context, render as render_message_template
from .scanner import (
    _experience_session_text,
    _experience_step_email_html,
    checkin_guard,
    perform_admission,
    perform_checkout,
    queue_admission_email,
    queue_consent_copy_email,
)
from services import messaging
from services.credit_ledger import send_with_credit_ledger
from ..services.session_access import attach_session_access
from ..services.experience import next_guest_steps, sync_guest_progress
from ..services.festiome_outbox import queue_guest_remove, queue_guest_sync
from ..services.webhook_outbox import queue_webhook_event

router = APIRouter()

_E164_RE = re.compile(r'^\+[1-9]\d{6,14}$')
# Strip everything except digits and leading '+'.
_PHONE_STRIP = re.compile(r'[^\d+]')

# Leading honorific/title, stripped repeatedly so a stacked "Shaykh Dr. X"
# normalizes the same as a plain "Dr. X" or "X" -- used only for the manual
# add-guest duplicate check below, not for display or storage.
_HONORIFIC_RE = re.compile(r'^(shaykh|sheikh|dr\.?|mr\.?|mrs\.?|ms\.?|prof\.?|rev\.?)\s+', re.IGNORECASE)


def _norm_person_name(s: str) -> str:
    s = re.sub(r'\s+', ' ', (s or '').strip())
    prev = None
    while prev != s:
        prev = s
        s = _HONORIFIC_RE.sub('', s)
    return s.lower()


def _normalize_phone(raw: str, default_country_code: str = "1") -> str | None:
    """Coerce a freeform phone string into E.164.

    Accepts: '+1 832-794-1707', '(832) 794-1707', '8327941707',
             '18327941707', '+18327941707'.
    Returns: '+18327941707' or None if the digits don't look like a valid number.

    `default_country_code` is used when the input has no '+' and looks like a
    local number. Defaults to US (1) — change if your event audience is elsewhere.
    """
    if not raw:
        return None
    cleaned = _PHONE_STRIP.sub('', raw.strip())
    if not cleaned:
        return None
    if cleaned.startswith('+'):
        candidate = cleaned
    elif cleaned.startswith('00'):
        # Some countries write international as 00<cc>... — treat as +<cc>...
        candidate = '+' + cleaned[2:]
    elif len(cleaned) == 10 and default_country_code == "1":
        # Bare US 10-digit number
        candidate = '+1' + cleaned
    elif len(cleaned) == 11 and cleaned.startswith('1') and default_country_code == "1":
        candidate = '+' + cleaned
    elif default_country_code == "1":
        # No '+' given and it doesn't cleanly match a 10-digit local number or an
        # 11-digit one carrying the '1' country code. For a US/Canada default
        # there is no safe way to guess what an extra/missing digit means — a
        # common source of this shape is a 10-digit number with one stray digit
        # appended by an exporting spreadsheet (e.g. "8327941707" -> "83279417070").
        # Guessing here would silently manufacture a "valid-looking" but wrong
        # E.164 number — sometimes a real number in an unrelated country, which
        # a provider then actually accepts, so the mistake never surfaces. Reject
        # instead so it shows up as an invalid-phone count at import time.
        return None
    else:
        # Could be a longer non-US number missing its + — assume international and prepend.
        candidate = '+' + cleaned
    return candidate if _E164_RE.match(candidate) else None

# A real browser UA is required: SharePoint Online's abuse filter
# rejects requests with bot-looking User-Agents (returns 401/403).
_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


def _cell_to_str(c) -> str:
    """Stringify one Excel/Sheets cell value for CSV text.

    openpyxl/xlrd read a numeric-formatted cell (phone numbers very commonly
    end up numeric, even unintentionally) as a Python int/float, not a string.
    A bare `str()` on an integer-valued float appends ".0" (e.g. 8503451754.0
    -> "8503451754.0"), and the phone normalizer strips non-digit characters
    before parsing — the "." disappears but its trailing 0 doesn't, silently
    turning a valid 10-digit number into an 11-digit one no different in shape
    from a genuinely malformed number. This is what actually produced the
    MBF Summit phone corruption incident (2026-08-29/30), not bad source data.
    """
    if c is None:
        return ""
    if isinstance(c, float) and c.is_integer():
        return str(int(c))
    return str(c)


def _rows_to_csv_text(rows: list) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    for row in rows:
        writer.writerow([_cell_to_str(c) for c in row])
    return out.getvalue()


def _xlsx_to_csv_text(raw: bytes) -> str:
    """Convert xlsx binary to CSV-like text. Guests are usually on the active
    sheet, but if that one's empty (a common export quirk — e.g. the active
    sheet is a summary/instructions tab) fall back to the first sheet that
    actually has rows, instead of silently importing nothing."""
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    rows = list(wb.active.iter_rows(values_only=True))
    if not rows:
        for ws in wb.worksheets:
            if ws is wb.active:
                continue
            rows = list(ws.iter_rows(values_only=True))
            if rows:
                break
    if not rows:
        raise HTTPException(400, "Excel file is empty")
    return _rows_to_csv_text(rows)


def _xls_to_csv_text(raw: bytes) -> str:
    """Convert legacy .xls (pre-2007 binary Excel) to CSV-like text."""
    import xlrd
    wb = xlrd.open_workbook(file_contents=raw)
    sheets = [wb.sheet_by_index(i) for i in range(wb.nsheets)]
    sheet = next((s for s in sheets if s.nrows > 0), None)
    if sheet is None:
        raise HTTPException(400, "Excel file is empty")
    rows = [sheet.row_values(i) for i in range(sheet.nrows)]
    return _rows_to_csv_text(rows)


def _decode_csv_bytes(raw: bytes, filename: str = "") -> str:
    name_lower = filename.lower()
    if name_lower.endswith(".xlsx") or raw[:4] == b"PK\x03\x04":
        return _xlsx_to_csv_text(raw)
    if name_lower.endswith(".xls") or raw[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return _xls_to_csv_text(raw)
    for enc in ("utf-8-sig", "utf-8", "latin-1", "cp1252"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    raise HTTPException(400, "Could not decode file — save it as UTF-8 CSV and try again")


def _google_sheets_csv_url(url: str) -> str | None:
    """Convert a Google Sheets share URL to a CSV export URL."""
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", url)
    if not m:
        return None
    sheet_id = m.group(1)
    gid_m = re.search(r"[?&]gid=(\d+)", url)
    gid = gid_m.group(1) if gid_m else "0"
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"


def _google_sheets_xlsx_url(url: str) -> str | None:
    """Whole-workbook xlsx export URL for a Google Sheets share URL.

    Unlike format=csv, this also works for .xlsx files that were uploaded to
    Drive but never converted to a native Google Sheet (their share links carry
    rtpof=true). For those, format=csv returns HTTP 400, so this is the fallback.
    """
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", url)
    if not m:
        return None
    return f"https://docs.google.com/spreadsheets/d/{m.group(1)}/export?format=xlsx"


def _normalize_excel_url(url: str) -> str:
    """For OneDrive / SharePoint / Dropbox URLs, rewrite the share link so it
    serves the raw file directly instead of an HTML viewer page — everything
    else is fetched as-is (see the text/html rejection in _fetch_sheet_csv for
    the practical signal that a link needs this)."""
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if any(h in host for h in ("1drv.ms", "onedrive.live.com", "sharepoint.com")):
        if "download=1" in url:
            return url
        sep = "&" if parsed.query else "?"
        return f"{url}{sep}download=1"
    if "dropbox.com" in host:
        # Dropbox share links default to dl=0 (viewer page); dl=1 forces a
        # direct download of the raw file.
        if "dl=1" in url:
            return url
        if "dl=0" in url:
            return url.replace("dl=0", "dl=1")
        sep = "&" if parsed.query else "?"
        return f"{url}{sep}dl=1"
    return url


async def _fetch_sheet_csv(url: str) -> tuple[bytes, str]:
    """Returns (raw_bytes, inferred_filename). Raises HTTPException(400) on failure."""
    google_url = _google_sheets_csv_url(url)
    fetch_url = google_url or _normalize_excel_url(url)

    try:
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=30,
            headers={"User-Agent": _BROWSER_UA, "Accept": "*/*"},
        ) as client:
            resp = await client.get(fetch_url)
            # Uploaded-but-unconverted .xlsx files (share links carry rtpof=true)
            # reject format=csv with HTTP 400. Retry as whole-workbook xlsx, which
            # the _decode_csv_bytes pipeline handles transparently.
            if resp.status_code == 400 and google_url:
                xlsx_url = _google_sheets_xlsx_url(url)
                if xlsx_url:
                    resp = await client.get(xlsx_url)
    except Exception as e:
        raise HTTPException(400, f"Failed to reach spreadsheet URL: {e}")

    if resp.status_code >= 400:
        raise HTTPException(
            400,
            f"Could not fetch spreadsheet (HTTP {resp.status_code}). "
            "Make sure sharing is set to 'Anyone with the link can view' and "
            "paste the OneDrive/Excel Share → Copy link URL (not the browser address-bar URL).",
        )

    content_type = resp.headers.get("content-type", "").lower()
    body = resp.content
    if "text/html" in content_type or body.lstrip()[:200].lower().startswith(b"<!doctype html"):
        raise HTTPException(
            400,
            "The link returned an HTML page instead of a file — sharing is probably restricted. "
            "Open the file in OneDrive/Excel, click Share → 'Anyone with the link can view', "
            "copy that link, and paste it here.",
        )

    fname = "sheet.csv"
    if "spreadsheetml" in content_type or "xlsx" in content_type or body[:4] == b"PK\x03\x04":
        fname = "sheet.xlsx"
    return body, fname


# Guest shipping-address columns (logistics add-on) — template and import
# must agree on these names since they map 1:1 onto Guest attributes.
_SHIP_COLS = ("ship_address1", "ship_address2", "ship_city", "ship_state",
              "ship_postal", "ship_country")


def _template_columns(event: Event) -> list[str]:
    """Importable columns for this event, driven by its enabled add-ons.
    Must stay in lockstep with what _process_csv understands."""
    cols = ["first_name", "last_name", "email", "phone", "rsvp_guest_type", "rsvp_relationship", "is_junior"]
    if event.venue_access_enabled:
        cols.append("ticket_type")
        cols.append("tags")
    if event.seating_enabled:
        cols.append("table_group")
    if event.logistics_enabled:
        cols.extend(_SHIP_COLS)
    return cols


# Sample row values. The example.com email doubles as the marker _process_csv
# uses to skip the row if the client forgets to delete it.
_TEMPLATE_SAMPLE = {
    "first_name": "Jane", "last_name": "Doe",
    "email": "jane@example.com", "phone": "+18325550100",
    "tags": "VIP; Press", "table_group": "VIP Tables",
    "ship_address1": "123 Main St", "ship_address2": "Apt 4B",
    "ship_city": "Houston", "ship_state": "TX",
    "ship_postal": "77002", "ship_country": "USA",
}


def _norm_header(h: str) -> str:
    """Normalize a CSV header: 'First Name', 'FIRST_NAME', 'first-name' →
    'first_name'. Lets clients use their own list without renaming columns."""
    return re.sub(r"[\s\-]+", "_", (h or "").strip().lower())


async def _process_csv(text: str, event_id: str, db: AsyncSession, *, dry_run: bool = False, source_sync: bool | str = False):
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    reader = csv.DictReader(io.StringIO(text))
    fields = {_norm_header(f) for f in (reader.fieldnames or [])}
    missing = {'first_name', 'last_name'} - fields
    if missing:
        raise HTTPException(
            400,
            f"CSV is missing required columns: {', '.join(sorted(missing))}. "
            "Expected header: first_name,last_name,email,phone "
            "(case/spacing doesn't matter; email is optional)"
        )

    # Add-on columns (matching the downloadable template) are honored only when
    # the event has the feature enabled — extra columns are otherwise ignored.
    # Serialize source imports with RSVP corrections and approved cleanup.
    event = await db.scalar(select(Event).where(Event.id == event_id).with_for_update().execution_options(populate_existing=True))
    source_sync = bool(source_sync is True or (isinstance(source_sync, str) and event and event.source_url and source_sync.strip() == event.source_url.strip()))
    want_ticket = bool(event and event.venue_access_enabled) and "ticket_type" in fields
    want_shipping = bool(event and event.logistics_enabled) and "ship_address1" in fields
    want_tags = bool(event and event.venue_access_enabled) and "tags" in fields
    # Table-group assignment: any of these header aliases maps a guest to a group
    # (auto-creating the group if it doesn't exist yet).
    _GROUP_HEADERS = ("table_group", "table_tag", "assigned_table_tag")
    want_groups = bool(event and event.seating_enabled) and any(h in fields for h in _GROUP_HEADERS)
    group_id_by_key: dict[str, str] = {}        # tag/name (lower) → existing group id
    new_groups_by_key: dict[str, "TableGroup"] = {}  # created this run
    groups_assigned = groups_created = 0
    if want_groups:
        for grp in (await db.execute(select(TableGroup).where(TableGroup.event_id == event_id))).scalars():
            group_id_by_key[grp.tag.strip().lower()] = grp.id
            group_id_by_key.setdefault(grp.name.strip().lower(), grp.id)

    def _ensure_group_key(row: dict) -> str | None:
        """Return the lowercased group key for a row's table-group cell,
        auto-creating the group object on first sight. None when no cell set."""
        nonlocal groups_created
        cell = ""
        for h in _GROUP_HEADERS:
            cell = (row.get(h) or "").strip()
            if cell:
                break
        if not cell:
            return None
        key = cell.lower()
        if key not in group_id_by_key and key not in new_groups_by_key:
            grp = TableGroup(event_id=event_id, name=cell, tag=cell)
            db.add(grp)
            new_groups_by_key[key] = grp
            groups_created += 1
        return key

    want_parent=bool(fields & {'parent_name','parent_phone','parent_sms_permission','invitee_agrees_to_parent_contact'})
    parent_rows=[]
    ambiguous_parent_rows=0
    invalid_guest_ids=0
    pending_groups: list[tuple["Guest", str]] = []  # (guest, group key) resolved post-flush
    tt_by_name: dict[str, str] = {}
    if want_ticket:
        tts = (await db.execute(
            select(TicketType).where(TicketType.event_id == event_id)
        )).scalars().all()
        tt_by_name = {t.name.strip().lower(): t.id for t in tts}

    # Tag-based classification: resolve names to ids (auto-creating new tags),
    # and track existing links so re-imports don't duplicate.
    tag_id_by_name: dict[str, str] = {}            # existing tags → real id
    new_tag_by_name: dict[str, "GuestTag"] = {}    # created this run (id after flush)
    existing_links: set[tuple[str, str]] = set()
    pending_tags: list[tuple["Guest", list[str]]] = []   # (guest_obj, [name_key])
    tags_assigned = tags_created = 0
    if want_tags:
        for t in (await db.execute(select(GuestTag).where(GuestTag.event_id == event_id))).scalars():
            tag_id_by_name[t.name.strip().lower()] = t.id
        existing_links = set((await db.execute(
            select(GuestTagLink.guest_id, GuestTagLink.tag_id)
            .join(GuestTag, GuestTag.id == GuestTagLink.tag_id)
            .where(GuestTag.event_id == event_id))).all())

    def _resolve_tag_keys(cell: str) -> list[str]:
        """Return normalized tag name-keys for a row, auto-creating new tags
        (ids assigned at the later flush)."""
        nonlocal tags_created
        keys: list[str] = []
        for raw in re.split(r"[;,]", cell or ""):
            nm = raw.strip()
            if not nm:
                continue
            key = nm.lower()
            if key not in tag_id_by_name and key not in new_tag_by_name:
                tag = GuestTag(event_id=event_id, name=nm)
                db.add(tag)
                new_tag_by_name[key] = tag
                tags_created += 1
            if key not in keys:
                keys.append(key)
        return keys

    # Plan cap: bulk import must respect the same limit as single-add/RSVP.
    cap = guest_limit(event) if event else None
    current_count = 0
    if cap is not None:
        current_count = await db.scalar(
            select(func.count(Guest.id)).where(Guest.event_id == event_id)
        ) or 0

    source_new_guests = []
    source_existing_phones = []
    if source_sync and event and event.source_auto_invite_sms:
        source_existing_phones = list((await db.scalars(select(Guest.phone).where(Guest.event_id == event_id))).all())
    real_added = 0
    added = skipped = invalid_phones = backfilled_phones = 0
    tickets_assigned = addresses_added = sample_rows = over_cap = 0
    unknown_tickets: set[str] = set()
    for raw_row in reader:
        row = {_norm_header(k): (v or "") for k, v in raw_row.items() if k is not None}
        email = row.get("email", "").strip().lower()
        first = row.get("first_name", "").strip()
        last = row.get("last_name", "").strip()
        if not first and not last:
            skipped += 1
            continue
        # The sample row shipped in the template uses a reserved example.com
        # address — skip it so an undeleted sample never becomes a guest.
        if email.endswith("@example.com"):
            sample_rows += 1
            continue

        phone_raw = row.get("phone", "").strip()
        normalized_phone: str | None = None
        if phone_raw:
            normalized_phone = _normalize_phone(phone_raw)
            if normalized_phone is None:
                invalid_phones += 1

        ticket_type_id: str | None = None
        if want_ticket:
            tt_name = (row.get("ticket_type") or "").strip()
            if tt_name:
                ticket_type_id = tt_by_name.get(tt_name.lower())
                if ticket_type_id is None:
                    unknown_tickets.add(tt_name)

        ship: dict[str, str | None] = {}
        if want_shipping and (row.get("ship_address1") or "").strip():
            ship = {c: (row.get(c) or "").strip() or None for c in _SHIP_COLS}

        row_tag_keys = _resolve_tag_keys(row.get("tags", "")) if want_tags else []
        row_group_key = _ensure_group_key(row) if want_groups else None

        # Deduplicate on first_name + last_name only (case-insensitive). Email is
        # NOT part of the key: spreadsheet re-syncs that change/add an email used
        # to create duplicate guests (count inflation). Email is treated as a
        # backfill field instead. (ported from prod)
        matched_alias=False
        imported_id=(row.get('guest_id') or '').strip() if want_parent else ''
        if imported_id:
            existing=await db.scalar(select(Guest).where(Guest.event_id==event_id,Guest.id==imported_id))
            if not existing:
                invalid_guest_ids+=1
                skipped+=1
                continue
        else:
            existing = (await db.execute(
                select(Guest).where(
                    Guest.event_id == event_id,
                    func.lower(Guest.first_name) == first.lower(),
                    func.lower(Guest.last_name) == last.lower(),
                )
            )).scalars().first()
            if existing is None:
                existing = await imported_guest_alias(db, event_id, first, last, normalized_phone)
                matched_alias=bool(existing)
        if existing:
            if not existing.gender:
                existing.gender = normalize_gender(row.get("gender"))
            # Backfill missing fields on re-import — useful when the source spreadsheet
            # now has an email/phone that was blank on the first import.
            if not existing.email and email:
                existing.email = email
            if not existing.phone and normalized_phone:
                existing.phone = normalized_phone
                backfilled_phones += 1
            if ticket_type_id and not existing.ticket_type_id:
                existing.ticket_type_id = ticket_type_id
                tickets_assigned += 1
            if ship and not existing.ship_address1:
                for c in _SHIP_COLS:
                    setattr(existing, c, ship[c])
                addresses_added += 1
            if row_tag_keys:
                pending_tags.append((existing, row_tag_keys))
            if row_group_key and not existing.assigned_table_group_id:
                pending_groups.append((existing, row_group_key))
            if want_parent:
                # Ambiguous duplicate names cannot safely identify an adult's parent.
                matches=await db.scalar(select(func.count(Guest.id)).where(Guest.event_id==event_id,func.lower(Guest.first_name)==first.lower(),func.lower(Guest.last_name)==last.lower()))
                if imported_id or matched_alias or matches==1:parent_rows.append((existing,row))
                elif any(k in row for k in ('parent_name','parent_phone','parent_sms_permission','invitee_agrees_to_parent_contact')):ambiguous_parent_rows+=1
            skipped += 1
            continue

        if cap is not None and current_count >= cap:
            over_cap += 1
            continue
        g = Guest(
            is_test=(event.is_test is True or row.get("is_test", "").strip().lower() in {"1", "yes", "true"}),
            event_id=event_id,
            first_name=first,
            last_name=last,
            gender=normalize_gender(row.get("gender")),
            email=email or None,
            phone=normalized_phone,
            ticket_type_id=ticket_type_id,
            rsvp_guest_type=row.get("rsvp_guest_type", "").strip() or None,
            rsvp_relationship=row.get("rsvp_relationship", "").strip() or None,
            is_junior=row.get("is_junior", "").strip().lower() in {"1", "yes", "true"} or row.get("rsvp_guest_type", "").strip().lower() in {"child", "minor", "junior"},
            **ship,
        )
        db.add(g)
        if want_parent:parent_rows.append((g,row))
        if source_sync:
            source_new_guests.append(g)
        added += 1
        if g.is_test is False:
            real_added += 1
        current_count += 1
        if ticket_type_id:
            tickets_assigned += 1
        if ship:
            addresses_added += 1
        if row_tag_keys:
            pending_tags.append((g, row_tag_keys))
        if row_group_key:
            pending_groups.append((g, row_group_key))

    # Insert guests + any new tags first (assigns their ids), then the
    # guest↔tag links (FK-safe, deduped against pre-existing links).
    if want_tags:
        await db.flush()
        for guest, keys in pending_tags:
            for key in keys:
                tid = tag_id_by_name.get(key) or new_tag_by_name[key].id
                if (guest.id, tid) not in existing_links:
                    db.add(GuestTagLink(guest_id=guest.id, tag_id=tid))
                    existing_links.add((guest.id, tid))
                    tags_assigned += 1

    # Resolve table-group keys to ids (after flush so newly-created groups have
    # ids) and stamp each guest's single group FK.
    if want_groups:
        await db.flush()
        for guest, key in pending_groups:
            gid = group_id_by_key.get(key) or (new_groups_by_key[key].id if key in new_groups_by_key else None)
            if gid:
                guest.assigned_table_group_id = gid
                groups_assigned += 1

    parent_result={}
    if parent_rows:
        from ..services.parent_reminders import sync_rows as sync_parent_rows
        await db.flush()
        parent_result={k:v for k,v in (await sync_parent_rows(db,event_id,parent_rows)).items() if v}

    if source_sync and event and event.source_auto_invite_sms and source_new_guests:
        from ..services.source_invitations import queue_new_contacts
        await db.flush()
        await queue_new_contacts(db, event, source_new_guests, source_existing_phones)
        await db.flush()
    if dry_run:
        await db.rollback()
    else:
        if real_added:
            from ..services.marketing_client import capture_event_outcome
            await capture_event_outcome(db, event, "guest_imported", event.id, use_case="guest_list")
        await db.commit()
    result = {"added": added, "skipped": skipped, **parent_result}
    if ambiguous_parent_rows:result["ambiguous_parent_rows"]=ambiguous_parent_rows
    if invalid_guest_ids:result["invalid_guest_ids"]=invalid_guest_ids
    if backfilled_phones:
        result["backfilled_phones"] = backfilled_phones
    if invalid_phones:
        result["invalid_phones"] = invalid_phones
        result["phone_note"] = "Phones with invalid format were cleared (must be E.164 e.g. +447911123456)"
    if tickets_assigned:
        result["ticket_types_assigned"] = tickets_assigned
    if addresses_added:
        result["addresses_added"] = addresses_added
    if tags_assigned:
        result["tags_assigned"] = tags_assigned
    if tags_created:
        result["tags_created"] = tags_created
    if groups_assigned:
        result["table_groups_assigned"] = groups_assigned
    if groups_created:
        result["table_groups_created"] = groups_created
    if unknown_tickets:
        result["unknown_ticket_types"] = sorted(unknown_tickets)
        result["ticket_note"] = (
            "Unknown ticket types were ignored — create them in the Access tab "
            "(or download a fresh template), then re-import to assign."
        )
    if sample_rows:
        result["sample_rows_skipped"] = sample_rows
    if over_cap:
        result["over_cap"] = over_cap
        result["cap_note"] = (
            f"This event's plan allows up to {cap} guests — {over_cap} row(s) "
            "were not imported. Upgrade with an Event Pass to add more."
        )
    return result


def import_warning_summary(result: dict) -> str | None:
    """One-line human-readable warnings from a _process_csv result — shown in
    the sync-status UI so background sheet syncs don't swallow problems."""
    parts = []
    if result.get("over_cap"):
        parts.append(result["cap_note"])
    if result.get("unknown_ticket_types"):
        parts.append("Unknown ticket types ignored: " + ", ".join(result["unknown_ticket_types"]))
    if result.get("invalid_guest_ids"):
        parts.append(f"{result['invalid_guest_ids']} row(s) skipped because guest_id does not belong to this event")
    if result.get("ambiguous_parent_rows"):
        parts.append(f"{result['ambiguous_parent_rows']} parent row(s) need an exact invitee match; use the parent contact CSV with guest IDs")
    if result.get("invalid_parent_phones"):
        parts.append(f"{result['invalid_parent_phones']} parent phone(s) invalid; parent messaging disabled for those rows")
    if result.get("invalid_phones"):
        parts.append(f"{result['invalid_phones']} phone(s) had an invalid format and were left blank")
    return " · ".join(parts) or None


@router.get("/{event_id}/guests/template")
async def download_guest_template(event_id: str, fmt: str = "xlsx", db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_manage_access)):
    """Downloadable guest-list template. Columns reflect the event's enabled
    add-ons (ticket_type for venue access, ship_* for logistics), so what the
    client fills in is exactly what upload / URL import / live sync ingest."""
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    if fmt not in ("csv", "xlsx"):
        raise HTTPException(400, "fmt must be csv or xlsx")

    cols = _template_columns(event)
    tt_names: list[str] = []
    if event.venue_access_enabled:
        tt_names = list((await db.execute(
            select(TicketType.name).where(TicketType.event_id == event_id)
            .order_by(TicketType.sort_order, TicketType.name)
        )).scalars())
    # Existing table-group names — offered as an Excel dropdown so clients pick a
    # real group instead of free-typing (new names still auto-create on import).
    tg_names: list[str] = []
    if event.seating_enabled:
        tg_names = list((await db.execute(
            select(TableGroup.name).where(TableGroup.event_id == event_id).order_by(TableGroup.name)
        )).scalars())
    sample = {**_TEMPLATE_SAMPLE,
              "ticket_type": tt_names[0] if tt_names else "",
              "table_group": tg_names[0] if tg_names else _TEMPLATE_SAMPLE.get("table_group", "")}
    sample_row = [sample.get(c, "") for c in cols]

    if fmt == "csv":
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(cols)
        writer.writerow(sample_row)
        return Response(
            out.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="guest-template.csv"'},
        )

    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Guests"
    ws.append(cols)
    for i, col in enumerate(cols, 1):
        cell = ws.cell(row=1, column=i)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="0F766E")
        ws.column_dimensions[get_column_letter(i)].width = max(len(col) + 4, 16)
    ws.append(sample_row)
    for i in range(1, len(cols) + 1):
        ws.cell(row=2, column=i).font = Font(italic=True, color="94A3B8")
    ws.freeze_panes = "A2"

    if tt_names and "ticket_type" in cols:
        # Names live on a hidden sheet and the dropdown references the range —
        # unlike an inline list, this survives commas in names and any length.
        ref = wb.create_sheet("TicketTypes")
        for name in tt_names:
            ref.append([name])
        ref.sheet_state = "hidden"
        dv = DataValidation(
            type="list", formula1=f"=TicketTypes!$A$1:$A${len(tt_names)}", allow_blank=True,
        )
        dv.error = "Pick one of the event's ticket types"
        dv.prompt = "Ticket types: " + ", ".join(tt_names)
        ws.add_data_validation(dv)
        letter = get_column_letter(cols.index("ticket_type") + 1)
        dv.add(f"{letter}2:{letter}1001")

    if tg_names and "table_group" in cols:
        ref = wb.create_sheet("TableGroups")
        for name in tg_names:
            ref.append([name])
        ref.sheet_state = "hidden"
        dv = DataValidation(
            type="list", formula1=f"=TableGroups!$A$1:$A${len(tg_names)}", allow_blank=True,
        )
        # Not an error — clients may legitimately add a brand-new group, which
        # auto-creates on import. The dropdown is just a convenience.
        dv.showErrorMessage = False
        dv.prompt = "Existing groups: " + ", ".join(tg_names) + " (or type a new one)"
        ws.add_data_validation(dv)
        letter = get_column_letter(cols.index("table_group") + 1)
        dv.add(f"{letter}2:{letter}1001")

    buf = io.BytesIO()
    wb.save(buf)
    return Response(
        buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="guest-template.xlsx"'},
    )


async def _attach_message_status(guests, event_id: str, db: AsyncSession) -> None:
    """Populate each guest's (non-mapped) per-channel delivery status from the
    email-delivery events (email) and the message-credit ledger (sms/mms/whatsapp).
    Shared by the guest list and the export so both show identical statuses."""
    guest_ids = [g.id for g in guests]
    if not guest_ids:
        return
    rows = (await db.execute(
        select(EmailDeliveryEvent)
        .where(EmailDeliveryEvent.event_id == event_id, EmailDeliveryEvent.guest_id.in_(guest_ids))
        .order_by(EmailDeliveryEvent.occurred_at.desc(), EmailDeliveryEvent.created_at.desc())
    )).scalars().all()
    latest = {}
    for row in rows:
        latest.setdefault(row.guest_id, row)
    for g in guests:
        row = latest.get(g.id)
        if row:
            g.email_delivery_status = row.status
            g.email_delivery_event_type = row.event_type
            g.email_delivery_kind = row.message_kind
            g.email_delivery_at = row.occurred_at
    message_rows = (await db.execute(
        select(MessageCreditLedger)
        .where(MessageCreditLedger.event_id == event_id,
               MessageCreditLedger.guest_id.in_(guest_ids),
               MessageCreditLedger.channel.in_(("sms", "mms", "whatsapp")),
               # Was missing "reserve" -- the org-wallet credit system logs a
               # real send as action="reserve", not "spend" (see
               # services/credit_ledger.py). That filter gap meant almost
               # every guest showed no delivery status at all for events on
               # the wallet system, not just refunded/failed ones.
               MessageCreditLedger.action.in_(("spend", "reserve", "refund")))
        .order_by(MessageCreditLedger.created_at.desc())
    )).scalars().all()
    latest_ch = {}
    for row in message_rows:
        latest_ch.setdefault((row.guest_id, row.channel), row)
    for g in guests:
        for channel in ("sms", "mms", "whatsapp"):
            row = latest_ch.get((g.id, channel))
            if row:
                setattr(g, f"{channel}_delivery_status", "failed" if row.action == "refund" else row.status)
                setattr(g, f"{channel}_delivery_at", row.updated_at or row.created_at)
                setattr(g, f"{channel}_provider", row.provider)


def _fmt_dt(dt, tz=None) -> str:
    """Format a stored (naive-UTC) timestamp as the event's local wall-clock
    time. Exports previously showed raw UTC here, so check-in/RSVP/delivery
    times looked shifted by the event's UTC offset (e.g. 5 hours early for a
    Central-time event) -- always pass the event's timezone."""
    try:
        local = to_event_local(dt, tz)
        return local.strftime("%Y-%m-%d %H:%M") if local else ""
    except Exception:
        return ""


@router.get("/{event_id}/guests/export")
async def export_guests(
    event_id: str,
    fmt: str = "csv",
    sections: str = "guests,messaging,experience",
    guest_ids: str | None = None,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_guest_export_access),
):
    """Download event data. `sections` (comma-separated: guests, messaging,
    experience) selects what to include. CSV emits one flattened sheet; XLSX emits
    one sheet per selected section. Includes RSVP answers, per-channel delivery
    status, consent, timestamps, and Experience step progress. `guest_ids`
    (comma-separated) restricts the export to those guests, e.g. to match a
    filtered view in the UI; omit to export the whole event."""
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    if fmt not in ("csv", "xlsx"):
        raise HTTPException(400, "fmt must be csv or xlsx")
    want = {s.strip().lower() for s in sections.split(",") if s.strip()} or {"guests"}

    guest_query = select(Guest).where(Guest.event_id == event_id)
    if guest_ids:
        ids = {g.strip() for g in guest_ids.split(",") if g.strip()}
        if ids:
            guest_query = guest_query.where(Guest.id.in_(ids))
    guests = (await db.execute(
        guest_query.order_by(Guest.last_name, Guest.first_name)
    )).scalars().all()
    tnames = dict((await db.execute(
        select(SeatingTable.id, SeatingTable.name).where(SeatingTable.event_id == event_id))).all())
    gnames = dict((await db.execute(
        select(TableGroup.id, TableGroup.name).where(TableGroup.event_id == event_id))).all())
    ttnames = dict((await db.execute(
        select(TicketType.id, TicketType.name).where(TicketType.event_id == event_id))).all())
    questions = (await db.execute(
        select(RSVPQuestion).where(RSVPQuestion.event_id == event_id)
        .order_by(RSVPQuestion.sort_order, RSVPQuestion.question))).scalars().all()
    answers: dict[tuple[str, str], str] = {}
    for gid, qid, ans in (await db.execute(
        select(RSVPAnswer.guest_id, RSVPAnswer.question_id, RSVPAnswer.answer)
        .join(Guest, Guest.id == RSVPAnswer.guest_id)
        .where(Guest.event_id == event_id)
    )).all():
        answers[(gid, qid)] = ans

    if "messaging" in want:
        await _attach_message_status(guests, event_id, db)

    # Experience steps + progress (only if the section is requested and enabled).
    exp_workflow = None
    exp_steps: list = []
    exp_progress: dict = {}
    exp_done: dict = {}
    show_exp = "experience" in want and event.experience_enabled
    if show_exp:
        from ..services.experience import active_workflow
        exp_workflow = await active_workflow(event_id, db)
        if exp_workflow:
            exp_steps = sorted([s for s in exp_workflow.steps if s.enabled],
                               key=lambda s: (s.sort_order, s.title))
            prows = (await db.execute(
                select(GuestExperienceProgress)
                .where(GuestExperienceProgress.workflow_id == exp_workflow.id))).scalars().all()
            exp_progress = {(p.guest_id, p.step_id): p for p in prows}
            for g in guests:
                done = sum(1 for s in exp_steps
                           if exp_progress.get((g.id, s.id)) and exp_progress[(g.id, s.id)].status == "completed")
                exp_done[g.id] = (done, len(exp_steps))
    show_exp = show_exp and exp_workflow is not None

    recorded_genders = await gender_answers(db, event_id)
    guest_cols = (["First name", "Last name", "Email", "Phone", "Gender", "RSVP status",
                   "RSVP responded at", "Checked in", "Checked in at", "Table", "Seat",
                   "Group", "Ticket type", "VIP", "Guest of", "Submitter email",
                   "Submitter phone", "Relationship", "Guest type", "RSVP notes"]
                  + [q.question for q in questions]
                  + (["Experience steps completed"] if show_exp else []))

    def guest_row(g):
        row = [
            g.first_name or "", g.last_name or "", g.email or "", g.phone or "",
            recorded_genders.get(g.id, normalize_gender(g.gender)) or "Not provided",
            g.rsvp_status or "", _fmt_dt(g.rsvp_responded_at, event.timezone),
            "Yes" if g.admitted else "No", _fmt_dt(g.admitted_at, event.timezone),
            tnames.get(g.table_id, "") if g.table_id else "",
            g.seat_number or "",
            gnames.get(g.assigned_table_group_id, "") if g.assigned_table_group_id else "",
            ttnames.get(g.ticket_type_id, "") if g.ticket_type_id else "",
            "Yes" if g.is_vip else "No",
            "Self / main invited guest" if g.rsvp_submitter_guest_id == g.id else (g.rsvp_submitter_name or ""),
            g.rsvp_submitter_email or "", g.rsvp_submitter_phone or "",
            g.rsvp_relationship or "", g.rsvp_guest_type or "", g.rsvp_notes or "",
        ]
        row += [answers.get((g.id, q.id), "") for q in questions]
        if show_exp:
            done, tot = exp_done.get(g.id, (0, 0))
            row.append(f"{done}/{tot}")
        return row

    msg_cols = ["First name", "Last name", "Email", "Phone", "SMS consent",
                "WhatsApp consent", "QR generated", "Invite status", "Invite sent at",
                "Email status", "Email at", "SMS status", "SMS at", "MMS status",
                "MMS at", "WhatsApp status", "WhatsApp at"]

    def msg_row(g):
        return [
            g.first_name or "", g.last_name or "", g.email or "", g.phone or "",
            "Yes" if g.sms_consent else "No", "Yes" if g.whatsapp_consent else "No",
            "Yes" if g.qr_generated_at else "No",
            g.invite_status or "", _fmt_dt(g.invite_sent_at, event.timezone),
            getattr(g, "email_delivery_status", "") or "", _fmt_dt(getattr(g, "email_delivery_at", None), event.timezone),
            getattr(g, "sms_delivery_status", "") or "", _fmt_dt(getattr(g, "sms_delivery_at", None), event.timezone),
            getattr(g, "mms_delivery_status", "") or "", _fmt_dt(getattr(g, "mms_delivery_at", None), event.timezone),
            getattr(g, "whatsapp_delivery_status", "") or "", _fmt_dt(getattr(g, "whatsapp_delivery_at", None), event.timezone),
        ]

    exp_cols = ["First name", "Last name", "Email", "Phone", "Step", "Type",
                "Status", "Completed at", "Completed by", "Override reason"]

    def exp_rows():
        for g in guests:
            for s in exp_steps:
                p = exp_progress.get((g.id, s.id))
                yield [g.first_name or "", g.last_name or "", g.email or "", g.phone or "",
                       s.title, s.type, p.status if p else "available",
                       _fmt_dt(p.completed_at, event.timezone) if p else "",
                       (p.completed_by_source if p else "") or "",
                       (p.override_reason if p else "") or ""]

    if fmt == "csv":
        out = io.StringIO()
        writer = csv.writer(out)
        if want == {"experience"} and show_exp:
            writer.writerow(exp_cols)
            writer.writerows(exp_rows())
            fname = "experience.csv"
        elif want == {"messaging"}:
            writer.writerow(msg_cols)
            writer.writerows(msg_row(g) for g in guests)
            fname = "messaging.csv"
        else:
            # CSV can't hold multiple sheets — merge guests + messaging into one view.
            extra = [c for c in msg_cols if c not in ("First name", "Last name", "Email", "Phone")]
            writer.writerow(guest_cols + (extra if "messaging" in want else []))
            for g in guests:
                writer.writerow(guest_row(g) + (msg_row(g)[4:] if "messaging" in want else []))
            fname = "event-export.csv"
        return Response(out.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{fname}"'})

    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    def add_sheet(title, cols, rows_iter):
        ws = wb.create_sheet(title=title)
        ws.append(cols)
        for i, col in enumerate(cols, 1):
            cell = ws.cell(row=1, column=i)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="0F766E")
            ws.column_dimensions[get_column_letter(i)].width = max(len(str(col)) + 2, 14)
        for row in rows_iter:
            ws.append(row)
        ws.freeze_panes = "A2"

    if "guests" in want or not ({"messaging", "experience"} & want):
        add_sheet("Guests", guest_cols, (guest_row(g) for g in guests))
    if "messaging" in want:
        add_sheet("Messaging", msg_cols, (msg_row(g) for g in guests))
    if show_exp:
        add_sheet("Experience", exp_cols, exp_rows())
    if not wb.sheetnames:
        add_sheet("Guests", guest_cols, (guest_row(g) for g in guests))

    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="event-export.xlsx"'})


@router.post("/{event_id}/guests/upload")
async def upload_guests(event_id: str, file: UploadFile = File(...), mapping: str = Form("{}"), preview: bool = False, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_manage_access)):
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")

    raw = await file.read()
    text = _decode_csv_bytes(raw, file.filename or "")
    import json
    try:
        chosen = json.loads(mapping)
        if not isinstance(chosen, dict):
            raise ValueError()
    except (ValueError, TypeError):
        raise HTTPException(422, "Invalid column mapping")
    reader = csv.DictReader(io.StringIO(text))
    headers = reader.fieldnames or []
    allowed = _template_columns(event)
    aliases = {"table_tag": "table_group", "assigned_table_tag": "table_group"}
    resolved = {h: chosen.get(h, aliases.get(_norm_header(h), _norm_header(h)) if aliases.get(_norm_header(h), _norm_header(h)) in allowed else "") for h in headers}
    if any(value and value not in allowed for value in resolved.values()):
        raise HTTPException(422, "Unknown destination column")
    destinations = [value for value in resolved.values() if value]
    if len(destinations) != len(set(destinations)):
        raise HTTPException(422, "Map each guest field only once")
    rows = [{dest: row.get(h, "") for h, dest in resolved.items() if dest} for row in reader]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=destinations)
    writer.writeheader(); writer.writerows(rows)
    if preview:
        issues = []
        result = None
        if not {"first_name", "last_name"}.issubset(destinations):
            issues.append("Map both first_name and last_name before importing.")
        else:
            # The real parser and entitlement checks run in a rolled-back transaction.
            try:
                result = await _process_csv(buf.getvalue(), event_id, db, dry_run=True)
            finally:
                await db.rollback()
        return {"headers": headers, "mapping": resolved, "fields": allowed, "sample": rows[:5],
                "row_count": len(rows), "ignored": [h for h, d in resolved.items() if not d],
                "issues": issues, "result": result}
    return await _process_csv(buf.getvalue(), event_id, db)


async def _dispatch_invite_impl(background_tasks: BackgroundTasks, event: Event, guest: Guest, db: AsyncSession,
                     overrides: dict | None = None,
                     rsvp_template_key: str = "rsvp_invitation", selected_channel: str | None = None) -> bool:
    """Fan out an invite across enabled channels for this event. Channel modules
    no-op silently when contact info is missing or creds aren't configured.

    In closed (invitation-only) mode we send the guest their personal RSVP link
    (/r/{invite_token}) rather than a ticket — the ticket QR is issued only after
    they confirm. In open mode we send the ticket directly, as before.

    `overrides` carries any customizable-template overrides for the event; when a
    channel has none, the default sender is used (unchanged behavior).

    Returns True if at least one channel was dispatched, False if the guest had no
    reachable channel (used to set invite_status sent/failed)."""
    messaging.set_event_context(event.id)
    if event.invite_mode == "closed":
        return await _dispatch_rsvp_invite(background_tasks, event, guest, db, overrides, rsvp_template_key, selected_channel)

    ticket_url = f"{event.checkin_base_url.rstrip('/')}/scan/{guest.qr_token}"
    paid_channels = can_use_paid_channels(event)
    overrides = overrides or {}
    ctx = build_template_context(event, guest, extras={"ticket_link": ticket_url, "qr_code": ticket_url})
    dispatched = False
    # Cost control: the event's channel policy narrows "invite" to the first
    # deliverable channel; with no policy this is every enabled+available channel.
    chosen = channels_for_flow(event, guest, "invite", paid_ok=paid_channels)
    if selected_channel: chosen &= {selected_channel}

    if "email" in chosen:
        invite_key = "experience_invitation" if event.experience_enabled else "ticket_qr"
        ov = overrides.get(invite_key)
        spec = TEMPLATE_DEFS.get(invite_key, {})
        guest_data = {
            "guest_id": guest.id,
            "first_name": guest.first_name,
            "last_name":  guest.last_name,
            "email":      guest.email,
            "qr_token":   guest.qr_token,
            "event_id":   event.id,
            "message_kind": "experience_invitation" if event.experience_enabled else "invitation",
        }
        background_tasks.add_task(
            send_invite_email,
            guest_data, event.name, event.couples_name, event.checkin_base_url, event.event_date,
            event.seating_enabled, event.menu_enabled, event.partner_pairing_enabled,
            ov.subject if ov else spec.get("subject"), ov.email_body if ov else spec.get("email_body"),
            event.venue_name, event.venue_address, event.admission_note,
            event.invite_cover_image,
            event_timezone=event.timezone,
            event_end_date=event.event_end_date,
        )
        dispatched = True

    if "sms" in chosen and await reserve_message_credit(event, "sms", db=db, guest_id=guest.id):
        sms_text = (
            template_channel_or_default(overrides, "experience_invitation", "sms", ctx)
            if event.experience_enabled
            else template_channel_text(overrides, "sms_invitation", "sms", ctx)
        )
        if sms_text is not None:
            background_tasks.add_task(send_with_credit_ledger, last_credit_ledger_id(event), messaging.send_custom_sms, phone=guest.phone, body=sms_text)
        else:
            background_tasks.add_task(
                send_with_credit_ledger,
                last_credit_ledger_id(event),
                messaging.send_invite_sms,
                phone=guest.phone, first_name=guest.first_name,
                event_name=event.name, ticket_url=ticket_url, event_date=event.event_date, event_timezone=event.timezone,
            )
        dispatched = True

    if "whatsapp" in chosen and await reserve_message_credit(event, "whatsapp", db=db, guest_id=guest.id):
        # WhatsApp can only OPEN a conversation with an approved template — free
        # text 15003s with "no active session". So the invite always goes via a
        # template; a rendered/custom override can't initiate and is not used here.
        wa_override = overrides.get("experience_invitation" if event.experience_enabled else "ticket_qr")
        if wa_override and wa_override.whatsapp_template_ref and wa_override.whatsapp_template_vars:
            var_keys = list(wa_override.whatsapp_template_vars)
            background_tasks.add_task(
                send_with_credit_ledger,
                last_credit_ledger_id(event),
                messaging.send_custom_template_whatsapp,
                phone=guest.phone,
                template_ref=wa_override.whatsapp_template_ref,
                params=[render_message_template(wa_override.whatsapp_template_vars[k], ctx) for k in var_keys],
                var_keys=var_keys,
            )
        elif event.experience_enabled:
            background_tasks.add_task(
                send_with_credit_ledger,
                last_credit_ledger_id(event),
                messaging.send_experience_invite_whatsapp,
                phone=guest.phone, first_name=guest.first_name,
                event_name=event.name, ticket_url=ticket_url,
                event_id=event.id, event_date=event.event_date, event_timezone=event.timezone,
                event_location=event.venue_address,
            )
        else:
            background_tasks.add_task(
                send_with_credit_ledger,
                last_credit_ledger_id(event),
                messaging.send_invite_whatsapp,
                phone=guest.phone, first_name=guest.first_name,
                event_name=event.name, ticket_url=ticket_url, event_date=event.event_date, event_timezone=event.timezone,
            )
        dispatched = True

    # MMS (ticket card) at invite time — super-admin-enabled per event.
    if ("mms" in chosen and messaging.mms_ready() and event.checkin_base_url
            and await reserve_message_credit(event, "mms", db=db, guest_id=guest.id)):
        mms_key = "experience_invitation" if event.experience_enabled else "mms_invitation"
        mms_text = (template_channel_or_default(overrides, mms_key, "mms", ctx)
                    or f"Hi {guest.first_name}! You're invited to {event.name}.")
        card_url = f"{event.checkin_base_url.rstrip('/')}/api/scan/{guest.qr_token}/card.jpg"
        background_tasks.add_task(send_with_credit_ledger, last_credit_ledger_id(event), messaging.send_mms, phone=guest.phone, body=mms_text, media_url=card_url)
        dispatched = True

    # Sending an entry pass is the organizer's confirmation. Closed-mode RSVP
    # invitations return above and never reach this transition. Keep arrival
    # and the guest's own RSVP-response timestamp independent.
    if dispatched and guest.rsvp_status != "confirmed":
        guest.rsvp_status = "confirmed"
        queue_guest_sync(db, guest, event=event)
    return dispatched


def _invite_recipients_allowed(event: Event, guest: Guest, *, reminder: bool = False) -> bool:
    """Preflight recipient safety before invite state or credits are mutated."""
    flow = "reminder" if reminder else "invite"
    chosen = channels_for_flow(event, guest, flow, paid_ok=can_use_paid_channels(event))
    for channel in chosen:
        recipient = guest.email if channel == "email" else guest.phone
        if recipient and not recipient_allowed(channel, recipient):
            return False
    return True


async def _dispatch_rsvp_invite(background_tasks: BackgroundTasks, event: Event, guest: Guest, db: AsyncSession,
                          overrides: dict | None = None,
                          template_key: str = "rsvp_invitation", selected_channel: str | None = None) -> bool:
    """Closed-mode invite: send the guest their personal RSVP link. Generates a
    one-per-guest invite_token on first send (mutation persisted by the caller's
    commit). No ticket/QR yet — that's issued when they confirm. Returns True if
    at least one channel fired."""
    messaging.set_event_context(event.id)
    if not guest.invite_token:
        guest.invite_token = str(uuid.uuid4())
    invite_url = f"{event.checkin_base_url.rstrip('/')}/r/{guest.invite_token}"
    name = f"{guest.first_name} {guest.last_name}".strip() or "Guest"
    paid_channels = can_use_paid_channels(event)
    overrides = overrides or {}
    # Closed-mode invites don't issue a ticket yet, but the guest already has a
    # qr_token — expose its self-hosted QR image so a template using {{qr_code}}
    # can render a scannable pass (served by GET /api/scan/{token}/qr.png).
    qr_img = ""
    if guest.qr_token and event.checkin_base_url:
        qr_url = f"{event.checkin_base_url.rstrip('/')}/api/scan/{guest.qr_token}/qr.png"
        qr_img = (
            f'<img src="{qr_url}" alt="Your check-in QR code" width="220" height="220" '
            f'style="display:block;width:220px;height:220px;border:0;" />'
        )
    from ..services.pass_labels import pass_labels
    import html as _pass_html
    labels=await pass_labels(db,event,guest)
    if qr_img and labels:
        qr_img += '<div style="margin:12px 0;font-weight:800;color:#173e32;">'+ '<br>'.join(_pass_html.escape(label) for label in labels)+'</div>'
    ctx = build_template_context(event, guest, extras={"rsvp_link": invite_url, "qr_code": qr_img})
    dispatched = False
    chosen = channels_for_flow(event, guest, "invite" if template_key == "rsvp_invitation" else "reminder", paid_ok=paid_channels)
    if selected_channel: chosen &= {selected_channel}

    if "email" in chosen:
        if template_key == "rsvp_invitation":
            subj, body = template_email_override(overrides, template_key, ctx)
        else:
            subj, body = template_email_or_default(overrides, template_key, ctx)
        if body is not None:
            background_tasks.add_task(
                send_simple_email,
                guest.email,
                subj or f"You're invited — {event.name}",
                body,
                event.id,
                None,
                guest.id,
                template_key,
            )
        else:
            background_tasks.add_task(
                send_manual_invite_email,
                name=name, email=guest.email, invite_url=invite_url,
                event_name=event.name, event_date=event.event_date,
                invite_message=event.invite_message,
                event_id=event.id,
                guest_id=guest.id,
                event_timezone=event.timezone,
            )
        dispatched = True

    if "sms" in chosen and await reserve_message_credit(event, "sms", db=db, guest_id=guest.id):
        if template_key == "rsvp_invitation":
            sms_text = template_channel_text(overrides, template_key, "sms", ctx)
        else:
            sms_text = template_channel_or_default(overrides, template_key, "sms", ctx)
        if sms_text is not None:
            background_tasks.add_task(send_with_credit_ledger, last_credit_ledger_id(event), messaging.send_custom_sms, phone=guest.phone, body=sms_text)
        else:
            background_tasks.add_task(
                send_with_credit_ledger,
                last_credit_ledger_id(event),
                messaging.send_manual_invite_sms,
                phone=guest.phone, name=name,
                event_name=event.name, invite_url=invite_url,
            )
        dispatched = True

    if "whatsapp" in chosen and await reserve_message_credit(event, "whatsapp", db=db, guest_id=guest.id):
        # WhatsApp initiates → approved template only (free-text overrides 15003).
        if template_key == "rsvp_reminder":
            background_tasks.add_task(
                send_with_credit_ledger,
                last_credit_ledger_id(event),
                messaging.send_rsvp_reminder_whatsapp,
                phone=guest.phone, first_name=guest.first_name,
                event_name=event.name, invite_url=invite_url,
            )
        else:
            background_tasks.add_task(
                send_with_credit_ledger,
                last_credit_ledger_id(event),
                messaging.send_manual_invite_whatsapp,
                phone=guest.phone, name=name,
                event_name=event.name, invite_url=invite_url,
            )
        dispatched = True

    # MMS (pass-card image) — closed-mode invites can carry the guest's pass card
    # when the event opts in. The card renders from the guest's qr_token (present at
    # creation; the ticket is only *activated* after RSVP). Mirrors the open-mode path.
    if ("mms" in chosen and messaging.mms_ready() and event.checkin_base_url and guest.qr_token
            and await reserve_message_credit(event, "mms", db=db, guest_id=guest.id)):
        mms_key = "experience_invitation" if event.experience_enabled else "mms_invitation"
        mms_text = (template_channel_or_default(overrides, mms_key, "mms", ctx)
                    or f"Your {event.name} pass is attached — show it at check-in.")
        card_url = f"{event.checkin_base_url.rstrip('/')}/api/scan/{guest.qr_token}/card.jpg"
        background_tasks.add_task(send_with_credit_ledger, last_credit_ledger_id(event),
                                  messaging.send_mms, phone=guest.phone, body=mms_text, media_url=card_url)
        dispatched = True

    return dispatched


async def dispatch_approval_accepted(background_tasks: BackgroundTasks, event: Event, guest: Guest, db: AsyncSession,
                               overrides: dict | None = None) -> bool:
    """Send approval-accepted notices with the guest's issued ticket link."""
    messaging.set_event_context(event.id)
    ticket_url = f"{event.checkin_base_url.rstrip('/')}/scan/{guest.qr_token}"
    overrides = overrides or {}
    ctx = build_template_context(event, guest, extras={"ticket_link": ticket_url, "qr_code": ticket_url})
    sent = False
    chosen = channels_for_flow(event, guest, "approval", paid_ok=can_use_paid_channels(event))

    if "email" in chosen:
        ov = overrides.get("approval_accepted")
        spec = TEMPLATE_DEFS.get("approval_accepted", {})
        subject_tmpl = (ov.subject if ov and ov.subject else None) or spec.get("subject")
        body_tmpl = (ov.email_body if ov and ov.email_body else None) or spec.get("email_body")
        if body_tmpl:
            if "{{qr_code" not in body_tmpl:
                body_tmpl = f"{body_tmpl}<p>{{{{qr_code}}}}</p>"
            if "{{ticket_link" not in body_tmpl:
                body_tmpl = f'{body_tmpl}<p><a href="{{{{ticket_link}}}}">View your pass</a></p>'
            background_tasks.add_task(
                send_invite_email,
                {
                    "guest_id": guest.id,
                    "first_name": guest.first_name,
                    "last_name": guest.last_name,
                    "email": guest.email,
                    "qr_token": guest.qr_token,
                    "event_id": event.id,
                    "message_kind": "approval_accepted",
                },
                event.name,
                event.couples_name,
                event.checkin_base_url,
                event.event_date,
                event.seating_enabled,
                event.menu_enabled,
                event.partner_pairing_enabled,
                subject_tmpl,
                body_tmpl,
                event.venue_name,
                event.venue_address,
                event.admission_note,
                event.invite_cover_image,
                event_timezone=event.timezone,
                event_end_date=event.event_end_date,
            )
            sent = True

    if "sms" in chosen and await reserve_message_credit(event, "sms", db=db):
        sms = template_channel_or_default(overrides, "approval_accepted", "sms", ctx)
        if sms:
            background_tasks.add_task(send_with_credit_ledger, last_credit_ledger_id(event), messaging.send_custom_sms, phone=guest.phone, body=sms)
            sent = True

    if "whatsapp" in chosen and await reserve_message_credit(event, "whatsapp", db=db):
        # WhatsApp initiates → approved template only (free-text overrides 15003).
        background_tasks.add_task(
            send_with_credit_ledger,
            last_credit_ledger_id(event),
            messaging.send_approval_accepted_whatsapp,
            phone=guest.phone, first_name=guest.first_name,
            event_name=event.name, ticket_url=ticket_url,
        )
        sent = True

    return sent


async def dispatch_simple_notice(background_tasks: BackgroundTasks, event: Event, guest: Guest, db: AsyncSession,
                           key: str, overrides: dict, extras: dict | None = None) -> bool:
    """Send a simple notification template to a guest — used for
    decline/rejected confirmations. Gated by the event's channel flags; uses the
    event override or the registry default. Returns True if anything was scheduled."""
    messaging.set_event_context(event.id)
    ctx = build_template_context(event, guest, extras=extras or {})
    sent = False
    # Approval notices route under "approval"; RSVP lifecycle notices under "reminder".
    flow = "approval" if key.startswith("approval") else "reminder"
    chosen = channels_for_flow(event, guest, flow, paid_ok=can_use_paid_channels(event))
    if "email" in chosen:
        subj, body = template_email_or_default(overrides, key, ctx)
        if body:
            attachments = None
            if key == "rsvp_confirmation":
                guest_name = f"{guest.first_name or ''} {guest.last_name or ''}".strip()
                attachment = build_calendar_attachment(event, guest_name, guest.email, uid_suffix=guest.id)
                attachments = [attachment] if attachment else None
            background_tasks.add_task(send_simple_email, guest.email, subj or event.name, body, event.id, attachments, guest.id, key)
            sent = True
    if "sms" in chosen and await reserve_message_credit(event, "sms", db=db):
        sms = template_channel_or_default(overrides, key, "sms", ctx)
        if sms:
            background_tasks.add_task(send_with_credit_ledger, last_credit_ledger_id(event), messaging.send_custom_sms, phone=guest.phone, body=sms)
            sent = True
    # WhatsApp initiates → approved template only (free-text overrides 15003), so
    # the custom-copy override is ignored for WhatsApp here.
    if (key in {"rsvp_decline", "approval_pending", "rsvp_confirmation", "approval_rejected"}) and (
            "whatsapp" in chosen and await reserve_message_credit(event, "whatsapp", db=db)):
        if key == "rsvp_decline":
            background_tasks.add_task(
                send_with_credit_ledger,
                last_credit_ledger_id(event),
                messaging.send_rsvp_decline_whatsapp,
                phone=guest.phone, first_name=guest.first_name,
                event_name=event.name,
            )
            sent = True
        elif key == "approval_pending":
            background_tasks.add_task(
                send_with_credit_ledger,
                last_credit_ledger_id(event),
                messaging.send_approval_pending_whatsapp,
                phone=guest.phone, first_name=guest.first_name,
                event_name=event.name,
            )
            sent = True
        elif key == "rsvp_confirmation":
            background_tasks.add_task(
                send_with_credit_ledger,
                last_credit_ledger_id(event),
                messaging.send_rsvp_confirmation_whatsapp,
                phone=guest.phone, first_name=guest.first_name,
                event_name=event.name, event_date=event.event_date, event_timezone=event.timezone,
            )
            sent = True
        elif key == "approval_rejected":
            background_tasks.add_task(
                messaging.send_approval_rejected_whatsapp,
                phone=guest.phone, first_name=guest.first_name,
                event_name=event.name,
            )
            sent = True
    return sent


async def _promote_from_waitlist(
    background_tasks: BackgroundTasks, event: Event, db: AsyncSession, guest: Guest | None = None,
) -> Guest | None:
    """Promote a guest off the capacity waitlist — the longest-waiting one by
    default, or a specific `guest` for staff-initiated manual promotion. Called
    whenever a confirmed/pending guest frees a spot (self-decline, staff reject,
    delete) so the queue actually drains. Caller commits; does not commit itself."""
    from ..services.capacity_waitlist import enabled,full
    if enabled(event):
        event=await db.scalar(select(Event).where(Event.id==event.id).with_for_update().execution_options(populate_existing=True))
        if await full(db,event):return None
    if guest is None:
        if event.rsvp_capacity is None:
            return None
        guest = (await db.execute(
            select(Guest)
            .where(Guest.event_id == event.id, Guest.rsvp_status == "waitlisted")
            .order_by(Guest.waitlisted_at.asc())
            .limit(1)
        )).scalar_one_or_none()
    if not guest or guest.rsvp_status != "waitlisted":
        return None

    guest.waitlisted_at = None
    overrides = await load_overrides(event.id, db)
    needs_approval = event.rsvp_require_approval
    guest.rsvp_status = "pending" if needs_approval else "confirmed"
    guest.rsvp_responded_at = guest.rsvp_responded_at or datetime.utcnow()
    if needs_approval:
        if event.notify_rsvp_responses:
            await dispatch_simple_notice(background_tasks, event, guest, db, "approval_pending", overrides)
    else:
        now = datetime.utcnow()
        guest.qr_generated_at = guest.qr_generated_at or now
        guest.invite_sent_at = now
        if event.notify_rsvp_responses:
            await dispatch_simple_notice(background_tasks, event, guest, db, "waitlist_promoted", overrides)
        ok = await _dispatch_invite(background_tasks, event, guest, db, overrides)
        guest.invite_status = "sent" if ok else "failed"
    queue_guest_sync(db, guest, event=event)
    return guest


async def _dispatch_experience_next_steps(
    background_tasks: BackgroundTasks,
    event: Event,
    guest: Guest,
    db: AsyncSession,
    overrides: dict | None = None,
) -> bool:
    """Send a guest their currently actionable Experience steps."""
    if not event.notify_email or not guest.email:
        return False

    rows = await next_guest_steps(event.id, guest.id, db)
    list_items = []
    text_items = []
    ticket_url = f"{event.checkin_base_url.rstrip('/')}/scan/{guest.qr_token}" if event.checkin_base_url else ""
    for step, _progress in rows:
        config = step.config or {}
        messages = config.get("messages") if isinstance(config.get("messages"), dict) else {}
        description = (messages.get("guest") or config.get("guest_message") or step.description or "").strip()
        session = _experience_session_text(config.get("session"), skip_topic=step.title)
        action = (
            f'<a href="{html.escape(ticket_url + "#consent", quote=True)}" '
            'style="color:#0f766e;font-weight:700;text-decoration:underline;">Open consent form</a>'
            if step.type == "consent" and ticket_url else ""
        )
        list_items.append(_experience_step_email_html(step.title, bool(step.required), description, session, action))
        text_items.append(f"{step.title}{' (required)' if step.required else ''}")
    if list_items:
        steps_html = f'<ol style="margin:0;padding:0;">{"".join(list_items)}</ol>'
        steps_text = "; ".join(text_items)
    else:
        steps_html = "<p>You have no pending Experience steps right now.</p>"
        steps_text = "No pending steps right now."

    ctx = build_template_context(
        event,
        guest,
        extras={
            "ticket_link": ticket_url,
            "qr_code": ticket_url,
            "experience_steps": steps_html,
            "experience_steps_text": steps_text,
        },
    )
    subj, body = template_email_or_default(overrides or {}, "experience_next_steps", ctx)
    if not body:
        return False
    background_tasks.add_task(send_simple_email, guest.email, subj or f"Your next steps — {event.name}", body, event.id, None, guest.id, "experience_next_steps")
    return True


async def import_from_source_url(url: str, event_id: str, db: AsyncSession) -> dict:
    """Fetch a Google Sheets / OneDrive / Excel Online URL and merge rows into the event.
    Shared by the manual import endpoint and the background sync poller."""
    raw, fname = await _fetch_sheet_csv(url)
    text = _decode_csv_bytes(raw, fname)
    event = await db.get(Event, event_id)
    # Explicit source setting: numeric Sheets cells may strip the leading +
    # even though every number already includes its international country code.
    # Ordinary CSV imports and local-number validation keep their old behavior.
    if event and (event.setup_preferences or {}).get("source_phone_country_codes_included"):
        reader = csv.DictReader(io.StringIO(text))
        headers = reader.fieldnames or []
        phone_key = next((key for key in headers if _norm_header(key) == "phone"), None)
        if phone_key:
            output = io.StringIO()
            writer = csv.DictWriter(output, fieldnames=headers)
            writer.writeheader()
            for row in reader:
                value = (row.get(phone_key) or "").strip()
                digits = re.sub(r"\D", "", value)
                if value and not value.startswith(("+", "00")) and 11 <= len(digits) <= 15:
                    row[phone_key] = "+" + digits
                writer.writerow(row)
            text = output.getvalue()
    return await _process_csv(text, event_id, db, source_sync=url)


@router.post("/{event_id}/guests/import-url")
async def import_guests_from_url(
    event_id: str,
    body: dict = Body(...),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_guest_manage_access),
):
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")

    url = (body.get("url") or "").strip()
    if not url:
        raise HTTPException(400, "url is required")

    return await import_from_source_url(url, event_id, db)


@router.post("/{event_id}/guests", response_model=GuestOut, status_code=201)
async def add_guest(event_id: str, data: GuestCreate, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_manage_access)):
    """Manually add a single guest — used for VVIP walk-ins not on the original list.
    Email is optional; phone validated if provided. No invite is auto-sent."""
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")

    first = data.first_name.strip()
    last = data.last_name.strip()
    if not first or not last:
        raise HTTPException(400, "first_name and last_name are required")

    # Manual add has no dedup by design (VVIP walk-ins genuinely aren't on the
    # imported list) -- but that's also exactly how a guest already brought in
    # by CSV/sheet import gets silently duplicated if someone re-types their
    # name slightly differently (an honorific added, etc.). The importer's own
    # dedup catches exact-name re-syncs; this catches the manual-add gap on
    # the same class of near-miss, without blocking two genuinely different
    # people who happen to share a name -- it warns once, and confirm_duplicate
    # goes ahead.
    if not data.confirm_duplicate:
        norm_first, norm_last = _norm_person_name(first), _norm_person_name(last)
        candidates = (await db.execute(
            select(Guest.id, Guest.first_name, Guest.last_name, Guest.email, Guest.phone)
            .where(Guest.event_id == event_id)
        )).all()
        match = next(
            (c for c in candidates if _norm_person_name(c.first_name) == norm_first and _norm_person_name(c.last_name) == norm_last),
            None,
        )
        if match:
            raise HTTPException(409, detail={
                "code": "possible_duplicate",
                "message": f"A guest named “{match.first_name} {match.last_name}” already exists on this event's list.",
                "existing_guest": {
                    "id": match.id, "first_name": match.first_name, "last_name": match.last_name,
                    "email": match.email, "phone": match.phone,
                },
            })

    email = (data.email or "").strip().lower()
    phone_raw = (data.phone or "").strip()
    phone = _normalize_phone(phone_raw) if phone_raw else None
    if phone_raw and phone is None:
        raise HTTPException(400, "Phone format not recognised. Use E.164 (e.g. +18327941707) or US 10-digit.")

    count = await db.scalar(select(func.count()).where(Guest.event_id == event_id)) or 0
    assert_within_guest_cap(event, count)

    group_id = None
    if data.assigned_table_group_id:
        grp = await db.get(TableGroup, data.assigned_table_group_id)
        if not grp or grp.event_id != event_id:
            raise HTTPException(404, "Table group not found for this event")
        group_id = grp.id

    guest = Guest(event_id=event_id, first_name=first, last_name=last, email=email,
                  phone=phone, is_vip=bool(data.is_vip), assigned_table_group_id=group_id,
                  is_walk_in=bool(data.is_walk_in), is_test=data.is_test or event.is_test is True)
    db.add(guest)
    await db.commit()
    await db.refresh(guest)
    if await queue_webhook_event(db, org_id=event.org_id, event_type="guest.created", payload={
        "guest_id": guest.id, "event_id": event.id,
        "first_name": guest.first_name, "last_name": guest.last_name,
        "email": guest.email, "rsvp_status": guest.rsvp_status,
    }):
        await db.commit()
    return guest


@router.get("/{event_id}/guests", response_model=list[GuestOut])
async def list_guests(event_id: str, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_view_access)):
    result = await db.execute(
        select(Guest).where(Guest.event_id == event_id).order_by(Guest.last_name, Guest.first_name)
    )
    guests = result.scalars().all()
    # Decorate with the (non-mapped) table-group name so the guest list / export
    # can show it without an extra round-trip.
    names = dict((await db.execute(
        select(TableGroup.id, TableGroup.name).where(TableGroup.event_id == event_id)
    )).all())
    household_names = dict((await db.execute(
        select(Household.id, Household.name).where(Household.event_id == event_id)
    )).all())
    for g in guests:
        g.table_group_name = names.get(g.assigned_table_group_id)
        g.household_name = household_names.get(g.household_id)
    await _attach_message_status(guests, event_id, db)
    await attach_session_access(guests, event_id, db)
    from ..models import GuestGroupPass
    group_configs={row.guest_id:row for row in (await db.scalars(select(GuestGroupPass).where(GuestGroupPass.event_id==event_id))).all()}
    for guest in guests:
        config=group_configs.get(guest.id)
        guest.shared_group_limit=config.admission_limit if config and config.enabled else None
    event=await db.get(Event,event_id)
    show_junior_operations=False
    if event.junior_program_enabled:
        from .junior import access as junior_access
        from ..services.junior_permissions import can as junior_can
        try:
            junior_context=await junior_access(event_id,_,db,write=False)
            show_junior_operations=junior_can(junior_context[2],'view_children')
        except HTTPException as exc:
            if exc.status_code!=403:raise
    if show_junior_operations:
        from ..junior_models import JuniorChild,JuniorContact
        from ..services.event_forms import is_junior
        profiles=(await db.scalars(select(JuniorChild).where(JuniorChild.event_id==event_id))).all()
        from ..services.junior_days import view as junior_day_view
        states={p.guest_id:('retired' if p.retired_at else junior_day_view(p,event)['location']) for p in profiles if p.guest_id}
        retired_ids={p.id for p in profiles if p.retired_at}
        links={}
        for child_id,entries in (event.guardian_authorizations or {}).items():
            if child_id in retired_ids:continue
            for entry in entries or []:
                links.setdefault(entry.get('guardian_guest_id'),set()).add(child_id)
        rows=(await db.execute(select(JuniorContact.guardian_guest_id,JuniorChild.guest_id).join(JuniorChild,JuniorChild.id==JuniorContact.child_id).where(JuniorChild.event_id==event_id,JuniorChild.retired_at.is_(None)))).all()
        for guardian_id,child_id in rows:
            if guardian_id and child_id:links.setdefault(guardian_id,set()).add(child_id)
        by_id={g.id:' '.join(x for x in (g.first_name,g.last_name) if x) for g in guests}
        for guest in guests:
            guest.junior_platform_status=states.get(guest.id,'not_arrived' if is_junior(event,guest) else None)
            guest.junior_guardian_for=sorted(by_id[i] for i in links.get(guest.id,[]) if i in by_id)
    recorded_genders = await gender_answers(db, event_id)
    return [GuestOut.model_validate(g).model_copy(update={"gender": recorded_genders.get(g.id, normalize_gender(g.gender))}) for g in guests]


@router.get("/{event_id}/guests/duplicates", response_model=list[GuestDuplicateGroup])
async def list_guest_duplicates(event_id: str, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_view_access)):
    """Existing guests that collide under the same name-normalization
    add_guest() checks at creation time (honorifics stripped, case/whitespace
    insensitive) -- this retroactively surfaces duplicates that predate that
    check, or were created another way (e.g. two separate CSV imports with a
    slightly different spelling). Read-only; see merge_guest_duplicates for
    resolving a group."""
    guests = (await db.execute(select(Guest).where(Guest.event_id == event_id))).scalars().all()
    names = dict((await db.execute(
        select(TableGroup.id, TableGroup.name).where(TableGroup.event_id == event_id)
    )).all())
    grouped: dict[tuple[str, str], list[Guest]] = defaultdict(list)
    for g in guests:
        grouped[(_norm_person_name(g.first_name), _norm_person_name(g.last_name))].append(g)
    result = []
    for (norm_first, norm_last), members in grouped.items():
        if len(members) < 2:
            continue
        for m in members:
            m.table_group_name = names.get(m.assigned_table_group_id)
        # Most-recently-updated first -- usually the more complete/likely-correct
        # record to default to keeping, but the caller still picks explicitly.
        members.sort(key=lambda g: g.updated_at, reverse=True)
        label = f"{members[0].first_name} {members[0].last_name}".strip() or f"{norm_first} {norm_last}".strip()
        result.append(GuestDuplicateGroup(normalized_name=label, guests=[GuestOut.model_validate(m) for m in members]))
    return result


@router.post("/{event_id}/guests/{keep_id}/merge-duplicates", response_model=GuestOut)
async def merge_guest_duplicates(
    event_id: str, keep_id: str, data: MergeDuplicatesRequest,
    background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db),
    _: User = Depends(require_guest_manage_access),
):
    """Fold one or more duplicate guest records into `keep_id`, then delete
    the duplicates via the same cascade-delete used everywhere else (so their
    RSVP answers, messages, scans, etc. are cleaned up the normal way -- this
    does not attempt to merge that history onto the keeper, only the small
    set of fields that caused real operational problems: contact info, table
    group, and seat). Only fills fields the keeper is missing -- never
    overwrites something already on the keeper, so the caller's choice of
    which record to keep is always respected."""
    keeper = await db.get(Guest, keep_id)
    if not keeper or keeper.event_id != event_id:
        raise HTTPException(404, "Guest not found")
    dup_ids = [d for d in data.duplicate_ids if d != keep_id]
    if not dup_ids:
        raise HTTPException(400, "No duplicate ids to merge (can't merge a guest into itself)")

    for dup_id in dup_ids:
        dup = await db.get(Guest, dup_id)
        if not dup or dup.event_id != event_id:
            continue
        if not keeper.email and dup.email:
            keeper.email = dup.email
        if not keeper.phone and dup.phone:
            keeper.phone = dup.phone
        if not keeper.assigned_table_group_id and dup.assigned_table_group_id:
            keeper.assigned_table_group_id = dup.assigned_table_group_id
        if dup.is_vip:
            keeper.is_vip = True
        if not keeper.table_id and dup.table_id:
            # Free the duplicate's seat first and flush -- briefly holding the
            # same (table_id, seat_number) on two guest rows at once would
            # collide with the partial unique index (uq_guest_table_seat).
            new_table_id, new_seat = dup.table_id, dup.seat_number
            dup.table_id = None
            dup.seat_number = None
            await db.flush()
            keeper.table_id = new_table_id
            keeper.seat_number = new_seat
            await db.flush()
        await delete_guest_cascade(event_id, dup_id, background_tasks, db)

    await db.commit()
    await db.refresh(keeper)
    return keeper


@router.get("/{event_id}/guests/{guest_id}/rsvp-answers")
async def guest_rsvp_answers(
    event_id: str,
    guest_id: str,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_guest_view_access),
):
    """The guest's answers to the event's custom RSVP questions, ordered as the
    questions appear on the invite page. Read-only — for the organizer to review
    in the guest detail panel."""
    guest = await db.get(Guest, guest_id)
    if not guest or guest.event_id != event_id:
        raise HTTPException(404, "Guest not found")
    rows = (await db.execute(
        select(RSVPQuestion.question, RSVPQuestion.question_type, RSVPAnswer.answer)
        .join(RSVPAnswer, RSVPAnswer.question_id == RSVPQuestion.id)
        .where(RSVPAnswer.guest_id == guest_id, RSVPQuestion.event_id == event_id)
        .order_by(RSVPQuestion.sort_order, RSVPQuestion.question)
    )).all()
    return [{"question": q, "question_type": qt, "answer": a} for q, qt, a in rows]


@router.post("/{event_id}/guests/bulk-assign-group")
async def bulk_assign_table_group(
    event_id: str,
    body: BulkAssignGroupRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_guest_manage_access),
):
    """Assign (or clear, when table_group_id is null) a table group for one or
    many guests. Used by the guest profile and the Guests-tab bulk action."""
    if not await db.get(Event, event_id):
        raise HTTPException(404, "Event not found")
    if body.table_group_id is not None:
        grp = await db.get(TableGroup, body.table_group_id)
        if not grp or grp.event_id != event_id:
            raise HTTPException(404, "Table group not found for this event")
    updated = 0
    for gid in body.guest_ids:
        guest = await db.get(Guest, gid)
        if not guest or guest.event_id != event_id:
            continue
        guest.assigned_table_group_id = body.table_group_id
        updated += 1
    await db.commit()
    return {"ok": True, "updated": updated, "table_group_id": body.table_group_id}


async def _household_out(household: Household, db: AsyncSession) -> dict:
    count = await db.scalar(select(func.count()).where(Guest.household_id == household.id)) or 0
    return {
        "id": household.id, "event_id": household.event_id, "name": household.name,
        "description": household.description, "sort_order": household.sort_order,
        "default_table_group_id": household.default_table_group_id,
        "default_table_id": household.default_table_id,
        "member_count": int(count),
    }


async def _validate_household_seating_defaults(event_id: str, data: HouseholdCreate, db: AsyncSession) -> None:
    if data.default_table_group_id is not None:
        grp = await db.get(TableGroup, data.default_table_group_id)
        if not grp or grp.event_id != event_id:
            raise HTTPException(404, "Default table group not found for this event")
    if data.default_table_id is not None:
        table = await db.get(SeatingTable, data.default_table_id)
        if not table or table.event_id != event_id:
            raise HTTPException(404, "Default table not found for this event")


@router.get("/{event_id}/households", response_model=list[HouseholdOut])
async def list_households(event_id: str, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_view_access)):
    households = (await db.execute(
        select(Household).where(Household.event_id == event_id).order_by(Household.sort_order, Household.name)
    )).scalars().all()
    return [await _household_out(h, db) for h in households]


@router.post("/{event_id}/households", response_model=HouseholdOut, status_code=201)
async def create_household(event_id: str, data: HouseholdCreate, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_manage_access)):
    if not await db.get(Event, event_id):
        raise HTTPException(404, "Event not found")
    name = data.name.strip()
    if not name:
        raise HTTPException(400, "name is required")
    await _validate_household_seating_defaults(event_id, data, db)
    household = Household(
        event_id=event_id, name=name, description=data.description, sort_order=data.sort_order or 0,
        default_table_group_id=data.default_table_group_id, default_table_id=data.default_table_id,
    )
    db.add(household)
    await db.commit()
    await db.refresh(household)
    return await _household_out(household, db)


@router.put("/{event_id}/households/{household_id}", response_model=HouseholdOut)
async def update_household(event_id: str, household_id: str, data: HouseholdCreate, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_manage_access)):
    household = await db.get(Household, household_id)
    if not household or household.event_id != event_id:
        raise HTTPException(404, "Household not found")
    name = data.name.strip()
    if not name:
        raise HTTPException(400, "name is required")
    await _validate_household_seating_defaults(event_id, data, db)
    household.name = name
    household.description = data.description
    if data.sort_order is not None:
        household.sort_order = data.sort_order
    household.default_table_group_id = data.default_table_group_id
    household.default_table_id = data.default_table_id
    await db.commit()
    await db.refresh(household)
    return await _household_out(household, db)


@router.delete("/{event_id}/households/{household_id}", status_code=204)
async def delete_household(event_id: str, household_id: str, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_manage_access)):
    household = await db.get(Household, household_id)
    if not household or household.event_id != event_id:
        raise HTTPException(404, "Household not found")
    assigned = await db.scalar(select(func.count()).where(Guest.household_id == household_id)) or 0
    if assigned:
        raise HTTPException(409, f"{assigned} guest(s) belong to this household — reassign them first, then delete.")
    await db.delete(household)
    await db.commit()


@router.post("/{event_id}/guests/bulk-assign-household")
async def bulk_assign_household(
    event_id: str,
    body: BulkAssignHouseholdRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_guest_manage_access),
):
    """Assign (or clear, when household_id is null) a household for one or many
    guests — regardless of how each guest was added (manual, CSV, self-RSVP)."""
    if not await db.get(Event, event_id):
        raise HTTPException(404, "Event not found")
    household = None
    if body.household_id is not None:
        household = await db.get(Household, body.household_id)
        if not household or household.event_id != event_id:
            raise HTTPException(404, "Household not found for this event")
    updated = 0
    for gid in body.guest_ids:
        guest = await db.get(Guest, gid)
        if not guest or guest.event_id != event_id:
            continue
        guest.household_id = body.household_id
        # A household's default table/group is a one-time seating suggestion
        # applied at assignment time — not a live link, so it never overwrites
        # seating the guest already has, and clearing the household later
        # doesn't touch it either.
        if household and not guest.table_id and not guest.assigned_table_group_id:
            if household.default_table_group_id:
                guest.assigned_table_group_id = household.default_table_group_id
            if household.default_table_id:
                guest.table_id = household.default_table_id
        updated += 1
    await db.commit()
    return {"ok": True, "updated": updated, "household_id": body.household_id}


@router.patch("/{event_id}/guests/{guest_id}", response_model=GuestOut)
async def update_guest(
    event_id: str,
    guest_id: str,
    data: GuestUpdate,
    if_unmodified_since: datetime | None = None,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_guest_manage_access),
):
    """Edit a guest's core fields from the admin guest-edit modal (ported from prod)."""
    guest = await db.get(Guest, guest_id)
    if not guest or guest.event_id != event_id:
        raise HTTPException(404, "Guest not found")
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    # Optional optimistic-concurrency guard: the redesign UI sends back the
    # updated_at it last saw, so a stale edit (someone else already changed
    # this guest — including a real-time RSVP response or check-in landing
    # between when this modal opened and when it was saved) is rejected
    # instead of silently overwritten. Omitted by callers that don't track
    # it (legacy UI), so this is additive.
    if if_unmodified_since is not None and guest.updated_at and guest.updated_at != if_unmodified_since:
        raise HTTPException(409, "This guest was changed by another operator. Refresh and try again.")
    if data.first_name is not None:
        guest.first_name = data.first_name.strip()
    if data.last_name is not None:
        guest.last_name = data.last_name.strip()
    if data.email is not None:
        guest.email = data.email.strip() or None
    if data.phone is not None:
        phone = _normalize_phone(data.phone.strip()) if data.phone.strip() else None
        if data.phone.strip() and phone is None:
            raise HTTPException(400, "Invalid phone format — use E.164 e.g. +447911123456")
        guest.phone = phone
    profile_before = {key: getattr(guest, key) for key in ("rsvp_guest_type", "rsvp_relationship", "is_junior")}
    if "gender" in data.model_fields_set:
        profile_before["gender"] = guest.gender
        guest.gender = normalize_gender(data.gender)
    if data.rsvp_guest_type is not None:
        guest.rsvp_guest_type = data.rsvp_guest_type.strip()
    if data.rsvp_relationship is not None:
        guest.rsvp_relationship = data.rsvp_relationship.strip() or None
    if data.is_junior is not None:
        guest.is_junior = data.is_junior
    if (guest.rsvp_guest_type or '').strip().casefold() in {'child', 'junior', 'minor'}:
        guest.is_junior = True
    profile_after = {key: getattr(guest, key) for key in profile_before}
    if profile_before != profile_after or "gender" in data.model_fields_set:
        db.add(GuestProfileAudit(event_id=event_id, guest_id=guest.id, actor_user_id=_.id, before=profile_before, after=profile_after))
        if guest.is_junior and any(profile_before[k] != profile_after[k] for k in ("rsvp_guest_type", "rsvp_relationship", "is_junior")):
            authorities = (await db.scalars(select(EventConsentAuthority).where(EventConsentAuthority.event_id == event_id, EventConsentAuthority.signer_guest_id == guest.id))).all()
            for authority in authorities:
                authority.active = False
    if data.is_vip is not None:
        guest.is_vip = data.is_vip
    if data.sms_consent is not None:
        guest.sms_consent = data.sms_consent
    if data.whatsapp_consent is not None:
        guest.whatsapp_consent = data.whatsapp_consent

    # Manual table/seat assignment. "" clears; a value validates the table and
    # guards against double-booking the same seat (409).
    if data.table_id is not None:
        new_table_id = data.table_id.strip() or None
        if new_table_id:
            table = await db.get(SeatingTable, new_table_id)
            if not table or table.event_id != event_id:
                raise HTTPException(404, "Table not found for this event")
            # Capacity guard: don't over-fill a table. Only enforced when moving
            # the guest onto a different table; counts other guests already there
            # (incl. table-only assignments the seat-clash check below can't see).
            if guest.table_id != new_table_id:
                others = await db.scalar(
                    select(func.count(Guest.id)).where(
                        Guest.table_id == new_table_id, Guest.id != guest.id
                    )
                ) or 0
                if others >= table.capacity:
                    raise HTTPException(409, f"{table.name} is full (capacity {table.capacity}).")
    # Resolve the intended final (table, seat) so the clash check runs on the
    # would-be values BEFORE we mutate `guest` — otherwise the query autoflushes
    # our pending change into the unique index and raises there.
    final_table = new_table_id if data.table_id is not None else guest.table_id
    if data.table_id is not None and new_table_id is None:
        final_seat = None  # no table → no seat
    elif data.seat_number is not None:
        final_seat = data.seat_number.strip() or None
    else:
        final_seat = guest.seat_number

    # Seat must be a real seat on the table (1..capacity). Bounding to capacity
    # is what makes concurrent manual assignment overflow-proof: only `capacity`
    # distinct seats can exist, and the unique index rejects any duplicate — so
    # two admins can't both land a guest on the same full table via different
    # out-of-range seat numbers.
    if final_table and final_seat:
        seat_table = await db.get(SeatingTable, final_table)
        if seat_table and (not str(final_seat).isdigit() or not (1 <= int(final_seat) <= seat_table.capacity)):
            raise HTTPException(400, f"Seat number must be between 1 and {seat_table.capacity} for {seat_table.name}.")

    # Reject a seat already held by another guest on the same table.
    if final_table and final_seat:
        clash = await db.scalar(
            select(Guest).where(
                Guest.event_id == event_id,
                Guest.table_id == final_table,
                Guest.seat_number == final_seat,
                Guest.id != guest.id,
            )
        )
        if clash:
            raise HTTPException(409, f"Seat {final_seat} on that table is already taken by {clash.first_name} {clash.last_name}.")

    if data.table_id is not None:
        guest.table_id = new_table_id
        if new_table_id is None:
            guest.seat_number = None  # no table → no seat
    if data.seat_number is not None:
        guest.seat_number = data.seat_number.strip() or None

    # Unique index backstop for a concurrent seat grab between check and commit.
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, f"Seat {guest.seat_number} on that table was just taken — refresh and pick another seat.")
    await sync_guest_progress(event_id, guest.id, db, source="admin")
    queue_guest_sync(db, guest, event=event)
    await db.commit()
    await db.refresh(guest)
    return guest


# ── Manual check-in (no QR) ─────────────────────────────────────────────────────

def _mask_phone(phone: str | None) -> str | None:
    """Show only the last 4 digits, mask the rest (privacy on the search list)."""
    if not phone:
        return None
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) <= 4:
        return phone
    return "•" * (len(digits) - 4) + digits[-4:]


@router.get("/{event_id}/guests/search")
async def search_guests(
    event_id: str,
    q: str = "",
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_official),
):
    """Manual attendance search across name and phone.

    It is available when manual check-in or guest checkout is enabled, and is
    always restricted to staff assigned to the event.
    """
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    if not (event.manual_checkin_enabled or event.checkout_enabled):
        raise HTTPException(403, "Manual check-in and check-out are not enabled for this event")
    blocked = await checkin_guard(event, current_user, db)
    if blocked:
        raise HTTPException(403, blocked.message)

    term = (q or "").strip().lower()
    if len(term) < 2:
        return []
    p = f"%{term}%"
    rows = (await db.execute(
        select(Guest).where(
            Guest.event_id == event_id,
            or_(
                func.lower(Guest.first_name).like(p),
                func.lower(Guest.last_name).like(p),
                func.lower(Guest.first_name + " " + Guest.last_name).like(p),
                func.lower(func.coalesce(Guest.phone, "")).like(p),
            ),
        ).order_by(Guest.admitted, Guest.last_name, Guest.first_name).limit(25)
    )).scalars().all()

    table_ids = {g.table_id for g in rows if g.table_id}
    names: dict[str, str] = {}
    if table_ids:
        names = dict((await db.execute(
            select(SeatingTable.id, SeatingTable.name).where(SeatingTable.id.in_(table_ids))
        )).all())

    latest_directions: dict[str, str] = {}
    guest_ids = [g.id for g in rows]
    if guest_ids:
        normal_scans = (await db.execute(
            select(ScanEvent.guest_id, ScanEvent.direction)
            .where(
                ScanEvent.event_id == event_id,
                ScanEvent.guest_id.in_(guest_ids),
                ScanEvent.zone_id.is_(None),
                ScanEvent.denied.is_(False),
            )
            .order_by(ScanEvent.scanned_at.desc())
        )).all()
        for guest_id, direction in normal_scans:
            latest_directions.setdefault(guest_id, direction)

    return [{
        "id": g.id,
        "first_name": g.first_name,
        "last_name": g.last_name,
        "full_name": f"{g.first_name} {g.last_name}".strip(),
        "phone_masked": _mask_phone(g.phone),
        "table_name": names.get(g.table_id),
        "seat_number": g.seat_number,
        "is_vip": g.is_vip,
        "admitted": g.admitted,
        "admitted_at": g.admitted_at.isoformat() if g.admitted_at else None,
        "checked_out": latest_directions.get(g.id) == "out",
        "rsvp_status": g.rsvp_status,
        # Authenticated scanner staff need the pass for shared-pass preflight
        # during ordinary admission as well as audited zone scans.
        "qr_token": g.qr_token,
    } for g in rows]


async def _allowed_section_ids(event_id, user, db) -> set[str] | None:
    """The table-group ids this user may route door check-ins into, or None when
    unrestricted (all sections). Unrestricted = the member has no per-section rows,
    which also covers admins/superadmins who have no EventUser row for the event."""
    eu = await db.scalar(select(EventUser).where(EventUser.event_id == event_id, EventUser.user_id == user.id))
    if not eu:
        return None
    ids = set((await db.execute(
        select(EventUserSection.table_group_id).where(EventUserSection.event_user_id == eu.id)
    )).scalars())
    return ids or None


async def _member_section(event, user, section_id, db) -> str | None:
    """Resolve which section (table group) a door check-in routes to under section
    mode, honoring the staffer's assignment:
      - a chosen section is validated and must be one they're allowed;
      - with no choice, auto-route only when they're restricted to exactly one.
    """
    allowed = await _allowed_section_ids(event.id, user, db)
    if section_id:
        if allowed is not None and section_id not in allowed:
            raise HTTPException(403, "You are not assigned to this section")
        grp = await db.get(TableGroup, section_id)
        if not grp or grp.event_id != event.id:
            raise HTTPException(404, "Section not found for this event")
        return section_id
    if allowed is not None and len(allowed) == 1:
        return next(iter(allowed))
    return None


async def _resolve_section_group(event, user, section_id, db) -> str | None:
    """Walk-in routing. Section mode ON → the staffer's assigned/active section
    (an explicit group choice is not offered here, by design — see
    _member_section). OFF → an explicit table-group choice when
    walk_in_group_choice_enabled allows it, else the event's single
    walk_in_table_group_id (legacy behavior, still the default when the toggle
    is on but staff leave the picker unset)."""
    if event.section_mode_enabled:
        return await _member_section(event, user, section_id, db)
    if event.walk_in_group_choice_enabled and section_id:
        grp = await db.get(TableGroup, section_id)
        if not grp or grp.event_id != event.id:
            raise HTTPException(404, "Table group not found for this event")
        return section_id
    return event.walk_in_table_group_id or None


@router.post("/{event_id}/guests/walk-in", response_model=ScanResult)
async def register_walk_in(
    event_id: str,
    body: WalkInRegister,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_official),
):
    """Register a walk-in guest at the door: create the guest, auto-assign them to
    a table group, and admit — all in one step (no QR). When section mode is on the
    guest is routed to the scanner's active section (body.table_group_id); otherwise
    to the event's single walk_in_table_group_id."""
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    if not (event.walk_in_enabled or event.manual_checkin_enabled):
        raise HTTPException(403, "Walk-in registration is not enabled for this event")
    blocked = await checkin_guard(event, current_user, db)
    if blocked:
        return blocked
    first = (body.first_name or "").strip()
    if not first:
        raise HTTPException(400, "Guest name is required")
    group_id = await _resolve_section_group(event, current_user, body.table_group_id, db)
    phone = _normalize_phone(body.phone.strip()) if (body.phone or "").strip() else None
    guest = Guest(
        event_id=event_id, first_name=first, last_name=(body.last_name or "").strip(),
        email=str(body.email).strip().lower() if body.email else None,
        phone=phone, qr_generated_at=datetime.utcnow(),
        assigned_table_group_id=group_id,
        is_walk_in=True,
    )
    db.add(guest)
    await db.flush()
    return await perform_admission(guest, event, background_tasks, db)


@router.post("/{event_id}/guests/{guest_id}/checkin", response_model=ScanResult)
async def manual_checkin(
    event_id: str,
    guest_id: str,
    background_tasks: BackgroundTasks,
    table_group_id: str | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_official),
):
    """Admit a guest by id (manual check-in) — runs the exact same admission flow
    as a QR scan (seat assignment, notifications, SSE broadcast).

    Section mode: if the device passes its active section (table_group_id) and the
    guest has NO table group yet, route them into that section. A guest who already
    has a group keeps it — the section never overrides an existing assignment."""
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    if not event.manual_checkin_enabled:
        raise HTTPException(403, "Manual check-in is not enabled for this event")
    guest = await db.get(Guest, guest_id)
    if not guest or guest.event_id != event_id:
        return ScanResult(status="invalid", message="Guest not found for this event.")
    blocked = await checkin_guard(event, current_user, db, guest=guest)
    if blocked:
        return blocked
    if event.section_mode_enabled and not guest.assigned_table_group_id:
        sec = await _member_section(event, current_user, table_group_id, db)
        if sec:
            guest.assigned_table_group_id = sec
    return await perform_admission(guest, event, background_tasks, db)


@router.post("/{event_id}/guests/{guest_id}/checkout", response_model=ScanResult)
async def manual_checkout(
    event_id: str,
    guest_id: str,
    body: ScanCheckoutRequest | None = Body(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_official),
):
    """Record a guest's exit by selecting them in manual attendance search."""
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    guest = await db.get(Guest, guest_id)
    if not guest or guest.event_id != event_id:
        return ScanResult(status="invalid", message="Guest not found for this event.")
    return await perform_checkout(
        guest, event, current_user, db,
        guardian_token=(body.guardian_token if body else None),
        guardian_guest_id=(body.guardian_guest_id if body else None),
    )


async def _notify_unadmit(event: Event, guest: Guest, db: AsyncSession, background_tasks: BackgroundTasks) -> None:
    """Best-effort notice to a guest whose admission was just reversed.

    Ad hoc, not templated (no organizer override) -- this is a rare
    corrective action, not a campaign. Reuses the same channel-eligibility
    (consent + paid gate) and credit-ledger machinery as every other guest
    send in this file so it can't bypass consent or double-charge credits.
    Never raises -- a messaging failure must not fail the un-admit itself.
    """
    paid_ok = can_use_paid_channels(event)
    chosen = channels_for_flow(event, guest, "unadmit", paid_ok=paid_ok)
    text = (
        f"Hi {guest.first_name}, your check-in at {event.name} was just updated "
        f"by event staff. Please see a staff member if you have questions."
    )
    if "email" in chosen and guest.email:
        safe_name = html.escape(guest.first_name)
        safe_event = html.escape(event.name)
        html_body = (
            f"<p>Hi {safe_name},</p>"
            f"<p>Your check-in at <strong>{safe_event}</strong> was just updated by event staff. "
            f"If you have questions, please see a staff member.</p>"
        )
        background_tasks.add_task(
            send_simple_email, guest.email, f"Check-in update — {event.name}", html_body,
            event_id=event.id, guest_id=guest.id, message_kind="unadmit_notice",
        )
    if "sms" in chosen and guest.phone and await reserve_message_credit(event, "sms", db=db, guest_id=guest.id):
        background_tasks.add_task(send_with_credit_ledger, last_credit_ledger_id(event), messaging.send_custom_sms, phone=guest.phone, body=text)
    if "whatsapp" in chosen and guest.phone and await reserve_message_credit(event, "whatsapp", db=db, guest_id=guest.id):
        background_tasks.add_task(send_with_credit_ledger, last_credit_ledger_id(event), messaging.send_custom_whatsapp, phone=guest.phone, body=text)


@router.post("/{event_id}/guests/{guest_id}/unadmit", response_model=GuestOut)
async def unadmit_guest(
    event_id: str,
    guest_id: str,
    background_tasks: BackgroundTasks,
    body: dict = Body(default={}),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_guest_manage_access),
):
    """Reverse a mistaken admission and release the guest's seat.

    Distinct from checkout: checkout just logs an exit and leaves the guest
    admitted/seated (they can walk back in). This clears admitted state and
    table/seat entirely, so the seat becomes available to another guest --
    for correcting a wrong scan, or freeing a no-show's seat for a walk-in.
    Gated behind guest-manage (not the door-scanner `require_official`) since
    it undoes state the scanner flow can't, and shouldn't be a routine
    door action -- reachable from both the Guests list and the manual
    check-in search, but a lower-privilege staff account gets a clear 403
    rather than silently being allowed.

    Body: {"notify": bool} -- optionally message the guest across their
    consented channels explaining their check-in status changed.
    """
    guest = await db.get(Guest, guest_id)
    if not guest or guest.event_id != event_id:
        raise HTTPException(404, "Guest not found")
    if not guest.admitted:
        raise HTTPException(400, "Guest has not been admitted")

    guest.admitted = False
    guest.admitted_at = None
    guest.admit_notified = False
    guest.table_id = None
    guest.seat_number = None
    # held_seat is this guest's own hold on an adjacent seat for a not-yet-
    # arrived partner (see assign_next_seat) -- also released, since this
    # guest is leaving the table entirely.
    guest.held_seat = None
    await db.commit()
    await db.refresh(guest)

    if body.get("notify"):
        event = await db.get(Event, event_id)
        if event:
            await _notify_unadmit(event, guest, db, background_tasks)
            # Paid-channel reservations lock the organization wallet. Release
            # that lock before background email metering opens its own session.
            await db.commit()

    await broadcast(event_id, {
        "type": "unadmitted",
        "guest_id": guest.id,
        "name": f"{guest.first_name} {guest.last_name}",
    })
    return guest


@router.get("/{event_id}/my-sections")
async def my_sections(
    event_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_official),
):
    """Sections (table groups) the signed-in staffer may check guests into on the
    scanner. Restricted members get only their assigned sections; everyone else
    (unassigned/admin) gets all of the event's groups. One result → auto-route on
    the device; two or more → the device shows a picker limited to these."""
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    groups = (await db.execute(
        select(TableGroup).where(TableGroup.event_id == event_id)
        .order_by(TableGroup.sort_order, TableGroup.name)
    )).scalars().all()
    allowed = await _allowed_section_ids(event_id, current_user, db)
    if allowed is not None:
        groups = [g for g in groups if g.id in allowed]
    return {
        "section_mode_enabled": bool(event.section_mode_enabled),
        "sections": [{"id": g.id, "name": g.name} for g in groups],
    }


async def delete_guest_cascade(event_id: str, guest_id: str, background_tasks: BackgroundTasks, db: AsyncSession) -> bool:
    """Shared cascade-delete body used by both the internal admin endpoint
    below and the public API's write endpoint (public_api.py) — one cleanup
    block covering every table with a guest_id foreign key, instead of two
    copies to keep in sync. Returns False (no-op) if the guest doesn't exist
    in this event; caller decides how to respond."""
    from ..services.junior_safety import lock_event
    event = await lock_event(db, event_id)
    guest = await db.get(Guest, guest_id)
    if not guest or guest.event_id != event_id:
        return False
    # Protect existing custody even if an older client disabled the feature.
    from ..junior_models import JuniorChild,JuniorContact
    custody=await db.scalar(select(JuniorChild).where(JuniorChild.event_id==event_id,JuniorChild.guest_id==guest_id).with_for_update())
    if custody and custody.location not in ('not_arrived','released'):
        raise HTTPException(409,'This child is currently in Junior Platform custody. Resolve their JP movement before deleting the guest.')
    linked=await db.scalar(select(JuniorChild.id).join(JuniorContact,JuniorContact.child_id==JuniorChild.id).where(JuniorChild.event_id==event_id,JuniorContact.guardian_guest_id==guest_id,JuniorChild.location.not_in(('not_arrived','released'))).limit(1))
    if linked:raise HTTPException(409,'This guardian is linked to a child currently in Junior Platform custody. Update their contact instead of deleting them.')
    was_active = guest.rsvp_status not in ("declined", "waitlisted")
    await db.execute(
        Guest.__table__.update()
        .where(Guest.event_id == event_id, Guest.partner_guest_id == guest_id)
        .values(partner_guest_id=None)
    )
    # A guest can be recorded as the RSVP submitter for other guests (e.g. a
    # parent submitting for a child) -- same dangling-FK risk as partner_guest_id.
    await db.execute(
        Guest.__table__.update()
        .where(Guest.event_id == event_id, Guest.rsvp_submitter_guest_id == guest_id)
        .values(rsvp_submitter_guest_id=None)
    )
    await db.execute(delete(GuestExperienceProgress).where(GuestExperienceProgress.guest_id == guest_id))
    await db.execute(delete(FeedbackSubmission).where(FeedbackSubmission.guest_id == guest_id))
    await db.execute(delete(ExperienceEvent).where(ExperienceEvent.guest_id == guest_id))
    await db.execute(delete(ConsentSignature).where(ConsentSignature.guest_id == guest_id))
    await db.execute(delete(EventFormSubmission).where(EventFormSubmission.guest_id == guest_id))
    await db.execute(EventFormSubmission.__table__.update().where(EventFormSubmission.signer_guest_id == guest_id).values(signer_guest_id=None))
    await db.execute(delete(EventConsentAuthority).where(or_(EventConsentAuthority.guest_id == guest_id, EventConsentAuthority.signer_guest_id == guest_id)))
    await db.execute(delete(AttendanceRecord).where(AttendanceRecord.guest_id == guest_id))
    await db.execute(delete(ScanEvent).where(ScanEvent.guest_id == guest_id))
    await db.execute(delete(GuestTagLink).where(GuestTagLink.guest_id == guest_id))
    await db.execute(delete(GuestShipment).where(GuestShipment.guest_id == guest_id))
    await db.execute(delete(GuestMenuChoice).where(GuestMenuChoice.guest_id == guest_id))
    await db.execute(delete(RSVPAnswer).where(RSVPAnswer.guest_id == guest_id))
    await db.execute(delete(EventMessageRead).where(EventMessageRead.guest_id == guest_id))
    await db.execute(delete(EventMessageDeliveryLog).where(EventMessageDeliveryLog.guest_id == guest_id))
    await db.execute(delete(EventMessage).where(EventMessage.guest_id == guest_id))
    await db.execute(delete(EventMessageThread).where(EventMessageThread.guest_id == guest_id))
    # The next several guest_id columns are NOT NULL, so these rows must be
    # deleted, not detached -- each added by a later feature that didn't
    # update this shared cascade, which left deleting an affected guest
    # 500ing on the FK (found and fixed one at a time; audited the full set
    # of guest_id-referencing tables in models.py to close the rest here
    # rather than wait for each to surface as its own incident).
    await db.execute(delete(ScheduledCommunicationDelivery).where(ScheduledCommunicationDelivery.guest_id == guest_id))
    await db.execute(delete(GuestMealFulfillment).where(GuestMealFulfillment.guest_id == guest_id))
    await db.execute(delete(GuestMealService).where(GuestMealService.guest_id == guest_id))
    await db.execute(delete(GuestPushSubscription).where(GuestPushSubscription.guest_id == guest_id))
    await db.execute(delete(EventReminderSend).where(EventReminderSend.guest_id == guest_id))
    # Delivery, credit-ledger, inbound-email-match, and push-outbox records are
    # event-level audit/queue records. Keep them, but detach the deleted guest
    # so their foreign keys do not prevent removal.
    await db.execute(
        EmailDeliveryEvent.__table__.update()
        .where(EmailDeliveryEvent.guest_id == guest_id)
        .values(guest_id=None)
    )
    await db.execute(
        MessageCreditLedger.__table__.update()
        .where(MessageCreditLedger.guest_id == guest_id)
        .values(guest_id=None)
    )
    await db.execute(
        InboundEmail.__table__.update()
        .where(InboundEmail.matched_guest_id == guest_id)
        .values(matched_guest_id=None)
    )
    await db.execute(
        PushOutbox.__table__.update()
        .where(PushOutbox.guest_id == guest_id)
        .values(guest_id=None)
    )
    queue_guest_remove(db, event_id=event_id, guest_id=guest_id)
    await db.delete(guest)
    if event and was_active:
        await _promote_from_waitlist(background_tasks, event, db)
    await db.commit()
    return True


@router.delete("/{event_id}/guests/{guest_id}", status_code=204)
async def delete_guest(event_id: str, guest_id: str, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_manage_access)):
    if not await delete_guest_cascade(event_id, guest_id, background_tasks, db):
        raise HTTPException(404, "Guest not found")


@router.post("/{event_id}/guests/generate-qr")
async def generate_qr_codes(event_id: str, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_manage_access)):
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")

    result = await db.execute(
        select(Guest).where(Guest.event_id == event_id, Guest.qr_generated_at == None)
    )
    guests = result.scalars().all()

    for guest in guests:
        guest.qr_generated_at = datetime.utcnow()

    await db.commit()
    return {"generated": len(guests)}


@router.post("/{event_id}/guests/send-invites")
async def send_invites(event_id: str, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_manage_access)):
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")

    result = await db.execute(
        select(Guest).where(
            Guest.event_id == event_id,
            Guest.qr_generated_at != None,
            Guest.invite_sent_at == None,
        )
    )
    guests = result.scalars().all()

    overrides = await load_overrides(event_id, db)
    for guest in guests:
        ok = await _dispatch_invite(background_tasks, event, guest, db, overrides)
        guest.invite_sent_at = datetime.utcnow()
        guest.invite_status = "sent" if ok else "failed"

    await db.commit()
    return {"queued": len(guests)}


@router.post("/{event_id}/guests/send-preview")
async def preview_invites(event_id: str, body: dict = Body(default={}), db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_manage_access)):
    from ..services.credit_balance import available_credits, credit_scope
    from ..entitlements import channel_weight
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    query = select(Guest).where(Guest.event_id == event_id)
    if body.get("guest_ids"):
        query = query.where(Guest.id.in_(body["guest_ids"]))
    if not body.get("force"):
        query = query.where(Guest.invite_sent_at.is_(None))
    guests = list((await db.scalars(query)).all())
    counts = {c: 0 for c in ("email", "sms", "whatsapp", "mms")}
    from ..services.guest_delivery import CHANNELS, contact_reason
    breakdown = {c: {} for c in CHANNELS}
    blocked = unreachable = 0
    for guest in guests:
        reminder = event.invite_mode == "closed" and body.get("force") and guest.invite_sent_at and guest.rsvp_status == "invited"
        if not _invite_recipients_allowed(event, guest, reminder=bool(reminder)):
            blocked += 1
            for c in CHANNELS: breakdown[c]['Safety blocked'] = breakdown[c].get('Safety blocked',0)+1
            continue
        chosen = channels_for_flow(event, guest, "reminder" if reminder else "invite", paid_ok=can_use_paid_channels(event))
        for c in CHANNELS:
            reason = 'Eligible' if c in chosen else (contact_reason(event,guest,c) or 'Not selected by channel policy or entitlement')
            if c == 'mms' and c in chosen and (event.invite_mode == 'closed' or not messaging.mms_ready()): reason = 'MMS unavailable for this configuration'
            breakdown[c][reason] = breakdown[c].get(reason,0)+1
        if event.invite_mode == 'closed' or not messaging.mms_ready(): chosen = set(chosen) - {'mms'}
        if not chosen:
            unreachable += 1
        for channel in chosen:
            counts[channel] += 1
    return {"recipients": len(guests), "channels": counts, "breakdown": breakdown, "blocked": blocked, "unreachable": unreachable,
            "estimated_credits": round(sum(count * channel_weight(channel, org_id=event.org_id) for channel, count in counts.items()), 2),
            "balance": await available_credits(db, event), "balance_scope": credit_scope(),
            "note": "Estimate before delivery. Provider readiness, message length and available credits are rechecked when sending."}


@router.post("/{event_id}/guests/send-batch")
async def send_invites_batch(
    event_id: str,
    body: dict = Body(default={}),
    background_tasks: BackgroundTasks = None,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_guest_manage_access),
):
    """Send (or resend) invites in bulk.

    Body:
      guest_ids: list[str] | None  — if omitted, applies to all guests in the event
      force: bool                  — if true, re-send even to already-invited guests
                                     (otherwise only unsent guests get the email)
    """
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")

    guest_ids = body.get("guest_ids") or []
    force = bool(body.get("force", False))

    q = select(Guest).where(Guest.event_id == event_id)
    if guest_ids:
        q = q.where(Guest.id.in_(guest_ids))
    if not force:
        q = q.where(Guest.invite_sent_at == None)  # noqa: E711

    guests = (await db.execute(q)).scalars().all()

    for guest in guests:
        reminder = (
            event.invite_mode == "closed"
            and force
            and bool(guest.invite_sent_at)
            and guest.rsvp_status == "invited"
        )
        if not _invite_recipients_allowed(event, guest, reminder=reminder):
            raise HTTPException(
                403,
                "One or more recipients are blocked by the environment outbound-safety policy",
            )

    queued = 0
    now = datetime.utcnow()
    overrides = await load_overrides(event_id, db)
    for guest in guests:
        # Auto-generate QR timestamp on first send so it can also be a no-op for never-touched guests.
        if not guest.qr_generated_at:
            guest.qr_generated_at = now
        rsvp_template_key = (
            "rsvp_reminder"
            if event.invite_mode == "closed" and force and guest.invite_sent_at and guest.rsvp_status == "invited"
            else "rsvp_invitation"
        )
        ok = await _dispatch_invite(background_tasks, event, guest, db, overrides, rsvp_template_key)
        guest.invite_sent_at = now
        guest.invite_status = "sent" if ok else "failed"
        queued += 1

    await db.commit()
    return {"queued": queued, "force": force, "scope": "selected" if guest_ids else "all"}


@router.post("/{event_id}/guests/{guest_id}/resend-invite")
async def resend_invite(event_id: str, guest_id: str, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_manage_access)):
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    guest = await db.get(Guest, guest_id)
    if not guest or guest.event_id != event_id:
        raise HTTPException(404, "Guest not found")
    # Open mode emails a ticket (needs a QR); closed mode emails an RSVP link (no QR yet).
    if event.invite_mode != "closed" and not guest.qr_generated_at:
        raise HTTPException(400, "Generate QR codes first before sending invites")
    if not _invite_recipients_allowed(event, guest):
        raise HTTPException(403, "Recipient blocked by the environment outbound-safety policy")

    ok = await _dispatch_invite(background_tasks, event, guest, db, await load_overrides(event_id, db))
    guest.invite_sent_at = datetime.utcnow()
    guest.invite_status = "sent" if ok else "failed"
    queue_guest_sync(db, guest, event=event)
    await db.commit()
    return {"ok": True}


@router.post("/{event_id}/guests/{guest_id}/resend-email")
async def resend_guest_email(
    event_id: str,
    guest_id: str,
    background_tasks: BackgroundTasks,
    body: dict = Body(...),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_guest_manage_access),
):
    """Resend a specific guest-facing email from the portal."""
    kind = (body.get("kind") or "").strip()
    allowed = {"invitation", "admission", "experience_next_steps", "consent_copy"}
    if kind not in allowed:
        raise HTTPException(400, f"kind must be one of: {', '.join(sorted(allowed))}")

    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    guest = await db.get(Guest, guest_id)
    if not guest or guest.event_id != event_id:
        raise HTTPException(404, "Guest not found")
    if not guest.email:
        raise HTTPException(400, "Guest does not have an email address")

    overrides = await load_overrides(event_id, db)
    if kind == "invitation":
        if event.invite_mode != "closed" and not guest.qr_generated_at:
            raise HTTPException(400, "Generate QR codes first before sending invites")
        ok = await _dispatch_invite(background_tasks, event, guest, db, overrides)
        guest.invite_sent_at = datetime.utcnow()
        guest.invite_status = "sent" if ok else "failed"
        await db.commit()
        return {"ok": ok, "kind": kind}

    if kind == "admission":
        if not guest.admitted:
            raise HTTPException(400, "Guest has not been admitted yet")
        ok = await queue_admission_email(background_tasks, event, guest, db)
        return {"ok": ok, "kind": kind}

    if kind == "consent_copy":
        ok = await queue_consent_copy_email(background_tasks, event, guest, db)
        return {"ok": ok, "kind": kind}

    ok = await _dispatch_experience_next_steps(background_tasks, event, guest, db, overrides)
    return {"ok": ok, "kind": kind}


@router.post("/{event_id}/guests/{guest_id}/approve")
async def approve_rsvp(event_id: str, guest_id: str, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_manage_access)):
    """Approve a pending self-registered RSVP: confirm the guest, issue their QR,
    and send the ticket. No-op-safe if the guest is already confirmed."""
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    guest = await db.get(Guest, guest_id)
    if not guest or guest.event_id != event_id:
        raise HTTPException(404, "Guest not found")

    now = datetime.utcnow()
    guest.rsvp_status = "confirmed"
    if not guest.qr_generated_at:
        guest.qr_generated_at = now
    guest.invite_sent_at = now
    overrides = await load_overrides(event_id, db)
    ok = await dispatch_approval_accepted(background_tasks, event, guest, db, overrides)
    if not ok:
        ok = await _dispatch_invite(background_tasks, event, guest, db, overrides)
    guest.invite_status = "sent" if ok else "failed"
    queue_guest_sync(db, guest, event=event)
    await db.commit()
    return {"ok": True, "rsvp_status": "confirmed"}


@router.post("/{event_id}/guests/{guest_id}/reject")
async def reject_rsvp(event_id: str, guest_id: str, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_manage_access)):
    """Reject a pending RSVP — marks the guest declined (no ticket) and notifies
    them via the 'approval_rejected' template. Keeps the record for history."""
    event = await db.get(Event, event_id)
    guest = await db.get(Guest, guest_id)
    if not guest or guest.event_id != event_id:
        raise HTTPException(404, "Guest not found")
    guest.rsvp_status = "declined"
    guest.rsvp_responded_at = datetime.utcnow()
    if event and event.notify_rsvp_responses:
        await dispatch_simple_notice(background_tasks, event, guest, db, "approval_rejected",
                               await load_overrides(event_id, db))
    queue_guest_sync(db, guest, event=event)
    if event:
        await _promote_from_waitlist(background_tasks, event, db)
    await db.commit()
    return {"ok": True, "rsvp_status": "declined"}


@router.get("/{event_id}/waitlist")
async def list_waitlist(event_id: str, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_view_access)):
    """Guests currently queued on the capacity waitlist, oldest first — the
    order they'd be auto-promoted in as spots free up."""
    guests = (await db.execute(
        select(Guest)
        .where(Guest.event_id == event_id, Guest.rsvp_status == "waitlisted")
        .order_by(Guest.waitlisted_at.asc())
    )).scalars().all()
    return [
        {
            "id": g.id,
            "first_name": g.first_name,
            "last_name": g.last_name,
            "email": g.email,
            "phone": g.phone,
            "waitlisted_at": g.waitlisted_at,
        }
        for g in guests
    ]


@router.post("/{event_id}/guests/{guest_id}/promote")
async def promote_from_waitlist(event_id: str, guest_id: str, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_manage_access)):
    """Manually promote a specific waitlisted guest — lets staff pick who goes
    next instead of strict first-in-first-out."""
    event = await db.get(Event, event_id)
    if not event:
        raise HTTPException(404, "Event not found")
    guest = await db.get(Guest, guest_id)
    if not guest or guest.event_id != event_id:
        raise HTTPException(404, "Guest not found")
    if guest.rsvp_status != "waitlisted":
        raise HTTPException(409, "Guest is not on the waitlist")
    from ..services.capacity_waitlist import enabled,full
    if enabled(event):
        event=await db.scalar(select(Event).where(Event.id==event_id).with_for_update().execution_options(populate_existing=True))
        if await full(db,event):raise HTTPException(409,'All confirmed places are taken. The guest remains on the waiting list.')
    promoted = await _promote_from_waitlist(background_tasks, event, db, guest=guest)
    await db.commit()
    return {"ok": True, "rsvp_status": promoted.rsvp_status if promoted else guest.rsvp_status}


@router.post("/{event_id}/guests/{guest_id}/invite-token")
async def ensure_invite_token(event_id: str, guest_id: str, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_manage_access)):
    """Mint (or return) a guest's personal RSVP-link token so the planner can
    copy /r/{token} from the dashboard without having to send the invite first."""
    guest = await db.get(Guest, guest_id)
    if not guest or guest.event_id != event_id:
        raise HTTPException(404, "Guest not found")
    if not guest.invite_token:
        guest.invite_token = str(uuid.uuid4())
        await db.commit()
        await db.refresh(guest)
    event = await db.get(Event, event_id)
    return {
        "invite_token": guest.invite_token,
        "invite_url": f"{event.checkin_base_url.rstrip('/')}/r/{guest.invite_token}",
    }


@router.get("/{event_id}/guests/{guest_id}/qr.png")
async def get_guest_qr(event_id: str, guest_id: str, db: AsyncSession = Depends(get_db)):
    guest = await db.get(Guest, guest_id)
    if not guest or guest.event_id != event_id:
        raise HTTPException(404, "Guest not found")
    event = await db.get(Event, event_id)
    qr_bytes = generate_qr_bytes(guest.qr_token, event.checkin_base_url)
    return Response(content=qr_bytes, media_type="image/png")

@router.get("/{event_id}/guests/delivery-summary")
async def guest_delivery_summary(event_id: str, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_view_access)):
    from ..services.guest_delivery import CHANNELS, evidence, guest_summary
    event = await db.get(Event, event_id)
    if not event: raise HTTPException(404, "Event not found")
    guests = list((await db.scalars(select(Guest).where(Guest.event_id == event_id))).all())
    records = await evidence(db, event_id, [g.id for g in guests])
    grouped = defaultdict(list)
    for r in records: grouped[r['guest_id']].append(r)
    rows = [guest_summary(event,g,grouped[g.id]) for g in guests]
    counts = {c: {s: sum(g['channels'][c]['status'] == s for g in rows) for s in ('delivered','read','accepted','pending','failed','skipped','not_selected','not_attempted','unknown')} for c in CHANNELS}
    return dict(guests=rows,counts=counts,total=len(rows),timezone=event.timezone or 'UTC',scope='Latest recorded state per guest per channel, across all message types. Counts overlap across channels; they are not unique deliveries or batch totals.')

@router.get("/{event_id}/guests/{guest_id}/delivery-history")
async def guest_delivery_history(event_id: str, guest_id: str, db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_view_access)):
    from ..services.guest_delivery import evidence
    guest = await db.get(Guest,guest_id)
    if not guest or guest.event_id != event_id: raise HTTPException(404, "Guest not found")
    return dict(records=await evidence(db,event_id,[guest_id]),note='Only stored evidence is shown. Credit-ledger entries are not proof of delivery. Historical skipped sends may not have been recorded.')


async def _dispatch_invite(background_tasks, event, guest, db, overrides=None, rsvp_template_key="rsvp_invitation", selected_channel=None):
    from ..services.guest_delivery import CHANNELS, contact_reason
    watched = [selected_channel] if selected_channel else [c for c in CHANNELS if getattr(event, 'notify_'+c, False)]
    flow = 'reminder' if event.invite_mode == 'closed' and rsvp_template_key != 'rsvp_invitation' else 'invite'
    chosen = channels_for_flow(event,guest,flow,paid_ok=can_use_paid_channels(event))
    for channel in watched:
        reason = contact_reason(event, guest, channel)
        if not reason and channel == 'mms' and (event.invite_mode == 'closed' or not messaging.mms_ready()):
            reason = 'MMS unavailable for this configuration'
        status = 'skipped' if reason else 'requested'
        if not reason and channel not in chosen:
            status, reason = 'not_selected', 'Not selected by channel policy or paid-channel entitlement'
        db.add(EventMessageDeliveryLog(event_id=event.id,guest_id=guest.id,channel=channel,
            recipient=guest.email if channel == 'email' else guest.phone,
            status=status,error_message=reason))
    return await _dispatch_invite_impl(background_tasks,event,guest,db,overrides,rsvp_template_key,selected_channel)

@router.post("/{event_id}/guests/{guest_id}/retry-channel")
async def retry_guest_channel(event_id: str, guest_id: str, background_tasks: BackgroundTasks, body: dict = Body(default={}), db: AsyncSession = Depends(get_db), _: User = Depends(require_guest_manage_access)):
    from ..services.guest_delivery import CHANNELS, contact_reason
    from ..services.credit_balance import available_credits
    from ..entitlements import channel_weight
    channel = body.get('channel')
    if channel not in CHANNELS: raise HTTPException(400,'Choose email, WhatsApp, SMS or MMS')
    event = await db.get(Event,event_id)
    guest = await db.get(Guest,guest_id)
    if not event or not guest or guest.event_id != event_id: raise HTTPException(404,'Guest not found')
    reason = contact_reason(event,guest,channel)
    allowed = _invite_recipients_allowed(event,guest)
    chosen = channels_for_flow(event,guest,'invite',paid_ok=can_use_paid_channels(event))
    if not reason and not allowed: reason = 'Recipient blocked by environment safety policy'
    if not reason and channel not in chosen: reason = 'Not selected by event channel policy or paid-channel entitlement'
    if not reason and channel == 'mms' and (event.invite_mode == 'closed' or not messaging.mms_ready()): reason = 'MMS invitation delivery is unavailable for this configuration'
    if not reason and channel != 'email' and await available_credits(db,event) < channel_weight(channel,org_id=event.org_id): reason = 'Insufficient messaging credits'
    if not reason and event.invite_mode != 'closed' and not guest.qr_generated_at: reason = 'Generate the guest pass first'
    if body.get('preview',True) is not False: return dict(channel=channel,eligible=not reason,reason=reason,note='Only this channel is retried. Provider readiness, credits and safety are rechecked at submission; SMS length may require additional credits.')
    if reason: raise HTTPException(409,reason)
    ok = await _dispatch_invite(background_tasks,event,guest,db,await load_overrides(event_id,db),selected_channel=channel)
    if ok:
        guest.invite_sent_at = datetime.utcnow()
        guest.invite_status = 'sent'
    await db.commit()
    return dict(requested=ok,channel=channel,note='Request processed; delivery is not confirmed. Review channel history for provider evidence.' if ok else 'No delivery task was queued. Check credits and provider configuration before retrying.')
