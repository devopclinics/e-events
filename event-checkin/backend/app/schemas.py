from pydantic import HttpUrl, TypeAdapter, BaseModel, ConfigDict, EmailStr, Field, StrictBool, field_validator, model_validator
from datetime import datetime, timezone
from typing import Any, Optional, Literal
from zoneinfo import ZoneInfo, available_timezones


def _validate_external_website_url(value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Website address must be text")
    value = value.strip()
    if not value:
        return None
    if any(ord(char) < 32 or ord(char) == 127 for char in value) or "\\" in value:
        raise ValueError("Enter a full http:// or https:// website address")
    if not value.lower().startswith(("https://", "http://")):
        raise ValueError("Enter a full http:// or https:// website address")
    url = TypeAdapter(HttpUrl).validate_python(value)
    if url.username is not None or url.password is not None:
        raise ValueError("Website addresses must not include login credentials")
    result = str(url)
    if len(result) > 2000:
        raise ValueError("Website address must be at most 2000 characters")
    return result

_VALID_TIMEZONES = available_timezones()


def _validate_iana_timezone(v):
    """Accept only a real IANA zone name (e.g. 'Europe/Zurich'). Event times are
    rendered in this zone, so a typo must fail loudly rather than silently
    falling back to the viewer's browser zone."""
    if v is None:
        return v
    name = v.strip()
    if name not in _VALID_TIMEZONES:
        raise ValueError(f"Unknown timezone '{name}'. Use an IANA name like 'Europe/Zurich'.")
    return name


# ── Auth ─────────────────────────────────────────────────────────────────────

class RegisterRequest(BaseModel):
    name: str
    email: EmailStr
    password: str
    role: Literal["admin", "official"] = "official"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    email: str
    role: str
    created_at: datetime
    # Org-aware flags (populated for the current user by /auth/me).
    is_support_agent: bool = False
    is_platform_superadmin: bool = False
    is_org_admin: bool = False
    # Redesign cohort of the org the user owns/admins (see Organization.redesign_cohort).
    # Used by RedesignGate as a fallback when no event is selected yet.
    redesign_cohort: str = "legacy_only"


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ── Events ───────────────────────────────────────────────────────────────────

class EventCreate(BaseModel):
    is_test: StrictBool = False
    _website_url = field_validator("external_website_url", mode="before")(_validate_external_website_url)
    external_website_url: Optional[str] = Field(default=None, max_length=2000)
    setup_preferences: Optional[dict] = None
    name: str
    # Optional host/organizer/honoree label — blank for events with no such party.
    couples_name: Optional[str] = ""
    # Preset event kind (Wedding, Graduation, Conference, …).
    event_type: Optional[str] = None
    attendance_mode: Literal["rsvp", "ticketed", "hybrid", "private"] = "rsvp"
    event_date: datetime
    # Optional end date/time for events spanning multiple days (e.g. a 3-day
    # conference). When set, must not be before event_date.
    event_end_date: Optional[datetime] = None
    # IANA timezone the event runs in; all event times render in this zone.
    # Required so invite/Hub times are unambiguous rather than viewer-local.
    timezone: str = Field(min_length=1, max_length=80)
    description: Optional[str] = None
    checkin_base_url: str
    venue_name: Optional[str] = None
    venue_address: Optional[str] = None
    hotel_name: Optional[str] = None
    hotel_address: Optional[str] = None
    admission_note: Optional[str] = None
    notify_sms: Optional[bool] = None
    notify_whatsapp: Optional[bool] = None
    rsvp_capacity: Optional[int] = None

    @field_validator("event_date", "event_end_date", mode="after")
    @classmethod
    def strip_tz(cls, v):
        if v is not None and v.tzinfo is not None:
            return v.astimezone(timezone.utc).replace(tzinfo=None)
        return v

    @field_validator("timezone", mode="after")
    @classmethod
    def check_timezone(cls, v):
        return _validate_iana_timezone(v)

    @model_validator(mode="after")
    def check_end_after_start(self):
        if self.event_end_date is not None and self.event_end_date < self.event_date:
            raise ValueError("event_end_date must not be before event_date")
        return self


class EventDuplicateIn(BaseModel):
    """New date (required — the one thing that can never be copied verbatim)
    and an optional name override; everything else is cloned from the source
    event's configuration by the duplicate endpoint."""
    name: Optional[str] = None
    event_date: datetime
    event_end_date: Optional[datetime] = None

    @field_validator("event_date", "event_end_date", mode="after")
    @classmethod
    def strip_tz(cls, v):
        if v is not None and v.tzinfo is not None:
            return v.astimezone(timezone.utc).replace(tzinfo=None)
        return v

    @model_validator(mode="after")
    def check_end_after_start(self):
        if self.event_end_date is not None and self.event_end_date < self.event_date:
            raise ValueError("event_end_date must not be before event_date")
        return self


class EventUpdate(BaseModel):
    _website_url = field_validator("external_website_url", mode="before")(_validate_external_website_url)
    external_website_url: Optional[str] = Field(default=None, max_length=2000)
    name: Optional[str] = None
    couples_name: Optional[str] = None
    event_type: Optional[str] = None
    attendance_mode: Optional[Literal["rsvp", "ticketed", "hybrid", "private"]] = None
    event_date: Optional[datetime] = None
    event_end_date: Optional[datetime] = None
    timezone: Optional[str] = Field(default=None, max_length=80)
    description: Optional[str] = None
    checkin_base_url: Optional[str] = None
    venue_name: Optional[str] = None
    venue_address: Optional[str] = None
    hotel_name: Optional[str] = None
    hotel_address: Optional[str] = None
    admission_note: Optional[str] = None
    notify_email: Optional[bool] = None
    notify_sms: Optional[bool] = None
    notify_whatsapp: Optional[bool] = None

    @field_validator("event_date", "event_end_date", mode="after")
    @classmethod
    def strip_tz(cls, v):
        if v is not None and v.tzinfo is not None:
            return v.astimezone(timezone.utc).replace(tzinfo=None)
        return v

    @field_validator("timezone", mode="after")
    @classmethod
    def check_timezone(cls, v):
        return _validate_iana_timezone(v)

    @model_validator(mode="after")
    def check_end_after_start(self):
        if self.event_end_date is not None and self.event_date is not None and self.event_end_date < self.event_date:
            raise ValueError("event_end_date must not be before event_date")
        return self


class EventSourceUpdate(BaseModel):
    source_auto_invite_sms: Optional[bool] = None
    source_url: Optional[str] = None
    source_sync_interval_seconds: Optional[int] = None
    source_sync_enabled: Optional[bool] = None


class SelfCheckinConfig(BaseModel):
    geofence_enabled: bool = False
    party_enabled: bool = False
    lookup_enabled: bool = False
    latitude: Optional[float] = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    radius_m: int = Field(default=150, ge=25, le=1000)

    @model_validator(mode="after")
    def require_venue(self):
        if self.lookup_enabled and not self.geofence_enabled:
            raise ValueError("Venue-only check-in must be enabled for name, phone or email lookup")
        if self.geofence_enabled and (self.latitude is None or self.longitude is None):
            raise ValueError("Set the venue latitude and longitude before enabling venue-only check-in")
        return self


class EventOut(BaseModel):
    junior_program_enabled: bool = False
    my_feature_permissions: dict[str, str] | None = None
    cancelled: bool = False
    is_test: Optional[bool] = None
    external_website_url: Optional[str] = Field(default=None, max_length=2000)
    menu_selection_timing: str = "after_admission"
    setup_preferences: Optional[dict] = None
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    couples_name: str
    event_type: Optional[str] = None
    attendance_mode: str = "rsvp"
    event_date: datetime
    event_end_date: Optional[datetime] = None
    timezone: Optional[str] = None
    description: Optional[str]
    checkin_base_url: str
    status: str
    seating_enabled: bool
    menu_enabled: bool
    logistics_enabled: bool = False
    registry_enabled: bool = False
    venue_access_enabled: bool = False
    experience_enabled: bool = False
    live_program_enabled: bool = False
    festiome_addon_enabled: bool = False
    planner_enabled: bool = False
    engagement_enabled: bool = False
    speaker_enabled: bool = False
    speaker_show_before_rsvp: bool = False
    partner_enabled: bool = False
    reminders_enabled: bool = False
    guest_hub_layout: Optional[str] = None
    rsvp_landing_layout: Optional[Literal["current", "welcome"]] = None
    purchased_addons: Optional[list[str]] = None
    festiome_enabled: bool = False
    festiome_id: Optional[str] = None
    festiome_open_url: Optional[str] = None
    festiome_last_sync_at: Optional[datetime] = None
    festiome_last_error: Optional[str] = None
    partner_pairing_enabled: bool = False
    venue_name: Optional[str] = None
    venue_address: Optional[str] = None
    hotel_name: Optional[str] = None
    hotel_address: Optional[str] = None
    admission_note: Optional[str] = None
    notify_email: bool = True
    notify_sms: bool = True
    notify_whatsapp: bool = True
    notify_mms: bool = False
    notify_consent_prompt_enabled: bool = True
    # Per-flow channel policy (organizer cost control) + superadmin hard blocks
    # (read-only for organizers; set from the operator console).
    channel_policy: Optional[dict] = None
    blocked_messaging_channels: Optional[list[str]] = None
    blocked_comm_features: Optional[list[str]] = None
    notify_rsvp_responses: bool = False
    post_event_thankyou_enabled: bool = False
    post_event_thankyou_delay_hours: int = 4
    post_event_thankyou_audience: str = "admitted"
    post_event_thankyou_sent_at: Optional[datetime] = None
    walk_in_enabled: bool = False
    walk_in_table_group_id: Optional[str] = None
    walk_in_group_choice_enabled: bool = False
    default_guest_table_group_id: Optional[str] = None
    enforce_table_groups: bool = True
    seating_term: Optional[str] = None
    seat_term: Optional[str] = None
    # Invite page display toggles (all default True) — were missing here even
    # though they're real Event columns already exposed on InviteSettingsUpdate
    # (write) and InvitePageOut (public read); GuestsRedesignPage's settings
    # screen read them off this schema and got undefined for all 5, which its
    # `!== false` checks silently treated as "on" — including writing that
    # wrong "on" back to the server on the next unrelated settings save.
    invite_countdown_enabled: bool = True
    invite_capacity_bar_enabled: bool = True
    invite_share_enabled: bool = True
    invite_add_to_calendar_enabled: bool = True
    rsvp_confetti_enabled: bool = True
    seat_assignment_order: str = "sequential"
    section_mode_enabled: bool = False
    manual_checkin_enabled: bool = False
    daily_checkin_enabled: bool = False
    self_checkin_enabled: bool = False
    self_checkin_config: Optional[SelfCheckinConfig] = None
    checkout_enabled: bool = False
    junior_guardian_handoff_enabled: bool = False
    separate_admission_access_enabled: bool = False
    guardian_authorizations: Optional[dict] = None
    guardian_designation_scope: str = "party"
    event_code: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    source_url: Optional[str] = None
    source_sync_interval_seconds: int = 60
    source_auto_invite_sms: bool = False
    source_sync_enabled: bool = True
    source_last_sync_at: Optional[datetime] = None
    source_last_error: Optional[str] = None
    source_last_warning: Optional[str] = None
    # Invite / RSVP
    rsvp_enabled: bool = False
    rsvp_token: Optional[str] = None
    invite_theme: str = "default"
    invite_message: Optional[str] = None
    rsvp_collect_phone: bool = True
    rsvp_collect_email: bool = True
    rsvp_email_required: bool = True
    rsvp_phone_required: bool = False
    rsvp_invitee_email_required: bool = False
    rsvp_invitee_phone_required: bool = False
    rsvp_allow_duplicate_emails: bool = False
    rsvp_capacity: Optional[int] = None
    invite_cover_image: Optional[str] = None
    logo_url: Optional[str] = None
    invite_mode: str = "open"
    rsvp_deadline: Optional[datetime] = None
    event_time_tbd: bool = False
    rsvp_require_approval: bool = False
    rsvp_multi_invitee_enabled: bool = False
    rsvp_multi_invitee_limit: int = 10
    rsvp_multi_invitee_limit_rules: Optional[dict[str, int]] = None
    rsvp_category_seating_rules: Optional[dict[str, dict[str, Optional[str]]]] = None
    rsvp_invitee_type_options: Optional[list[str]] = None
    rsvp_invitee_age_options: Optional[list[str]] = None
    rsvp_invitee_contact_exempt_types: Optional[list[str]] = None
    # Entitlements (Phase 2)
    plan_tier: str = "free"
    is_paid: bool = False
    guest_cap: Optional[int] = None
    paid_channels: bool = False
    message_credits: float = 0
    credit_scope: str = "event"
    # Access for the requesting user on this specific event. Account-wide role
    # is not sufficient because one person may own one org and be staff in another.
    my_access_role: str = "official"
    my_access_level: str = "view"
    my_can_manage_event: bool = False
    my_can_view_guests: bool = False
    my_can_manage_guests: bool = False
    my_redesign_accessible: bool = False
    # Actual cohort level for the requesting user's organisation.
    # Frontend uses this to decide whether to auto-redirect to the redesign UI.
    my_redesign_cohort: str = "legacy_only"


class EventMemberOut(BaseModel):
    team_groups: list[dict] = Field(default_factory=list)
    feature_permissions: dict[str, str] | None = None
    id: str
    user: UserOut
    assigned_at: datetime
    can_reassign_seats: bool
    can_manage_menu: bool = False
    can_view_dashboard: bool = False
    can_view_guests: bool = False
    can_manage_guests: bool = False
    can_view_planner: bool = False
    can_manage_planner_tasks: bool = False
    can_manage_planner_budget: bool = False
    can_manage_planner_vendors: bool = False
    can_manage_planner_documents: bool = False
    can_manage_planner_runsheet: bool = False
    event_role: str = "staff"
    access_level: str = "edit"
    # Allowed sections (table group ids) for section-based scanning.
    # Empty = unrestricted ("All sections").
    section_group_ids: list[str] = []
    updated_at: Optional[datetime] = None


class AssignUserRequest(BaseModel):
    user_id: str


class OrgMemberInvite(BaseModel):
    access_profile: Optional[str] = None
    email: EmailStr
    name: Optional[str] = None
    role: Literal["admin", "staff"] = "staff"


class OrgMemberOut(BaseModel):
    user: UserOut
    role: str
    invite_email_status: Literal["accepted", "failed"] | None = None


class MemberRoleUpdate(BaseModel):
    role: Literal["owner", "admin", "staff"]


# ── Superadmin console ──────────────────────────────────────────────────────

class GrantRequest(BaseModel):
    tier: Optional[str] = None          # comp this event onto a tier
    add_credits: Optional[int] = None   # add message credits


class OrganizationEntitlementUpdate(BaseModel):
    reason: str
    tier: Optional[str] = None
    guest_cap: Optional[int] = None
    extend_pass_days: Optional[int] = None
    extend_addon_promo_days: Optional[int] = None
    credit_delta_units: Optional[int] = None


# ── Guest tags & gates (tag-based zone access) ───────────────────────────────

class GuestTagIn(BaseModel):
    name: str
    color: Optional[str] = None
    rsvp_question_id: Optional[str] = None
    rsvp_value: Optional[str] = None
    sort_order: int = 0


class GuestTagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    event_id: str
    name: str
    color: Optional[str] = None
    rsvp_question_id: Optional[str] = None
    rsvp_value: Optional[str] = None
    sort_order: int = 0
    guest_count: int = 0


class TagIdList(BaseModel):
    tag_ids: list[str] = []


class GateIn(BaseModel):
    name: str
    zone_id: str
    direction: Literal["in", "out"] = "in"


class GateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    event_id: str
    name: str
    zone_id: str
    zone_name: Optional[str] = None
    direction: str
    is_active: bool = True


class GateScanRequest(BaseModel):
    qr_token: str


class GateScanResult(BaseModel):
    notifications: dict[str, str] = Field(default_factory=dict)
    table_name: Optional[str] = None
    seat_number: Optional[str] = None
    status: str               # allowed | denied | invalid
    message: str
    allowed: bool = False
    guest_name: Optional[str] = None
    zone_name: Optional[str] = None
    direction: Optional[str] = None
    occupancy: Optional[int] = None
    matched_tags: list[str] = []


class TrialRequestCreate(BaseModel):
    contact_name: str
    phone: Optional[str] = None
    event_name: Optional[str] = None
    guest_count: Optional[int] = None
    use_case: Optional[str] = None


class TrialRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    org_id: str
    contact_name: str
    phone: Optional[str] = None
    event_name: Optional[str] = None
    guest_count: Optional[int] = None
    use_case: Optional[str] = None
    status: str
    created_at: datetime
    resolved_at: Optional[datetime] = None
    resolution_note: Optional[str] = None
    # Populated for the operator console:
    org_name: Optional[str] = None
    requester_email: Optional[str] = None


class QaChecklistResultItem(BaseModel):
    section_id: str
    section_title: Optional[str] = None
    case_id: str
    case_title: Optional[str] = None
    priority: Optional[str] = None
    status: Literal["pass", "issue", "blocked", "na"]
    note: Optional[str] = None
    evidence: Optional[str] = None


class QaChecklistSubmissionCreate(BaseModel):
    tester_name: str = Field(min_length=1, max_length=255)
    summary: Optional[str] = Field(default=None, max_length=500)
    results: list[QaChecklistResultItem] = Field(default_factory=list, max_length=500)
    user_agent: Optional[str] = Field(default=None, max_length=500)


class QaChecklistSubmissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    tester_name: str
    summary: Optional[str] = None
    tested_count: int
    pass_count: int
    issue_count: int
    blocked_count: int
    na_count: int
    user_agent: Optional[str] = None
    created_at: datetime


class QaChecklistSubmissionDetail(QaChecklistSubmissionOut):
    results: list[QaChecklistResultItem] = Field(default_factory=list)


class PlatformSettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    support_chat_enabled: bool
    addon_promo_until: Optional[datetime] = None


class PlatformSettingsUpdate(BaseModel):
    support_chat_enabled: Optional[bool] = None
    addon_promo_until: Optional[datetime] = None
    clear_addon_promo: bool = False


class ReferredOrgOut(BaseModel):
    name: str
    created_at: datetime
    converted: bool


class ReferralInfoOut(BaseModel):
    referral_code: str
    referral_link: str
    referred_count: int
    converted_count: int
    referred_orgs: list[ReferredOrgOut]


class ReferralClaim(BaseModel):
    code: str


class DemoRequestCreate(BaseModel):
    contact_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: Optional[str] = Field(default=None, max_length=40)
    organization: Optional[str] = Field(default=None, max_length=140)
    event_name: Optional[str] = Field(default=None, max_length=140)
    guest_count: Optional[int] = Field(default=None, ge=1, le=100000)
    preferred_time: datetime
    timezone: Optional[str] = Field(default=None, max_length=80)
    message: Optional[str] = Field(default=None, max_length=1200)
    # Anonymous checkbox claims are unverified review evidence only. They do
    # not grant or revoke any existing lead preference. A phone is not consent.
    consent_email: Optional[StrictBool] = None
    consent_sms: Optional[StrictBool] = None
    consent_whatsapp: Optional[StrictBool] = None

    _timezone_valid = field_validator("timezone")(_validate_iana_timezone)


class DemoRequestOut(BaseModel):
    ok: bool = True
    request_id: str
    status: Literal["requested"] = "requested"
    message: str


class TrialResolve(BaseModel):
    action: Literal["approve", "decline"]
    event_id: Optional[str] = None      # which event to comp (approve only)
    tier: Optional[str] = None          # tier to comp onto
    add_credits: Optional[int] = None   # message credits to add
    note: Optional[str] = None


class OperatorInvite(BaseModel):
    email: EmailStr


class AccountMemberOut(BaseModel):
    user_id: str
    name: str
    email: str
    role: str
    is_active: bool
    is_platform_superadmin: bool


class AccountOrgOut(BaseModel):
    id: str
    name: str
    slug: str
    is_active: bool
    redesign_cohort: str = "legacy_only"
    created_at: datetime
    event_count: int
    members: list[AccountMemberOut] = []


class ActiveToggle(BaseModel):
    active: bool


class EventCodeUpdate(BaseModel):
    event_code: str = Field(min_length=3, max_length=32)


RedesignCohort = Literal[
    "legacy_only", "redesign_opt_in", "redesign_internal",
    "redesign_cohort", "redesign_default", "legacy_retired",
]


class RedesignCohortUpdate(BaseModel):
    redesign_cohort: RedesignCohort


# ── Experience workflow engine ───────────────────────────────────────────────

ExperienceStepType = Literal[
    "rsvp",
    "approval",
    "check_in",
    "consent",
    "souvenir",
    "badge",
    "room_assignment",
    "seating_assignment",
    "meal_selection",
    "session_attendance",
    "certificate",
    "checkout",
    "feedback",
    "custom",
]


class ExperienceStepCreate(BaseModel):
    key: str
    type: ExperienceStepType
    title: str
    description: Optional[str] = None
    sort_order: int = 0
    required: bool = True
    enabled: bool = True
    blocks_checkin: bool = False
    starts_offset_seconds: Optional[int] = Field(default=None, ge=0)
    duration_seconds: Optional[int] = Field(default=None, gt=0)
    is_segment: bool = False
    conditions: Optional[dict] = None
    config: Optional[dict] = None

    @field_validator("key", "title", mode="after")
    @classmethod
    def clean_required_text(cls, v):
        cleaned = " ".join((v or "").split())
        if not cleaned:
            raise ValueError("value is required")
        return cleaned

    @field_validator("conditions", "config", mode="after")
    @classmethod
    def validate_json_shape(cls, v):
        _validate_experience_json(v)
        return v


class ExperienceStepUpdate(BaseModel):
    key: Optional[str] = None
    type: Optional[ExperienceStepType] = None
    title: Optional[str] = None
    description: Optional[str] = None
    sort_order: Optional[int] = None
    required: Optional[bool] = None
    enabled: Optional[bool] = None
    blocks_checkin: Optional[bool] = None
    starts_offset_seconds: Optional[int] = Field(default=None, ge=0)
    duration_seconds: Optional[int] = Field(default=None, gt=0)
    is_segment: Optional[bool] = None
    conditions: Optional[dict] = None
    config: Optional[dict] = None

    @field_validator("key", "title", mode="after")
    @classmethod
    def clean_optional_text(cls, v):
        if v is None:
            return v
        cleaned = " ".join(v.split())
        if not cleaned:
            raise ValueError("value cannot be blank")
        return cleaned

    @field_validator("conditions", "config", mode="after")
    @classmethod
    def validate_json_shape(cls, v):
        _validate_experience_json(v)
        return v


class ExperienceStepReorder(BaseModel):
    step_ids: list[str] = Field(default_factory=list)


class ExperienceWorkflowClone(BaseModel):
    name: Optional[str] = None


class ExperienceWorkflowCreate(BaseModel):
    name: str = "Default Experience"
    steps: list[ExperienceStepCreate] = Field(default_factory=list)

    @field_validator("name", mode="after")
    @classmethod
    def clean_name(cls, v):
        cleaned = " ".join((v or "").split())
        if not cleaned:
            raise ValueError("Workflow name is required")
        return cleaned


class ProgramSegmentImportItem(BaseModel):
    key: str
    title: str
    description: Optional[str] = None
    starts_offset_seconds: int = Field(ge=0)
    duration_seconds: int = Field(gt=0)
    category: Optional[str] = None
    announce: bool = False
    announcement_title: Optional[str] = None
    announcement_body: Optional[str] = None


class ProgramSegmentImport(BaseModel):
    items: list[ProgramSegmentImportItem] = Field(min_length=1, max_length=100)


class ExperienceProgressUpdate(BaseModel):
    status: Literal["available", "blocked", "completed", "skipped", "failed", "overridden"]
    override_reason: Optional[str] = None
    metadata: Optional[dict] = None


class SessionEntryOverride(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class InboundSenderRule(BaseModel):
    sender_kind: Literal["forwarder", "original"] = "forwarder"
    match_type: Literal["email", "domain"]
    value: str = Field(min_length=1, max_length=320)

    @field_validator("value", mode="after")
    @classmethod
    def normalize_value(cls, value):
        cleaned = value.strip().lower().removeprefix("@")
        if not cleaned or " " in cleaned:
            raise ValueError("Invalid sender rule value")
        return cleaned


class InboundCompletionCondition(BaseModel):
    field: Literal["subject", "body"]
    operator: Literal["contains", "equals", "starts_with"]
    value: str = Field(min_length=1, max_length=500)

    @field_validator("value", mode="after")
    @classmethod
    def clean_condition_value(cls, value):
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Completion rule value is required")
        return cleaned


class InboundCompletionRules(BaseModel):
    match: Literal["all", "any"] = "all"
    conditions: list[InboundCompletionCondition] = Field(min_length=1, max_length=20)


class InboundEmailAutomationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    step_id: str
    address_prefix: Optional[str] = Field(default=None, max_length=31)
    status: Literal["active", "paused"] = "paused"
    sender_rules: list[InboundSenderRule] = Field(min_length=1, max_length=50)
    completion_rules: InboundCompletionRules

    @field_validator("name", mode="after")
    @classmethod
    def clean_automation_name(cls, value):
        return " ".join(value.split())


class InboundEmailAutomationUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    step_id: Optional[str] = None
    status: Optional[Literal["active", "paused"]] = None
    sender_rules: Optional[list[InboundSenderRule]] = Field(default=None, min_length=1, max_length=50)
    completion_rules: Optional[InboundCompletionRules] = None


class InboundEmailAutomationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    event_id: str
    step_id: str
    name: str
    address_prefix: str
    inbound_address: str
    status: str
    sender_rules: list[dict] = []
    completion_rules: dict
    created_at: datetime
    updated_at: datetime
    stats: dict[str, int] = {}


class InboundEmailRevalidationOut(BaseModel):
    revalidated: int
    outcomes: dict[str, int] = {}


class InboundEmailReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    automation_id: Optional[str] = None
    resend_email_id: str
    from_address: Optional[str] = None
    original_sender: Optional[str] = None
    subject: Optional[str] = None
    sanitized_excerpt: Optional[str] = None
    extracted_identifiers: Optional[list[dict]] = None
    processing_status: str
    match_status: str
    rule_status: str
    sender_status: str
    matched_guest_id: Optional[str] = None
    match_method: Optional[str] = None
    candidate_guest_ids: Optional[list[str]] = None
    failure_code: Optional[str] = None
    failure_reason: Optional[str] = None
    received_at: datetime
    processed_at: Optional[datetime] = None


class InboundEmailAuditOut(BaseModel):
    """Privacy-conscious audit record for one received inbound message."""

    id: str
    automation_id: Optional[str] = None
    automation_name: Optional[str] = None
    guest_id: Optional[str] = None
    guest_name: Optional[str] = None
    guest_email: Optional[str] = None
    subject: Optional[str] = None
    from_address: Optional[str] = None
    original_sender: Optional[str] = None
    sanitized_excerpt: Optional[str] = None
    extracted_identifiers: Optional[list[dict]] = None
    processing_status: str
    match_status: str
    match_method: Optional[str] = None
    sender_status: str
    rule_status: str
    failure_code: Optional[str] = None
    failure_reason: Optional[str] = None
    reviewer_name: Optional[str] = None
    received_at: datetime
    processed_at: Optional[datetime] = None
    reviewed_at: Optional[datetime] = None


class InboundEmailManualMatch(BaseModel):
    guest_id: str


class ExperienceStepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workflow_id: str
    key: str
    type: str
    title: str
    description: Optional[str] = None
    sort_order: int
    required: bool
    enabled: bool
    blocks_checkin: bool = False
    starts_offset_seconds: Optional[int] = None
    duration_seconds: Optional[int] = None
    is_segment: bool = False
    conditions: Optional[dict] = None
    config: Optional[dict] = None
    created_at: datetime
    updated_at: datetime


class ExperienceWorkflowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    event_id: str
    name: str
    status: str
    version: int
    is_default: bool
    created_by: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    steps: list[ExperienceStepOut] = []


class GuestExperienceProgressOut(BaseModel):
    id: str
    event_id: str
    workflow_id: str
    step_id: str
    guest_id: str
    status: str
    completed_at: Optional[datetime] = None
    completed_by_user_id: Optional[str] = None
    completed_by_source: Optional[str] = None
    override_reason: Optional[str] = None
    metadata: Optional[dict] = None
    created_at: datetime
    updated_at: datetime


class GuestExperienceOut(BaseModel):
    guest_id: str
    workflow: ExperienceWorkflowOut
    progress: list[GuestExperienceProgressOut]


class ExperienceStepDashboardOut(BaseModel):
    step_id: str
    key: str
    type: str
    title: str
    sort_order: int
    required: bool
    enabled: bool
    not_started: int = 0
    available: int = 0
    blocked: int = 0
    completed: int = 0
    skipped: int = 0
    failed: int = 0
    overridden: int = 0
    total: int = 0
    completion_rate: float = 0


class ExperienceDashboardOut(BaseModel):
    event_id: str
    workflow: Optional[ExperienceWorkflowOut] = None
    guest_total: int = 0
    step_count: int = 0
    completed_total: int = 0
    progress_total: int = 0
    completion_rate: float = 0
    steps: list[ExperienceStepDashboardOut] = Field(default_factory=list)


class ExperienceEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    event_id: str
    workflow_id: str
    step_id: Optional[str] = None
    guest_id: Optional[str] = None
    actor_user_id: Optional[str] = None
    event_type: str
    source: str
    payload: Optional[dict] = None
    occurred_at: datetime


class ExperienceNextStepOut(BaseModel):
    step: ExperienceStepOut
    progress: Optional[GuestExperienceProgressOut] = None


class ConsentFormUpsert(BaseModel):
    title: str = "Event consent"
    body: str
    require_signature: bool = True

    @field_validator("title", "body", mode="after")
    @classmethod
    def clean_consent_text(cls, v):
        cleaned = (v or "").strip()
        if not cleaned:
            raise ValueError("value is required")
        return cleaned


class ConsentFormOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    event_id: str
    title: str
    body: str
    version: int
    is_active: bool
    require_signature: bool
    created_by: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class ConsentSignatureCreate(BaseModel):
    signer_name: str
    signature_text: str

    @field_validator("signer_name", "signature_text", mode="after")
    @classmethod
    def clean_signature_text(cls, v):
        cleaned = " ".join((v or "").split())
        if not cleaned:
            raise ValueError("value is required")
        return cleaned


class ConsentSignatureOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    event_id: str
    form_id: str
    guest_id: str
    signer_name: str
    signature_text: str
    signed_at: datetime
    sent_copy_at: Optional[datetime] = None
    created_at: datetime


class ConsentReceivedOut(BaseModel):
    """One guest's consent completion, regardless of how it was completed —
    Guest Hub self-sign, staff override, or an inbound email automation. The
    ConsentSignature table only covers the self-sign path, so this is sourced
    from GuestExperienceProgress (the single source of truth check-in gating
    already uses) and enriched with signature/automation detail when present."""
    guest_id: str
    first_name: str
    last_name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    status: str
    completed_at: Optional[datetime] = None
    source: Optional[str] = None
    source_label: str
    automation_id: Optional[str] = None
    automation_name: Optional[str] = None
    match_method: Optional[str] = None
    signer_name: Optional[str] = None
    signed_at: Optional[datetime] = None
    override_reason: Optional[str] = None


# ── Guest-facing Experience (Guest Hub journey view) ─────────────────────────
# These are the guest-safe projections used by the token-authenticated
# /experience/me surface. Unlike the staff schemas above they deliberately omit
# internal step config/conditions and only expose what a guest may see or act on.

class GuestAppPartyMemberOut(BaseModel):
    id: str
    name: str
    qr_token: Optional[str] = None
    relationship: Optional[str] = None
    rsvp_status: Optional[str] = None
    admitted: bool
    is_junior: bool
    checked_out: bool
    status: str
    status_at: Optional[str] = None


class GuestAppPartyOut(BaseModel):
    viewer_id: str
    members: list[GuestAppPartyMemberOut]
    as_of: str


class GuestJourneyGuestOut(BaseModel):
    id: str
    name: str
    rsvp_status: Optional[str] = None


class GuestJourneyWorkflowOut(BaseModel):
    id: str
    name: str
    version: int


class GuestJourneyStepOut(BaseModel):
    id: str
    key: str
    type: str
    title: str
    description: Optional[str] = None
    required: bool
    status: str  # available | blocked | completed | skipped | not_started | ...
    completed_at: Optional[datetime] = None
    self_service: bool = False  # a guest can complete this step from the Hub
    actionable: bool = False     # self_service AND still pending
    blocks_checkin: bool = False
    action_url: Optional[str] = None  # config.external_url — a form/waiver the guest completes off-platform
    guest_message: Optional[str] = None
    completion_message: Optional[str] = None
    session: Optional[dict[str, Any]] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class GuestConsentStateOut(BaseModel):
    required: bool = False
    signed: bool = False
    signed_at: Optional[datetime] = None
    form: Optional[ConsentFormOut] = None


class GuestProgramSegmentOut(BaseModel):
    show_end_time: bool = True
    step_id: str
    key: str
    title: str
    description: Optional[str] = None
    starts_at: datetime
    ends_at: Optional[datetime] = None
    category: Optional[str] = None
    room: Optional[str] = None
    speaker: Optional[str] = None
    age_groups: list[str] = Field(default_factory=list)
    audience_guest_ids: Optional[list[str]] = None
    active: bool = False
    state: Literal["ended", "ongoing", "upcoming", "scheduled"] = "upcoming"


class GuestProgramDayOut(BaseModel):
    """A local-calendar grouping for a multi-day live programme."""
    date: str
    label: str
    segments: list[GuestProgramSegmentOut] = Field(default_factory=list)


class GuestProgramAudienceOut(BaseModel):
    guest_id: str
    name: str
    age_group: Optional[str] = None
    is_self: bool = False


class GuestProgramOut(BaseModel):
    enabled: bool = False
    viewer_id: Optional[str] = None
    audiences: list[GuestProgramAudienceOut] = Field(default_factory=list)
    current_segments: list[GuestProgramSegmentOut] = Field(default_factory=list)
    next_segments: list[GuestProgramSegmentOut] = Field(default_factory=list)
    days: list[GuestProgramDayOut] = Field(default_factory=list)
    feedback_open: Optional[dict[str, Any]] = None


class GuestJourneyOut(BaseModel):
    experience_enabled: bool = False
    guest: Optional[GuestJourneyGuestOut] = None
    workflow: Optional[GuestJourneyWorkflowOut] = None
    steps: list[GuestJourneyStepOut] = Field(default_factory=list)
    next_steps: list[GuestJourneyStepOut] = Field(default_factory=list)
    consent: Optional[GuestConsentStateOut] = None
    program: Optional[GuestProgramOut] = None
    # Informational food categories render directly in the Hub. Selectable
    # categories stay on Festio Pass, while these flags let the Hub provide a
    # status-aware deep link to that existing selection flow.
    menu_categories: list["MenuCategoryOut"] = Field(default_factory=list)
    menu_enabled: bool = False
    menu_selectable: bool = False
    menu_locked: bool = False
    menu_has_choices: bool = False
    completed_count: int = 0
    total_count: int = 0


class PublicConsentOut(BaseModel):
    status: Literal["none", "available", "signed", "invalid", "not_admitted"]
    form: Optional[ConsentFormOut] = None
    signature: Optional[ConsentSignatureOut] = None


class SendConsentCopyOut(BaseModel):
    ok: bool
    sent_to: str


def _validate_experience_json(value, depth: int = 0):
    if value is None:
        return
    if depth > 5:
        raise ValueError("JSON is too deeply nested")
    if isinstance(value, dict):
        if len(value) > 50:
            raise ValueError("JSON object has too many keys")
        for key, child in value.items():
            if not isinstance(key, str) or not key:
                raise ValueError("JSON object keys must be non-empty strings")
            _validate_experience_json(child, depth + 1)
        return
    if isinstance(value, list):
        if len(value) > 100:
            raise ValueError("JSON list is too long")
        for child in value:
            _validate_experience_json(child, depth + 1)
        return
    if isinstance(value, (str, int, float, bool)):
        return
    raise ValueError("JSON contains an unsupported value")


class MemberRole(BaseModel):
    role: Literal["owner", "admin", "staff"]


class PlanUpsert(BaseModel):
    kind: Literal["tier", "pack", "addon"]
    label: str
    guest_cap: Optional[int] = None
    credits: int = 0
    usd: int = 0
    ngn: int = 0
    active: bool = True
    sort_order: int = 0


class OrgPlanUpsert(BaseModel):
    label: str
    usd_monthly: int = 0
    ngn_monthly: int = 0
    features: list[str] = []
    active: bool = True
    sort_order: int = 0


class CreditRateUpsert(BaseModel):
    credits_per_unit: float


class OrgPlanOut(BaseModel):
    key: str
    label: str
    usd_monthly: int
    ngn_monthly: int
    features: list[str]
    active: bool
    sort_order: int


class OrgSubscriptionCheckoutRequest(BaseModel):
    plan_key: str


class OrgSubscriptionOut(BaseModel):
    plan: str
    status: Optional[str] = None
    provider: Optional[str] = None
    current_period_end: Optional[datetime] = None


# ── Seating ───────────────────────────────────────────────────────────────────

class SeatingTableCreate(BaseModel):
    service_section: Optional[str] = Field(default=None, max_length=80)
    name: str
    capacity: int
    category: Optional[str] = None
    sort_order: Optional[int] = None


class SeatingTableOut(BaseModel):
    service_section: Optional[str] = None
    id: str
    event_id: str
    name: str
    capacity: int
    category: Optional[str] = None
    sort_order: int = 0
    assigned_count: int = 0
    # Floor-plan layout
    pos_x: Optional[int] = None
    pos_y: Optional[int] = None
    shape: str = "round"
    rotation: int = 0
    updated_at: Optional[datetime] = None


# ── Floor plan (venue layout designer) ───────────────────────────────────────

class FloorElementIn(BaseModel):
    id: Optional[str] = None  # present when updating an existing element
    type: str
    label: Optional[str] = None
    pos_x: int = 0
    pos_y: int = 0
    width: int = 120
    height: int = 60
    rotation: int = 0
    color: Optional[str] = None


class FloorElementOut(FloorElementIn):
    model_config = ConfigDict(from_attributes=True)
    id: str
    event_id: str


class FloorTablePos(BaseModel):
    """A single table's placement in a bulk layout save."""
    id: str
    pos_x: Optional[int] = None
    pos_y: Optional[int] = None
    shape: Optional[str] = None
    rotation: Optional[int] = None
    color: Optional[str] = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")


class FloorTableOut(BaseModel):
    """A table as drawn on the plan (name + seats + placement + live occupancy)."""
    id: str
    name: str
    capacity: int
    category: Optional[str] = None
    table_group_id: Optional[str] = None
    table_group_name: Optional[str] = None
    seated: int = 0
    pos_x: Optional[int] = None
    pos_y: Optional[int] = None
    shape: str = "round"
    rotation: int = 0
    color: Optional[str] = None


class FloorPlanOut(BaseModel):
    event_id: str
    event_name: str
    seating_term: str = "Table"
    seat_term: str = "Seat"
    width: int = 1200
    height: int = 800
    bg_image_url: Optional[str] = None
    bg_opacity: int = 40
    editable: bool = False          # did the caller arrive with edit rights?
    share_token: Optional[str] = None   # only exposed to admins
    edit_token: Optional[str] = None    # only exposed to admins
    tables: list[FloorTableOut] = Field(default_factory=list)
    elements: list[FloorElementOut] = Field(default_factory=list)


class FloorPlanSave(BaseModel):
    """Bulk save from the editor: canvas + all table placements + all elements."""
    width: Optional[int] = None
    height: Optional[int] = None
    bg_image_url: Optional[str] = None
    bg_opacity: Optional[int] = None
    tables: list[FloorTablePos] = Field(default_factory=list)
    elements: list[FloorElementIn] = Field(default_factory=list)


class SeatAssignRequest(BaseModel):
    table_id: Optional[str] = None
    seat_number: Optional[str] = None


class TableGroupCreate(BaseModel):
    name: str
    tag: Optional[str] = None          # defaults to name when omitted
    description: Optional[str] = None
    sort_order: Optional[int] = None
    table_ids: Optional[list[str]] = None  # optional member tables at create time
    table_orders: Optional[dict[str, int]] = None  # {table_id: sort_order} saved on group edit


class TableGroupOut(BaseModel):
    id: str
    event_id: str
    name: str
    tag: str
    description: Optional[str] = None
    sort_order: int = 0
    table_ids: list[str] = []
    assigned_guest_count: int = 0
    # Of assigned_guest_count, how many already have a specific table within
    # this group's tables (vs. just belonging to the group with no seat yet).
    # A distinct, uncolored progress detail -- assigned_guest_count is still
    # the number that should drive any capacity/over-capacity display.
    seated_guest_count: int = 0
    total_seats: int = 0
    remaining_seats: int = 0
    over_capacity: bool = False


class TableGroupTablesUpdate(BaseModel):
    table_ids: list[str] = []


class BulkAssignGroupRequest(BaseModel):
    guest_ids: list[str]
    table_group_id: Optional[str] = None  # None clears the assignment


class HouseholdCreate(BaseModel):
    name: str
    description: Optional[str] = None
    sort_order: Optional[int] = None
    # Optional seating default applied to guests when assigned to this household.
    default_table_group_id: Optional[str] = None
    default_table_id: Optional[str] = None


class HouseholdOut(BaseModel):
    id: str
    event_id: str
    name: str
    description: Optional[str] = None
    sort_order: int = 0
    default_table_group_id: Optional[str] = None
    default_table_id: Optional[str] = None
    member_count: int = 0


class BulkAssignHouseholdRequest(BaseModel):
    guest_ids: list[str]
    household_id: Optional[str] = None  # None clears the assignment


class TaskCreate(BaseModel):
    title: str
    notes: Optional[str] = None
    assignee_user_id: Optional[str] = None
    due_date: Optional[datetime] = None
    sort_order: Optional[int] = None
    planner_milestone_id: Optional[str] = None
    planner_vendor_id: Optional[str] = None
    priority: Literal["low", "normal", "high"] = "normal"


class TaskOut(BaseModel):
    id: str
    event_id: str
    title: str
    notes: Optional[str] = None
    planner_milestone_id: Optional[str] = None
    planner_vendor_id: Optional[str] = None
    priority: str = "normal"
    assignee_user_id: Optional[str] = None
    assignee_name: Optional[str] = None
    due_date: Optional[datetime] = None
    status: str = "open"
    overdue: bool = False
    sort_order: int = 0
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class MyTaskOut(TaskOut):
    event_name: str


class TaskCommentCreate(BaseModel):
    body: str


class TaskActivityOut(BaseModel):
    id: str
    kind: str
    body: str
    user_name: Optional[str] = None
    created_at: datetime


class SubtaskCreate(BaseModel):
    title: str


class SubtaskUpdate(BaseModel):
    title: Optional[str] = None
    status: Optional[str] = None  # open | in_progress | done


class SubtaskOut(BaseModel):
    id: str
    task_id: str
    title: str
    status: str = "open"
    sort_order: int = 0
    created_at: datetime


class TaskAttachmentOut(BaseModel):
    id: str
    task_id: str
    filename: str
    url: str
    content_type: str
    size_bytes: int
    uploaded_by_name: Optional[str] = None
    created_at: datetime


class WalkInRegister(BaseModel):
    first_name: str
    last_name: Optional[str] = ""
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    # Section-based scanning: the scanner device's active section (table group).
    # Used in place of the event's walk_in_table_group_id when section mode is on.
    table_group_id: Optional[str] = None


class WalkInGroupUpdate(BaseModel):
    table_group_id: Optional[str] = None


# ── Message templates ──────────────────────────────────────────────────────────

class MessageTemplateSave(BaseModel):
    subject: Optional[str] = None
    email_body: Optional[str] = None
    sms_body: Optional[str] = None
    whatsapp_body: Optional[str] = None
    mms_body: Optional[str] = None
    # A specific approved WhatsApp template to use instead of the generic
    # announcement fallback — see MessageTemplate.whatsapp_template_ref.
    whatsapp_template_ref: Optional[str] = None
    whatsapp_template_vars: Optional[dict[str, str]] = None


class TemplatePreviewRequest(MessageTemplateSave):
    """Draft fields to render with sample data (renders unsaved edits)."""
    pass


# ── WhatsApp template self-serve submission ─────────────────────────────────

class WhatsAppTemplateSubmissionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    category: Literal["UTILITY", "MARKETING", "AUTHENTICATION"] = "MARKETING"
    body: str = Field(min_length=1)
    sample_values: dict[str, str] = {}


class WhatsAppTemplateSubmissionRetry(BaseModel):
    body: str = Field(min_length=1)
    category: Literal["UTILITY", "MARKETING", "AUTHENTICATION"]
    sample_values: dict[str, str] = {}


class WhatsAppTemplateSubmissionOut(BaseModel):
    id: str
    name: str
    platform_name: str
    category: str
    body: str
    variables: list[str]
    sample_values: dict[str, str]
    status: str
    retry_count: int
    max_retries: int
    reject_reason: Optional[str] = None
    bird_project_id: Optional[str] = None
    is_shared: bool
    created_at: datetime
    updated_at: datetime


class WhatsAppTemplateSubmissionCheckoutOut(BaseModel):
    url: str
    provider: str


class ApprovedWhatsAppTemplateOut(BaseModel):
    ref: str
    name: str
    category: str
    body: str
    variables: list[str]


class TemplateTestSendRequest(MessageTemplateSave):
    channel: str                 # "email" | "sms" | "whatsapp"
    to: str                      # email address or phone number


# ── Public self check-in (event code) ───────────────────────────────────────────

class SelfCheckinLocation(BaseModel):
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    accuracy_m: float = Field(gt=0, le=10000, allow_inf_nan=False)
    captured_at: datetime


class SelfCheckinRequest(BaseModel):
    location: Optional[SelfCheckinLocation] = None


class SelfCheckinPartyRequest(SelfCheckinRequest):
    token: str = Field(min_length=16, max_length=300)
    guest_ids: list[str] = Field(default_factory=list, max_length=100)
    confirm_arrived: bool = False


class SelfCheckinPartyMember(BaseModel):
    id: str
    name: str
    admitted: bool


class SelfCheckinPartyOut(BaseModel):
    members: list[SelfCheckinPartyMember]
    viewer_id: str


class SelfCheckinSearch(SelfCheckinRequest):
    query: str


class SelfCheckinLookupMatch(BaseModel):
    name: str
    lookup_token: str


class SelfCheckinLookupOut(BaseModel):
    matches: list[SelfCheckinLookupMatch] = Field(default_factory=list)
    message: Optional[str] = None


class SelfCheckinGuest(BaseModel):
    id: str
    name: str            # full name only — no phone/email exposed publicly


class SelfCheckinResult(BaseModel):
    status: str          # ok | not_active | invalid | admitted | already_admitted | denied | no_seat_available
    message: Optional[str] = None
    name: Optional[str] = None            # event name (info call)
    location_required: bool = False
    party_enabled: bool = False
    lookup_enabled: bool = False
    personal_link_required: bool = False
    venue_name: Optional[str] = None
    guests: list[SelfCheckinGuest] = []   # search results
    admitted_guest: Optional[str] = None  # full name on a successful check-in
    table_name: Optional[str] = None
    seat_number: Optional[str] = None
    admitted_at: Optional[datetime] = None
    seating_term: Optional[str] = None
    seat_term: Optional[str] = None


# ── Superadmin: reset event data ────────────────────────────────────────────────

class EventResetRequest(BaseModel):
    """What a superadmin reset should clear. Each flag is independent; the event
    record and its settings/templates are always kept."""
    guests: bool = False                 # delete all guests (+ their menu/rsvp/tags/shipments/scans)
    checkins: bool = False               # clear admitted/served flags + delete scan log
    seat_assignments: bool = False       # clear table/seat/held-seat on guests
    group_assignments: bool = False      # clear guests' assigned table group
    table_groups: bool = False           # delete table groups + memberships
    tables: bool = False                 # delete seating tables


# ── Logistics / Fulfillment ───────────────────────────────────────────────────

class ShipmentCreate(BaseModel):
    name: str
    phase: Literal["pre", "post"] = "pre"
    collect_size: bool = True
    auto_add: Optional[bool] = None  # None → default by phase (pre=True, post=False)
    size_options: Optional[list[str]] = None
    notes: Optional[str] = None
    vendor_name: Optional[str] = None
    vendor_email: Optional[EmailStr] = None
    vendor_phone: Optional[str] = None


class ShipmentUpdate(BaseModel):
    name: Optional[str] = None
    phase: Optional[Literal["pre", "post"]] = None
    collect_size: Optional[bool] = None
    auto_add: Optional[bool] = None
    size_options: Optional[list[str]] = None
    notes: Optional[str] = None
    vendor_name: Optional[str] = None
    vendor_email: Optional[EmailStr] = None
    vendor_phone: Optional[str] = None


class ShipmentOut(BaseModel):
    id: str
    event_id: str
    name: str
    phase: str
    collect_size: bool
    auto_add: bool = True
    size_options: Optional[list[str]] = None
    notes: Optional[str] = None
    vendor_name: Optional[str] = None
    vendor_email: Optional[str] = None
    vendor_phone: Optional[str] = None
    share_token: str
    sent_at: Optional[datetime] = None
    viewed_at: Optional[datetime] = None
    line_count: int = 0
    created_at: Optional[datetime] = None


class ShippingAddressUpdate(BaseModel):
    ship_address1: Optional[str] = None
    ship_address2: Optional[str] = None
    ship_city: Optional[str] = None
    ship_state: Optional[str] = None
    ship_postal: Optional[str] = None
    ship_country: Optional[str] = None


class GuestShipmentOut(BaseModel):
    guest_id: str
    first_name: str
    last_name: str
    phone: Optional[str] = None
    email: Optional[str] = None
    ship_address1: Optional[str] = None
    ship_address2: Optional[str] = None
    ship_city: Optional[str] = None
    ship_state: Optional[str] = None
    ship_postal: Optional[str] = None
    ship_country: Optional[str] = None
    has_address: bool = False
    item: Optional[str] = None
    size: Optional[str] = None
    quantity: int = 1
    ship_status: str = "pending"
    tracking_number: Optional[str] = None


class GuestShipmentUpdate(BaseModel):
    item: Optional[str] = None
    size: Optional[str] = None
    quantity: Optional[int] = None
    ship_status: Optional[Literal["pending", "shipped", "delivered"]] = None
    tracking_number: Optional[str] = None


class VendorPageOut(BaseModel):
    shipment_name: str
    phase: str
    event_name: str
    notes: Optional[str] = None
    vendor_name: Optional[str] = None
    collect_size: bool = True
    lines: list[GuestShipmentOut] = []


# What the public invite page needs to collect for logistics, if anything.
class InviteShipmentNeed(BaseModel):
    shipment_id: str
    name: str
    collect_size: bool = True
    size_options: Optional[list[str]] = None


class InviteShippingOut(BaseModel):
    collect_address: bool = False
    shipments: list[InviteShipmentNeed] = []


# ── Gift Registry ─────────────────────────────────────────────────────────────

class RegistryItemCreate(BaseModel):
    kind: Literal["item", "fund", "link"] = "item"
    title: str
    description: Optional[str] = None
    image_url: Optional[str] = None
    external_url: Optional[str] = None
    amount_minor: Optional[int] = None
    currency: Optional[str] = None  # defaults to org currency
    quantity_wanted: int = 1
    payment_instructions: Optional[str] = None
    sort_order: int = 0


class RegistryItemUpdate(BaseModel):
    kind: Optional[Literal["item", "fund", "link"]] = None
    title: Optional[str] = None
    description: Optional[str] = None
    image_url: Optional[str] = None
    external_url: Optional[str] = None
    amount_minor: Optional[int] = None
    currency: Optional[str] = None
    quantity_wanted: Optional[int] = None
    payment_instructions: Optional[str] = None
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class RegistryItemOut(BaseModel):
    id: str
    event_id: str
    kind: str
    title: str
    description: Optional[str] = None
    image_url: Optional[str] = None
    external_url: Optional[str] = None
    amount_minor: Optional[int] = None
    currency: str
    quantity_wanted: int
    payment_instructions: Optional[str] = None
    sort_order: int
    is_active: bool
    # Outbound buy link with any affiliate tag applied (falls back to external_url).
    buy_url: Optional[str] = None
    # Computed progress
    reserved_qty: int = 0     # items: total reserved
    remaining: Optional[int] = None  # items: quantity_wanted - reserved_qty
    raised_minor: int = 0     # funds: confirmed contributions (minor units)
    claim_count: int = 0
    pledged_minor: int = 0
    pledge_count: int = 0
    # Cash funds use the Donation Tracker as the single financial ledger.
    giving_url: Optional[str] = None
    giving_unavailable_reason: Optional[str] = None


class RegistryUnfurlRequest(BaseModel):
    url: str


class RegistryUnfurlOut(BaseModel):
    title: Optional[str] = None
    image_url: Optional[str] = None
    amount_minor: Optional[int] = None
    currency: Optional[str] = None
    site_name: Optional[str] = None


class AffiliateStoreIn(BaseModel):
    domain: str
    label: str
    param_key: str
    param_value: str
    active: bool = True
    sort_order: int = 0


class AffiliateStoreOut(BaseModel):
    id: str
    domain: str
    label: str
    param_key: str
    param_value: str
    active: bool
    sort_order: int


class RegistrySettingsUpdate(BaseModel):
    registry_message: Optional[str] = None


class RegistrySettingsOut(BaseModel):
    registry_message: Optional[str] = None
    registry_token: Optional[str] = None


class RegistryClaimCreate(BaseModel):
    claimer_name: str
    claimer_email: Optional[EmailStr] = None
    claimer_phone: Optional[str] = None
    relationship: Optional[str] = None
    action: Optional[Literal["reserved", "purchased", "contributed", "pledged", "used_external_registry"]] = None
    quantity: int = 1
    amount_minor: Optional[int] = None
    reference: Optional[str] = None
    message: Optional[str] = None
    thank_you_channel: Optional[Literal["email", "sms", "none"]] = None


class RegistryClaimOut(BaseModel):
    id: str
    item_id: str
    item_title: str
    item_kind: str
    currency: str
    claimer_name: str
    claimer_email: Optional[str] = None
    claimer_phone: Optional[str] = None
    relationship: Optional[str] = None
    action: str = "reserved"
    quantity: int
    amount_minor: Optional[int] = None
    reference: Optional[str] = None
    message: Optional[str] = None
    thank_you_channel: Optional[str] = None
    thank_you_status: str = "not_requested"
    created_at: Optional[datetime] = None


class RegistryPageOut(BaseModel):
    event_name: str
    couples_name: Optional[str] = None
    registry_message: Optional[str] = None
    items: list[RegistryItemOut] = []


# ── Speaker Showcase ───────────────────────────────────────────────────────────

class SocialLink(BaseModel):
    platform: str
    url: str


class GuestSpeakerCreate(BaseModel):
    name: str
    title: Optional[str] = None
    bio: Optional[str] = None
    photo_url: Optional[str] = None
    social_links: list[SocialLink] = []
    sort_order: int = 0


class GuestSpeakerUpdate(BaseModel):
    name: Optional[str] = None
    title: Optional[str] = None
    bio: Optional[str] = None
    photo_url: Optional[str] = None
    social_links: Optional[list[SocialLink]] = None
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class GuestSpeakerOut(BaseModel):
    id: str
    event_id: str
    name: str
    title: Optional[str] = None
    bio: Optional[str] = None
    photo_url: Optional[str] = None
    social_links: list[SocialLink] = []
    sort_order: int
    is_active: bool


ReminderChannel = Literal["email", "sms", "whatsapp"]
ReminderAudienceStatus = Literal["invited", "confirmed", "declined", "pending", "waitlisted"]


class EventReminderCreate(BaseModel):
    label: str
    offset_days: int = Field(ge=0, le=90, default=1)
    send_time_local: str = Field(pattern=r"^\d{2}:\d{2}$", default="09:00")
    channels: list[ReminderChannel] = []
    audience_rsvp_statuses: Optional[list[ReminderAudienceStatus]] = None
    subject: Optional[str] = None
    email_body: Optional[str] = None
    sms_body: Optional[str] = None
    whatsapp_body: Optional[str] = None
    whatsapp_template_ref: Optional[str] = None
    whatsapp_template_vars: Optional[dict[str, str]] = None
    enabled: bool = True
    sort_order: int = 0


class EventReminderUpdate(BaseModel):
    label: Optional[str] = None
    offset_days: Optional[int] = Field(default=None, ge=0, le=90)
    send_time_local: Optional[str] = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    channels: Optional[list[ReminderChannel]] = None
    audience_rsvp_statuses: Optional[list[ReminderAudienceStatus]] = None
    subject: Optional[str] = None
    email_body: Optional[str] = None
    sms_body: Optional[str] = None
    whatsapp_body: Optional[str] = None
    whatsapp_template_ref: Optional[str] = None
    whatsapp_template_vars: Optional[dict[str, str]] = None
    enabled: Optional[bool] = None
    sort_order: Optional[int] = None


class EventReminderOut(BaseModel):
    id: str
    event_id: str
    label: str
    offset_days: int
    send_time_local: str
    fire_at_utc: datetime
    channels: list[str] = []
    audience_rsvp_statuses: Optional[list[str]] = None
    subject: Optional[str] = None
    email_body: Optional[str] = None
    sms_body: Optional[str] = None
    whatsapp_body: Optional[str] = None
    whatsapp_template_ref: Optional[str] = None
    whatsapp_template_vars: Optional[dict[str, str]] = None
    enabled: bool
    status: str
    fired_at: Optional[datetime] = None
    guests_targeted: int = 0
    guests_sent: int = 0
    last_error: Optional[str] = None
    sort_order: int = 0


class ReminderSendNowRequest(BaseModel):
    confirmation_token: str


class ReminderPreviewRequest(BaseModel):
    sample_session_access: Literal['conference_dinner', 'conference_only'] = 'conference_dinner'
    channel: ReminderChannel
    subject: Optional[str] = None
    body: str = ""


class ReminderPreviewOut(BaseModel):
    subject: Optional[str] = None
    body: str


class ReminderTestSendRequest(BaseModel):
    sample_session_access: Literal['conference_dinner', 'conference_only'] = 'conference_dinner'
    channel: ReminderChannel
    to: str
    subject: Optional[str] = None
    body: str = ""
    whatsapp_template_ref: Optional[str] = None
    whatsapp_template_vars: Optional[dict[str, str]] = None


ScheduledCommunicationType = Literal[
    "invitation", "rsvp_reminder", "event_reminder", "session_reminder",
    "feedback_request", "follow_up", "announcement", "consent_reminder",
]
ScheduledTriggerType = Literal["absolute", "relative"]
ScheduledAnchor = Literal["event_start", "event_end", "rsvp_deadline", "experience_step"]
ScheduledAudienceType = Literal[
    "all", "not_invited", "not_responded", "confirmed", "declined",
    "waitlisted", "checked_in", "not_checked_in",
    "consent_incomplete",
]
ScheduledAudienceMode = Literal["dynamic", "frozen"]
ScheduledChannel = Literal["email", "sms", "mms", "whatsapp"]


class ScheduledCommunicationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    communication_type: ScheduledCommunicationType
    trigger_type: ScheduledTriggerType = "absolute"
    # Event-local wall clock, e.g. 2026-09-01T09:00. Required for absolute.
    scheduled_at_local: Optional[str] = None
    anchor: Optional[ScheduledAnchor] = None
    anchor_step_id: Optional[str] = None
    offset_minutes: Optional[int] = Field(default=None, ge=-525600, le=525600)
    channels: list[ScheduledChannel] = []
    audience_type: ScheduledAudienceType = "all"
    audience_mode: ScheduledAudienceMode = "dynamic"
    subject: Optional[str] = None
    email_body: Optional[str] = None
    sms_body: Optional[str] = None
    whatsapp_body: Optional[str] = None
    whatsapp_template_ref: Optional[str] = None
    whatsapp_template_vars: Optional[dict[str, str]] = None
    mms_body: Optional[str] = None
    mms_media_url: Optional[str] = None
    status: Literal["draft", "scheduled", "paused"] = "scheduled"


class ScheduledCommunicationUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=160)
    communication_type: Optional[ScheduledCommunicationType] = None
    trigger_type: Optional[ScheduledTriggerType] = None
    scheduled_at_local: Optional[str] = None
    anchor: Optional[ScheduledAnchor] = None
    anchor_step_id: Optional[str] = None
    offset_minutes: Optional[int] = Field(default=None, ge=-525600, le=525600)
    channels: Optional[list[ScheduledChannel]] = None
    audience_type: Optional[ScheduledAudienceType] = None
    audience_mode: Optional[ScheduledAudienceMode] = None
    subject: Optional[str] = None
    email_body: Optional[str] = None
    sms_body: Optional[str] = None
    whatsapp_body: Optional[str] = None
    whatsapp_template_ref: Optional[str] = None
    whatsapp_template_vars: Optional[dict[str, str]] = None
    mms_body: Optional[str] = None
    mms_media_url: Optional[str] = None
    status: Optional[Literal["draft", "scheduled", "paused", "cancelled"]] = None


class ScheduledCommunicationOut(BaseModel):
    id: str
    event_id: str
    name: str
    communication_type: str
    trigger_type: str
    anchor: Optional[str] = None
    anchor_step_id: Optional[str] = None
    offset_minutes: Optional[int] = None
    scheduled_for_utc: datetime
    scheduled_at_local: str
    timezone: str
    channels: list[str] = []
    audience_type: str
    audience_mode: str
    subject: Optional[str] = None
    email_body: Optional[str] = None
    sms_body: Optional[str] = None
    whatsapp_body: Optional[str] = None
    whatsapp_template_ref: Optional[str] = None
    whatsapp_template_vars: Optional[dict[str, str]] = None
    mms_body: Optional[str] = None
    mms_media_url: Optional[str] = None
    status: str
    recipients_estimated: int = 0
    recipients_targeted: int = 0
    recipients_sent: int = 0
    recipients_failed: int = 0
    last_error: Optional[str] = None
    claimed_at: Optional[datetime] = None
    sent_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class SpeakerSettingsOut(BaseModel):
    speaker_token: Optional[str] = None
    speaker_show_before_rsvp: bool = False


class SpeakerPageOut(BaseModel):
    event_name: str
    speakers: list[GuestSpeakerOut] = []


# ── Partner Showcase ───────────────────────────────────────────────────────────

class PartnerCategoryCreate(BaseModel):
    name: str
    sort_order: int = 0


class PartnerCategoryUpdate(BaseModel):
    name: Optional[str] = None
    sort_order: Optional[int] = None


class PartnerCategoryOut(BaseModel):
    id: str
    event_id: str
    name: str
    sort_order: int


class PartnerCreate(BaseModel):
    name: str
    category_id: Optional[str] = None
    logo_url: Optional[str] = None
    description: Optional[str] = None
    website_url: Optional[str] = None
    sort_order: int = 0


class PartnerUpdate(BaseModel):
    name: Optional[str] = None
    category_id: Optional[str] = None
    logo_url: Optional[str] = None
    description: Optional[str] = None
    website_url: Optional[str] = None
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class PartnerOut(BaseModel):
    id: str
    event_id: str
    name: str
    category_id: Optional[str] = None
    category_name: Optional[str] = None
    logo_url: Optional[str] = None
    description: Optional[str] = None
    website_url: Optional[str] = None
    sort_order: int
    is_active: bool


class PartnerSettingsOut(BaseModel):
    partner_token: Optional[str] = None


class PartnerPageOut(BaseModel):
    event_name: str
    categories: list[PartnerCategoryOut] = []
    partners: list[PartnerOut] = []


# ── Venue Access Intelligence ─────────────────────────────────────────────────

class ZoneCreate(BaseModel):
    name: str
    description: Optional[str] = None
    capacity: Optional[int] = None
    direction_mode: Literal["both", "entry", "exit"] = "both"
    sort_order: int = 0


class ZoneUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    capacity: Optional[int] = None
    direction_mode: Optional[Literal["both", "entry", "exit"]] = None
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class ZoneOut(BaseModel):
    id: str
    event_id: str
    name: str
    description: Optional[str] = None
    capacity: Optional[int] = None
    direction_mode: str
    sort_order: int
    is_active: bool
    occupancy: int = 0  # computed live count currently inside


class TicketTypeCreate(BaseModel):
    name: str
    color: Optional[str] = None
    description: Optional[str] = None
    capacity: Optional[int] = None
    allowed_zone_ids: Optional[list[str]] = None  # null/empty = all zones
    sort_order: int = 0


class TicketTypeUpdate(BaseModel):
    name: Optional[str] = None
    color: Optional[str] = None
    description: Optional[str] = None
    capacity: Optional[int] = None
    allowed_zone_ids: Optional[list[str]] = None
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class TicketTypeOut(BaseModel):
    id: str
    event_id: str
    name: str
    color: Optional[str] = None
    description: Optional[str] = None
    capacity: Optional[int] = None
    allowed_zone_ids: Optional[list[str]] = None
    sort_order: int
    is_active: bool
    assigned_count: int = 0


class GuestTicketAssign(BaseModel):
    ticket_type_id: Optional[str] = None  # null = clear


class ScanZoneRequest(BaseModel):
    zone_id: str
    direction: Optional[Literal["in", "out"]] = None  # default from zone mode
    guardian_token: Optional[str] = None
    guardian_guest_id: Optional[str] = None  # Authenticated staff identity verification


class ScanCheckoutRequest(BaseModel):
    guardian_token: Optional[str] = None
    guardian_guest_id: Optional[str] = None  # Authenticated staff identity verification


class ScanZoneResult(BaseModel):
    notifications: dict[str, str] = Field(default_factory=dict)
    status: str               # "ok" | "denied"
    denied: bool = False
    deny_reason: Optional[str] = None
    guest_name: str
    ticket_type: Optional[str] = None
    zone_name: str
    direction: str
    occupancy: int = 0
    journey_count: int = 0
    seat_number: Optional[str] = None
    table_name: Optional[str] = None
    guardian_name: Optional[str] = None
    guardian_verification_method: Optional[str] = None
    guardian_candidates: list[dict[str, str]] = Field(default_factory=list)


class PeakBucket(BaseModel):
    t: str        # ISO bucket start
    ins: int = 0
    outs: int = 0


class FlowEdge(BaseModel):
    from_zone: Optional[str] = None
    to_zone: str
    count: int


class JourneyStep(BaseModel):
    zone_name: Optional[str] = None
    direction: str
    scanned_at: datetime
    denied: bool = False
    deny_reason: Optional[str] = None
    scanned_by_user_id: Optional[str] = None
    scanned_by_name: Optional[str] = None
    scanned_by_email: Optional[str] = None
    guardian_guest_id: Optional[str] = None
    guardian_name: Optional[str] = None
    guardian_relationship: Optional[str] = None
    guardian_verification_method: Optional[str] = None


class GuardianAuthorizationEntry(BaseModel):
    child_guest_id: str
    guardian_guest_id: str
    relationship: str = "Authorized guardian"
    # Passthrough-only: the admin UI echoes these back unchanged for rows it
    # already loaded (see get_guardian_authorizations), so re-saving the panel
    # never silently un-confirms a pending RSVP/GuestHub-designated guardian.
    # Omitted entirely = a genuinely new admin-added row (legacy 2-key shape).
    source: Optional[str] = None
    confirmed_at: Optional[str] = None


class GuardianAuthorizationUpdate(BaseModel):
    enabled: bool
    authorizations: list[GuardianAuthorizationEntry] = Field(default_factory=list)
    designation_scope: Literal["party", "any_guest"] = "party"


# ── Menu ─────────────────────────────────────────────────────────────────────

class MenuItemCreate(BaseModel):
    name: str
    description: Optional[str] = None


class MenuItemOut(BaseModel):
    id: str
    category_id: str
    name: str
    description: Optional[str]


class MenuCategoryCreate(BaseModel):
    name: str
    day_label: Optional[str] = None
    display_only: bool = False
    guest_visible: Optional[bool] = None
    sort_order: int = 0
    selection_type: str = "single"  # single|multi|combo
    min_selections: int = 0
    max_selections: Optional[int] = None
    is_required: bool = False


class MenuCombinationItemOut(BaseModel):
    menu_item_id: str
    name: str
    quantity: int


class MenuCombinationOut(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    sort_order: int = 0
    items: list[MenuCombinationItemOut] = []


class MenuCombinationItemIn(BaseModel):
    menu_item_id: str
    quantity: int = 1


class MenuCombinationCreate(BaseModel):
    name: str
    description: Optional[str] = None
    sort_order: int = 0
    items: list[MenuCombinationItemIn] = []


class MenuCategoryOut(BaseModel):
    id: str
    event_id: str
    name: str
    day_label: Optional[str] = None
    display_only: bool = False
    guest_visible: bool = True
    sort_order: int
    selection_type: str = "single"
    min_selections: int = 0
    max_selections: Optional[int] = None
    is_required: bool = False
    items: list[MenuItemOut] = []
    combinations: list[MenuCombinationOut] = []


class GuestMenuChoiceOut(BaseModel):
    category_id: str
    menu_item_id: str


class GuestMenuSubmit(BaseModel):
    single: dict[str, str] = {}  # category_id → menu_item_id
    multi: dict[str, list[str]] = {}  # category_id → [menu_item_id, ...]
    combo: dict[str, str] = {}  # category_id → combination_id


# ── Guests ───────────────────────────────────────────────────────────────────

class GuestCreate(BaseModel):
    is_test: StrictBool = False
    first_name: str
    last_name: str
    email: Optional[str] = ""   # empty allowed for VVIP walk-ins with no contact email
    phone: Optional[str] = None
    is_vip: bool = False
    assigned_table_group_id: Optional[str] = None
    is_walk_in: bool = False   # added at the door, not on the original list
    # When a same-name guest already exists, add_guest() 409s with the match
    # instead of creating a second record -- set True to create anyway (the
    # admin confirmed these are genuinely two different people).
    confirm_duplicate: bool = False


class GuestUpdate(BaseModel):
    rsvp_guest_type: Optional[str] = Field(default=None, min_length=1, max_length=120)
    rsvp_relationship: Optional[str] = Field(default=None, max_length=120)
    is_junior: Optional[bool] = None
    gender: Optional[Literal["Male", "Female", "Other", "Prefer not to say", ""]] = None
    """Partial edit of a guest from the admin guest-edit modal (ported from prod)."""
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    is_vip: Optional[bool] = None
    sms_consent: Optional[bool] = None
    whatsapp_consent: Optional[bool] = None
    # Manual seating from the edit modal. Send "" to clear a table/seat; a non-empty
    # seat on an occupied (table, seat) pair returns 409.
    table_id: Optional[str] = None
    seat_number: Optional[str] = None


class GuestSessionAccessOut(BaseModel):
    zone_id: str
    name: str
    decision: str
    restricted: bool


class GuestOut(BaseModel):
    junior_platform_status: str | None = None
    junior_guardian_for: list[str] = Field(default_factory=list)
    shared_group_limit: int | None = None
    session_access: list[GuestSessionAccessOut] = Field(default_factory=list)
    is_test: Optional[bool] = None
    is_junior: bool = False
    model_config = ConfigDict(from_attributes=True)

    id: str
    event_id: str
    first_name: str
    last_name: str
    email: Optional[str] = None
    gender: Optional[str] = None
    phone: Optional[str]
    qr_token: str
    qr_generated_at: Optional[datetime]
    invite_sent_at: Optional[datetime]
    invite_status: Optional[str] = None
    email_delivery_status: Optional[str] = None
    email_delivery_event_type: Optional[str] = None
    email_delivery_kind: Optional[str] = None
    email_delivery_at: Optional[datetime] = None
    sms_delivery_status: Optional[str] = None
    sms_delivery_at: Optional[datetime] = None
    sms_provider: Optional[str] = None
    mms_delivery_status: Optional[str] = None
    mms_delivery_at: Optional[datetime] = None
    mms_provider: Optional[str] = None
    whatsapp_delivery_status: Optional[str] = None
    whatsapp_delivery_at: Optional[datetime] = None
    whatsapp_provider: Optional[str] = None
    invite_token: Optional[str] = None
    rsvp_status: str = "invited"
    rsvp_responded_at: Optional[datetime] = None
    admitted: bool
    admitted_at: Optional[datetime]
    admit_notified: bool
    table_id: Optional[str] = None
    seat_number: Optional[str] = None
    assigned_table_group_id: Optional[str] = None
    table_group_name: Optional[str] = None
    household_id: Optional[str] = None
    household_name: Optional[str] = None
    meal_served: bool = False
    is_vip: bool = False
    is_walk_in: bool = False
    ticket_type_id: Optional[str] = None
    sms_consent: bool = True
    whatsapp_consent: bool = True
    rsvp_submitter_guest_id: Optional[str] = None
    rsvp_submitter_name: Optional[str] = None
    rsvp_submitter_email: Optional[str] = None
    rsvp_submitter_phone: Optional[str] = None
    rsvp_relationship: Optional[str] = None
    rsvp_guest_type: Optional[str] = None
    paid_ticket_pass_design: Optional[dict] = None
    updated_at: Optional[datetime] = None
    rsvp_notes: Optional[str] = None


class GuestDuplicateGroup(BaseModel):
    normalized_name: str
    guests: list[GuestOut]


class MergeDuplicatesRequest(BaseModel):
    duplicate_ids: list[str]


# ── Scanner ──────────────────────────────────────────────────────────────────

class DailyAttendanceResult(BaseModel):
    status: str  # daily_recorded | already_recorded | invalid | not_active
    message: str
    guest: Optional[GuestOut] = None
    attendance_date: Optional[str] = None
    recorded_at: Optional[datetime] = None


class ScanResult(BaseModel):
    status: str  # admitted | already_admitted | invalid | not_active | not_assigned | pending_required_step | denied
    message: str
    guest: Optional[GuestOut] = None
    table_name: Optional[str] = None
    seat_number: Optional[str] = None
    experience_next_steps: list[ExperienceNextStepOut] = Field(default_factory=list)
    # Additive, staff-only operational context. Missing values are omitted by
    # clients, so basic and legacy events keep their compact admission result.
    guest_summary: dict[str, Optional[str]] = Field(default_factory=dict)
    eligibilities: list[dict[str, str]] = Field(default_factory=list)
    station_action: Optional[dict] = None
    remaining_action_count: int = 0
    # Additive — only populated for guardian-gated checkouts; every other
    # ScanResult caller (perform_admission, etc.) omits them as before.
    guardian_name: Optional[str] = None
    guardian_verification_method: Optional[str] = None
    guardian_candidates: list[dict[str, str]] = Field(default_factory=list)


class EventBrief(BaseModel):
    timezone: Optional[str] = None
    venue_name: Optional[str] = None
    venue_address: Optional[str] = None
    external_website_url: Optional[str] = Field(default=None, max_length=2000)
    guest_hub_layout: Optional[str] = None
    rsvp_landing_layout: Optional[Literal["current", "welcome"]] = None
    name: str
    couples_name: str
    event_date: datetime
    status: str
    seating_enabled: bool = False
    partner_pairing_enabled: bool = False
    experience_enabled: bool = False
    live_program_enabled: bool = False
    # Exit scanning is opt-in per event.  The pass must not expose an exit QR
    # unless an organiser has explicitly enabled it.
    checkout_enabled: bool = False
    menu_enabled: bool = False
    notify_sms: bool = True
    notify_whatsapp: bool = True
    notify_consent_prompt_enabled: bool = True
    # Gift registry — surfaced on the ticket so guests can reach it from their pass.
    registry_enabled: bool = False
    registry_token: Optional[str] = None
    registry_message: Optional[str] = None
    # FestioMe group messaging — surfaced on the pass/hub so admitted guests can
    # open their event community directly.
    festiome_addon_enabled: bool = False
    festiome_enabled: bool = False
    seating_term: Optional[str] = None
    seat_term: Optional[str] = None


class PartnerInfo(BaseModel):
    first_name: str
    last_name: str
    email: str
    admitted: bool = False


class TicketView(BaseModel):
    status: str  # valid | admitted | invalid
    guest: Optional[GuestOut] = None
    event: Optional[EventBrief] = None
    table_name: Optional[str] = None
    seat_number: Optional[str] = None
    menu_locked: bool = False
    menu_categories: list[MenuCategoryOut] = []
    # Shape: {"single": {category_id: item_id}, "multi": {category_id: [item_ids]}, "combo": {category_id: combo_id}}
    guest_choices: dict[str, dict] = {}
    partner: Optional[PartnerInfo] = None


class PairRequest(BaseModel):
    partner_first_name: str
    partner_last_name: str
    partner_email: str


# ── Dashboard ─────────────────────────────────────────────────────────────────

class ZoneOccupancy(BaseModel):
    name: str
    inside: int
    capacity: Optional[int] = None


class TableReport(BaseModel):
    name: str
    capacity: Optional[int] = None
    seated: int = 0
    checked_in: int = 0
    served: int = 0


class DashboardBreakdown(BaseModel):
    name: str
    total: int = 0
    admitted: int = 0
    pending: int = 0
    capacity: Optional[int] = None


class DashboardTimelinePoint(BaseModel):
    label: str
    count: int


class DashboardInviteDelivery(BaseModel):
    sent: int = 0
    failed: int = 0
    unsent: int = 0


class DashboardEmailDelivery(BaseModel):
    sent: int = 0
    delivered: int = 0
    opened: int = 0
    clicked: int = 0
    delayed: int = 0
    bounced: int = 0
    failed: int = 0
    complained: int = 0
    suppressed: int = 0
    unknown: int = 0
    tracked: int = 0


class DashboardChannelDelivery(BaseModel):
    channel: str
    sent: int = 0
    delivered: int = 0
    failed: int = 0


class DashboardCredits(BaseModel):
    balance: float = 0
    spent: int = 0


class DashboardContactStats(BaseModel):
    email_available: int = 0
    phone_available: int = 0
    both_available: int = 0
    no_contact: int = 0
    invite_sent: int = 0
    invite_failed: int = 0
    responses_received: int = 0


class MenuEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    couples_name: Optional[str] = None
    menu_enabled: bool = True


class DashboardStats(BaseModel):
    total: int
    admitted: int
    pending: int
    walk_in: int = 0   # guests added at the door (kiosk or manual walk-in)
    checkout_enabled: bool = False
    checked_out: int = 0   # distinct guests with a recorded exit scan
    admitted_guests: list[GuestOut]
    # RSVP breakdown (always present)
    rsvp_confirmed: int = 0
    rsvp_declined: int = 0
    rsvp_pending: int = 0
    rsvp_invited: int = 0
    vip_total: int = 0
    vip_admitted: int = 0
    invite_delivery: DashboardInviteDelivery = DashboardInviteDelivery()
    email_delivery: DashboardEmailDelivery = DashboardEmailDelivery()
    message_delivery: list[DashboardChannelDelivery] = []
    credits: DashboardCredits = DashboardCredits()
    contact_stats: DashboardContactStats = DashboardContactStats()
    arrival_timeline: list[DashboardTimelinePoint] = []
    pending_guests: list[GuestOut] = []
    ticket_types: list[DashboardBreakdown] = []
    table_groups: list[DashboardBreakdown] = []
    # Adaptive sections — only populated when the feature is enabled
    zones: list[ZoneOccupancy] = []
    catering_served: Optional[int] = None
    catering_total: Optional[int] = None
    tables: list[TableReport] = []


# ── Menu dashboard ────────────────────────────────────────────────────────────

class MenuItemTotal(BaseModel):
    item_id: str
    name: str
    category_name: str
    count: int


class MenuCombinationTotal(BaseModel):
    combination_id: str
    name: str
    count: int


class MenuDashboardGuest(BaseModel):
    guest_id: str
    name: str
    email: Optional[str] = None
    table_name: Optional[str] = None
    seat_number: Optional[str] = None
    admitted: bool
    meal_served: bool
    is_vip: bool = False
    single: dict[str, dict] = {}  # category_id → {item_name, category_name}
    multi: dict[str, dict] = {}  # category_id → {category_name, items: [item_name]}
    combo: dict[str, dict] = {}  # category_id → {category_name, combination_name, items: [item_name]}
    # category_id → served (bool). Per-category fulfillment — see
    # GuestMealFulfillment. Empty for events that predate this / haven't
    # served anything yet; frontend falls back to the legacy `meal_served`
    # single button when the event has 0-1 selectable categories.
    served_categories: dict[str, bool] = {}


class MealTrackingIn(BaseModel):
    tracking_mode: Literal["headcount", "orders", "both"]
    expected_mode: Literal["headcount", "orders", "both"]


class MealAttendanceIn(BaseModel):
    token: str = Field(min_length=1, max_length=500)


class MealAttendanceCorrectionIn(BaseModel):
    expected_attended_at: datetime
    reason: str = Field(min_length=8, max_length=1000)


class MealProgressIn(BaseModel):
    status: Literal["preparing", "ready", "served"]
    expected_status: Literal["pending", "preparing", "ready", "served"]
    selection_key: str = Field(min_length=64, max_length=64)


class MenuDashboardOut(BaseModel):
    meal_services: list[dict] = Field(default_factory=list)
    meal_attendance_can_configure: bool = False
    meal_requests: list[dict] = Field(default_factory=list)
    item_totals: list[MenuItemTotal]
    combination_totals: list[MenuCombinationTotal]
    guests: list[MenuDashboardGuest]
    # True when staff should use the per-category served buttons instead of
    # the single legacy "Mark served" button (2+ selectable categories).
    multi_category_serving: bool = False


# ── Invite page & RSVP ───────────────────────────────────────────────────────

class RSVPQuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    question: str
    question_type: str   # "text" | "select" | "boolean"
    options: Optional[str] = None  # JSON string e.g. '["Option A","Option B"]'
    is_required: bool
    sort_order: int


class RSVPQuestionCreate(BaseModel):
    question: str
    question_type: Literal["text", "select", "boolean"] = "text"
    options: Optional[str] = None
    is_required: bool = False
    sort_order: int = 0


class RSVPQuestionUpdate(BaseModel):
    question: Optional[str] = None
    question_type: Optional[Literal["text", "select", "boolean"]] = None
    options: Optional[str] = None
    is_required: Optional[bool] = None
    sort_order: Optional[int] = None


class InviteSettingsUpdate(BaseModel):
    rsvp_enabled: Optional[bool] = None
    invite_theme: Optional[Literal["default", "gold", "rose", "midnight", "forest"]] = None
    invite_message: Optional[str] = None
    rsvp_collect_phone: Optional[bool] = None
    rsvp_collect_email: Optional[bool] = None
    rsvp_email_required: Optional[bool] = None
    rsvp_phone_required: Optional[bool] = None
    rsvp_invitee_email_required: Optional[bool] = None
    rsvp_invitee_phone_required: Optional[bool] = None
    rsvp_allow_duplicate_emails: Optional[bool] = None
    rsvp_capacity: Optional[int] = None
    invite_cover_image: Optional[str] = None
    logo_url: Optional[str] = None
    guest_hub_layout: Optional[Literal["classic", "companion", "journey", "complete", "app"]] = None
    rsvp_landing_layout: Optional[Literal["current", "welcome"]] = None
    invite_mode: Optional[Literal["open", "closed"]] = None
    rsvp_deadline: Optional[datetime] = None
    event_time_tbd: Optional[bool] = None
    rsvp_require_approval: Optional[bool] = None
    rsvp_multi_invitee_enabled: Optional[bool] = None
    rsvp_multi_invitee_limit: Optional[int] = None
    rsvp_multi_invitee_limit_rules: Optional[dict[str, int]] = None
    rsvp_category_seating_rules: Optional[dict[str, dict[str, Optional[str]]]] = None
    rsvp_invitee_type_options: Optional[list[str]] = None
    rsvp_invitee_age_options: Optional[list[str]] = None
    rsvp_invitee_contact_exempt_types: Optional[list[str]] = None
    # Invite page display toggles
    invite_countdown_enabled: Optional[bool] = None
    invite_capacity_bar_enabled: Optional[bool] = None
    invite_share_enabled: Optional[bool] = None
    invite_add_to_calendar_enabled: Optional[bool] = None
    rsvp_confetti_enabled: Optional[bool] = None

    @field_validator("rsvp_deadline", mode="after")
    @classmethod
    def _strip_tz(cls, v):
        # The DB stores naive UTC; the frontend sends tz-aware ISO ("…Z"). Without
        # this, setting rsvp_deadline raises asyncpg DataError (naive vs aware).
        if v is not None and v.tzinfo is not None:
            return v.astimezone(timezone.utc).replace(tzinfo=None)
        return v


class GuestHubRecoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    destination: Literal["home", "programme", "festiome"] = "home"
    email: EmailStr
    first_name: str = Field(default="", max_length=100)
    last_name: str = Field(default="", max_length=100)


class GuestHubRecoveryResponse(BaseModel):
    message: str


class RegistrationRequirementOut(BaseModel):
    question_id: str
    accepted_answer: str
    message: str


class InvitePageOut(BaseModel):
    registration_requirements: list[RegistrationRequirementOut] = Field(default_factory=list)
    registration_profile: Literal["adult_learning"] | None = None
    external_registration_url: Optional[str] = Field(default=None, max_length=2000)
    organizer_phones: list[str] = Field(default_factory=list, max_length=5)
    external_website_url: Optional[str] = Field(default=None, max_length=2000)
    event_type: Optional[str] = None
    self_checkin_enabled: bool = False
    event_code: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    couples_name: str
    event_date: datetime
    # Optional end date/time for multi-day events; NULL for single-day events.
    event_end_date: Optional[datetime] = None
    # IANA timezone the event runs in (e.g. "Africa/Lagos"). Without this the
    # frontend falls back to each guest's own browser timezone to format
    # event_date, which silently shows the wrong wall-clock time to anyone not
    # in the same offset as whoever happens to view it "correctly" by luck.
    timezone: Optional[str] = None
    description: Optional[str]
    venue_name: Optional[str] = None
    venue_address: Optional[str] = None
    hotel_name: Optional[str] = None
    hotel_address: Optional[str] = None
    admission_note: Optional[str] = None
    invite_theme: str
    invite_message: Optional[str]
    rsvp_token: Optional[str] = None
    rsvp_enabled: bool
    experience_enabled: bool = False
    live_program_enabled: bool = False
    festiome_addon_enabled: bool = False
    festiome_enabled: bool = False
    engagement_enabled: bool = False
    guest_hub_v2: bool = True
    guest_hub_layout: Optional[str] = None
    rsvp_landing_layout: Optional[Literal["current", "welcome"]] = None
    rsvp_collect_phone: bool
    rsvp_collect_email: bool
    rsvp_email_required: bool = True
    rsvp_phone_required: bool = False
    rsvp_invitee_email_required: bool = False
    rsvp_invitee_phone_required: bool = False
    rsvp_allow_duplicate_emails: bool = False
    rsvp_capacity: Optional[int]
    rsvp_waitlist_enabled: bool = False
    invite_cover_image: Optional[str] = None
    logo_url: Optional[str] = None
    invite_mode: str = "open"
    rsvp_deadline: Optional[datetime] = None
    event_time_tbd: bool = False
    rsvp_require_approval: bool = False
    rsvp_multi_invitee_enabled: bool = False
    rsvp_multi_invitee_limit: int = 10
    rsvp_multi_invitee_limit_rules: Optional[dict[str, int]] = None
    rsvp_invitee_type_options: Optional[list[str]] = None
    rsvp_invitee_age_options: Optional[list[str]] = None
    rsvp_invitee_contact_exempt_types: Optional[list[str]] = None
    # rsvp_count populated by the endpoint
    rsvp_count: int = 0
    # deadline_passed computed by the endpoint
    deadline_passed: bool = False
    questions: list[RSVPQuestionOut] = []
    # Logistics: address/size collection needed for this event, if any.
    shipping: Optional[InviteShippingOut] = None
    registry_enabled: bool = False
    registry_token: Optional[str] = None
    # Guardian pickup authorization: lets the RSVP form show the junior
    # toggle/pickup picker, and GuestHub know whether to check for pending
    # guardian confirmations.
    junior_guardian_handoff_enabled: bool = False
    guardian_designation_scope: str = "party"
    # Speaker Showcase cross-link — lets FestioHub decide whether to include
    # a Speakers tab, and the ticketing/standalone pages fetch the same list.
    speaker_enabled: bool = False
    speaker_token: Optional[str] = None
    speaker_show_before_rsvp: bool = False
    # Partner/exhibitor showcase cross-link for capability-aware guest homes.
    partner_enabled: bool = False
    partner_token: Optional[str] = None
    seating_term: Optional[str] = None
    seat_term: Optional[str] = None
    # Invite page display toggles (all default True)
    invite_countdown_enabled: bool = True
    invite_capacity_bar_enabled: bool = True
    invite_share_enabled: bool = True
    invite_add_to_calendar_enabled: bool = True
    rsvp_confetti_enabled: bool = True


class RSVPInviteeSubmit(BaseModel):
    full_name: str = ""
    first_name: str = ""
    last_name: str = ""
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    relationship: Optional[str] = None
    guest_type: Optional[str] = None
    age_group: Optional[str] = None
    notes: Optional[str] = None
    # Opt-in junior safeguarding, only meaningful when the event has
    # junior_guardian_handoff_enabled. The submitter is always auto-authorized
    # for their own junior invitees; these indices additionally name OTHER
    # invitees in THIS SAME submission (never an external/unregistered person,
    # never an admin-only guest) as also authorized to pick this one up —
    # pending that named person's own confirmation (see guardian-authorizations
    # /confirm). Non-junior invitees get no guardian tracking at all.
    is_junior: bool = False
    pickup_authorized_by_invitee_indices: list[int] = Field(default_factory=list)


class RSVPSubmit(BaseModel):
    is_test: StrictBool = False
    first_name: str
    last_name: str
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    sms_consent: bool = False
    whatsapp_consent: bool = False
    # key = question_id, value = answer string
    answers: dict[str, str] = {}
    invitees: list[RSVPInviteeSubmit] = []
    # Logistics add-on (optional): shipping address + per-shipment size choices.
    shipping_address: Optional[ShippingAddressUpdate] = None
    sizes: dict[str, str] = {}  # shipment_id -> size


class RSVPConfirm(BaseModel):
    id: str
    qr_token: str
    # Personal token that powers the guest's cross-device Guest Hub link
    # (/r/{invite_token}). Generated for self-registrations so the Hub is
    # reachable from any browser, not just the one that RSVP'd.
    invite_token: str | None = None
    first_name: str
    last_name: str
    rsvp_status: str = "confirmed"
    message: str = "RSVP confirmed!"


# ── Personalised (token) invite — closed mode ────────────────────────────────

class InviteGuestPrefill(BaseModel):
    """The invited guest's known details, used to pre-fill the RSVP form.
    `email_locked` / `phone_locked` flag which identifiers came from the
    planner's list and must not be edited (they're the identity key)."""
    first_name: str
    last_name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    sms_consent: bool = False
    whatsapp_consent: bool = False
    rsvp_status: str = "invited"
    email_locked: bool = False
    phone_locked: bool = False
    identity_locked: bool = False


class MyJuniorGuardian(BaseModel):
    guardian_guest_id: str
    name: str
    relationship: str
    status: Literal["admin", "confirmed", "pending"]


class MyJunior(BaseModel):
    """One of the requesting guest's own RSVP-submitted children that's
    marked as needing pickup authorization, with their current guardians."""
    child_guest_id: str
    child_name: str
    checked_in: bool = False
    guardians: list[MyJuniorGuardian] = Field(default_factory=list)


class MyPartyMember(BaseModel):
    guest_id: str
    name: str


class MyJuniorsOut(BaseModel):
    juniors: list[MyJunior] = Field(default_factory=list)
    # Other guests from the SAME RSVP submission (siblings, the submitter
    # themself) — always offerable as a pickup guardian regardless of the
    # event's designation_scope setting.
    party: list[MyPartyMember] = Field(default_factory=list)
    parent_checked_in: bool = False
    designation_scope: Literal["party", "any_guest"] = "party"


class GuardianSearchResult(BaseModel):
    guest_id: str
    name: str


class GuardianAddRequest(BaseModel):
    child_guest_id: str
    guardian_guest_id: str
    relationship: str = "Authorized guardian"


class PendingGuardianConfirmation(BaseModel):
    """A pickup-authorization naming this guest as guardian, awaiting their
    own confirmation before it's usable at checkout/zone-scan."""
    child_guest_id: str
    child_name: str
    relationship: str


class GuardianConfirmRequest(BaseModel):
    child_guest_ids: list[str] = Field(default_factory=list)  # empty = confirm all pending


class InviteTokenPageOut(BaseModel):
    """Payload for a personalised /r/{invite_token} link: the event page plus
    the specific guest's prefill + response state."""
    event: InvitePageOut
    guest: InviteGuestPrefill
    deadline_passed: bool = False
    already_responded: bool = False
    pending_guardian_confirmations: list[PendingGuardianConfirmation] = Field(default_factory=list)


class RSVPTokenSubmit(BaseModel):
    status: Literal["confirmed", "declined"] = "confirmed"
    # Editable fields; email is never editable on a token link (identity key).
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    phone: Optional[str] = None
    sms_consent: bool = False
    whatsapp_consent: bool = False
    answers: dict[str, str] = {}
    shipping_address: Optional[ShippingAddressUpdate] = None
    sizes: dict[str, str] = {}  # shipment_id -> size


# ── Broadcast ────────────────────────────────────────────────────────────────

class BroadcastExtraRecipient(BaseModel):
    """A one-off recipient who isn't on the guest list (e.g. a vendor or
    plus-one found by typing an email/phone directly into the broadcast panel).
    Name is required — without it, {{guest_first_name}} has nothing real to
    render (see events.py broadcast_message)."""
    name: str = Field(min_length=1)
    email: Optional[EmailStr] = None
    phone: Optional[str] = None


class BroadcastRequest(BaseModel):
    message: str
    # What the organizer is sending. Contextual message types let the backend
    # add the correct per-guest Festio Pass link instead of asking organizers
    # to copy/paste personal URLs into a free-text broadcast.
    message_type: Literal["general", "thank_you", "feedback", "experience_stage"] = "general"
    subject: Optional[str] = None
    # Required for feedback / Experience-stage messages so the selected live
    # form or workflow step is explicit and auditable.
    experience_step_id: Optional[str] = None
    # which guests to target:
    #   all          — everyone on the guest list
    #   admitted     — checked in (admitted == True)
    #   not_admitted — not yet checked in
    #   confirmed    — RSVP'd attending
    #   declined     — RSVP'd no
    #   no_reply     — invited but no RSVP response yet
    #   none         — no guest segment at all (used when only sending to
    #                  guest_ids and/or extra_recipients)
    target: Literal[
        "all", "admitted", "not_admitted", "confirmed", "declined", "no_reply",
        "feedback_nonresponders", "none"
    ] = "all"
    # When non-empty, restricts the send to exactly these guest ids (picked via
    # search) instead of the `target` segment.
    guest_ids: list[str] = []
    # Typed-in recipients who aren't on the guest list at all.
    extra_recipients: list[BroadcastExtraRecipient] = []
    channels: list[Literal["email", "sms", "whatsapp", "mms"]] = ["sms"]
    # Image to attach when "mms" is selected — required, HTTPS only.
    mms_media_url: Optional[str] = None
    # Per-send override of which approved WhatsApp template to use, picked in
    # the Broadcast composer itself. Falls back to the "broadcast"
    # MessageTemplate override's saved whatsapp_template_ref/_vars (Templates
    # editor) when omitted -- see routers/events.py::broadcast_message.
    whatsapp_template_ref: Optional[str] = None
    whatsapp_template_vars: Optional[dict[str, str]] = None


class CheckoutRequest(BaseModel):
    event_id: str
    tier: str


class CurrencyRequest(BaseModel):
    event_id: str
    currency: Literal["USD", "NGN"]


class CheckoutOut(BaseModel):
    url: str
    provider: str


class BroadcastResult(BaseModel):
    queued: int
    # couldn't reach: no email (for email) and no phone (for sms/whatsapp)
    skipped_no_contact: int
    skipped_no_consent: int
    skipped_no_credits: int = 0
    broadcast_log_id: Optional[str] = None


# ── Manual invite ─────────────────────────────────────────────────────────────

class ManualInviteRecipient(BaseModel):
    name: str
    email: Optional[EmailStr] = None
    phone: Optional[str] = None


class ManualInviteRequest(BaseModel):
    recipients: list[ManualInviteRecipient]
    channels: list[Literal["email", "sms", "whatsapp"]] = ["email"]


class ManualInviteResult(BaseModel):
    sent: int
    skipped: int
    errors: list[str] = []


# ── Public API: API keys & webhooks ─────────────────────────────────────────

class ApiKeyCreate(BaseModel):
    name: str
    scope: Literal["read_only", "read_write"] = "read_only"


class ApiKeyOut(BaseModel):
    id: str
    name: str
    key_prefix: str
    scope: str
    created_at: datetime
    last_used_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None


class ApiKeyCreated(ApiKeyOut):
    key: str   # full key — present only in the create response, never again


class WebhookEndpointCreate(BaseModel):
    url: str
    event_types: list[str]


class WebhookEndpointOut(BaseModel):
    id: str
    url: str
    event_types: list[str]
    is_active: bool
    created_at: datetime


class WebhookEndpointCreated(WebhookEndpointOut):
    secret: str   # full secret — present only in the create response, never again


class WebhookDeliveryOut(BaseModel):
    id: str
    event_type: str
    status: str
    attempt_count: int
    last_error: Optional[str] = None
    created_at: datetime
    delivered_at: Optional[datetime] = None


# Deliberately small, curated shapes for the public API — NOT the full
# internal EventOut/GuestOut, which carry many UI/internal-only fields a
# third-party integration has no business seeing.
class PublicEventOut(BaseModel):
    # venue_name/venue_address deliberately excluded — many events use a
    # private home address, and this is handed to any third-party integration
    # holding an API key, not just invited guests. An integration that
    # genuinely needs the venue can be given it directly by the org.
    id: str
    name: str
    event_date: datetime
    event_end_date: Optional[datetime] = None
    timezone: Optional[str] = None
    status: str


class PublicGuestCreate(BaseModel):
    first_name: str
    last_name: str
    email: Optional[str] = ""
    phone: Optional[str] = None
    is_vip: bool = False


class PublicGuestUpdate(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    is_vip: Optional[bool] = None
    sms_consent: Optional[bool] = None
    whatsapp_consent: Optional[bool] = None


class PublicGuestOut(BaseModel):
    id: str
    first_name: str
    last_name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    rsvp_status: str
    admitted: bool
    admitted_at: Optional[datetime] = None


# ── Public API v2: tables, table groups, Experience ──────────────────────────
# Curated projections (not the internal admin schemas reused verbatim) — same
# reasoning as PublicEventOut excluding venue address. Notably exclude
# floor-plan-only fields (pos_x/pos_y/shape/rotation) since those belong to the
# floor-plan designer, not organizer data an integration would set.

class PublicSeatingTableCreate(BaseModel):
    name: str
    capacity: int
    category: Optional[str] = None
    sort_order: Optional[int] = None


class PublicSeatingTableUpdate(BaseModel):
    name: Optional[str] = None
    capacity: Optional[int] = None
    category: Optional[str] = None
    sort_order: Optional[int] = None


class PublicSeatingTableOut(BaseModel):
    id: str
    event_id: str
    name: str
    capacity: int
    category: Optional[str] = None
    sort_order: int = 0
    assigned_count: int = 0


class PublicTableGroupCreate(BaseModel):
    name: str
    tag: Optional[str] = None
    description: Optional[str] = None
    sort_order: Optional[int] = None
    table_ids: Optional[list[str]] = None


class PublicTableGroupUpdate(BaseModel):
    name: Optional[str] = None
    tag: Optional[str] = None
    description: Optional[str] = None
    sort_order: Optional[int] = None
    table_ids: Optional[list[str]] = None


class PublicTableGroupOut(BaseModel):
    id: str
    event_id: str
    name: str
    tag: str
    description: Optional[str] = None
    sort_order: int = 0
    table_ids: list[str] = []
    assigned_guest_count: int = 0
    total_seats: int = 0
    remaining_seats: int = 0
    over_capacity: bool = False


class PublicTableGroupTablesUpdate(BaseModel):
    table_ids: list[str] = []


class PublicExperienceStepIn(BaseModel):
    key: str
    type: ExperienceStepType
    title: str
    description: Optional[str] = None
    sort_order: int = 0
    required: bool = True
    enabled: bool = True
    blocks_checkin: bool = False
    starts_offset_seconds: Optional[int] = Field(default=None, ge=0)
    duration_seconds: Optional[int] = Field(default=None, gt=0)
    conditions: Optional[dict] = None
    config: Optional[dict] = None

    @field_validator("key", "title", mode="after")
    @classmethod
    def clean_required_text(cls, v):
        cleaned = " ".join((v or "").split())
        if not cleaned:
            raise ValueError("value is required")
        return cleaned

    @field_validator("conditions", "config", mode="after")
    @classmethod
    def validate_json_shape(cls, v):
        _validate_experience_json(v)
        return v


class PublicExperienceStepUpdate(BaseModel):
    key: Optional[str] = None
    type: Optional[ExperienceStepType] = None
    title: Optional[str] = None
    description: Optional[str] = None
    sort_order: Optional[int] = None
    required: Optional[bool] = None
    enabled: Optional[bool] = None
    blocks_checkin: Optional[bool] = None
    starts_offset_seconds: Optional[int] = Field(default=None, ge=0)
    duration_seconds: Optional[int] = Field(default=None, gt=0)
    conditions: Optional[dict] = None
    config: Optional[dict] = None

    @field_validator("key", "title", mode="after")
    @classmethod
    def clean_optional_text(cls, v):
        if v is None:
            return v
        cleaned = " ".join(v.split())
        if not cleaned:
            raise ValueError("value cannot be blank")
        return cleaned

    @field_validator("conditions", "config", mode="after")
    @classmethod
    def validate_json_shape(cls, v):
        _validate_experience_json(v)
        return v


class PublicExperienceStepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workflow_id: str
    key: str
    type: str
    title: str
    description: Optional[str] = None
    sort_order: int
    required: bool
    enabled: bool
    blocks_checkin: bool = False
    starts_offset_seconds: Optional[int] = None
    duration_seconds: Optional[int] = None
    is_segment: bool = False
    conditions: Optional[dict] = None
    config: Optional[dict] = None
    created_at: datetime
    updated_at: datetime


class PublicExperienceWorkflowCreate(BaseModel):
    name: str = "Default Experience"
    steps: list[PublicExperienceStepIn] = Field(default_factory=list)

    @field_validator("name", mode="after")
    @classmethod
    def clean_name(cls, v):
        cleaned = " ".join((v or "").split())
        if not cleaned:
            raise ValueError("Workflow name is required")
        return cleaned


class PublicExperienceWorkflowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    event_id: str
    name: str
    status: str
    version: int
    is_default: bool
    created_at: datetime
    updated_at: datetime
    steps: list[PublicExperienceStepOut] = []


class PublicStepsBulkCreate(BaseModel):
    steps: list[PublicExperienceStepIn] = Field(min_length=1, max_length=100)


class PublicExperienceStepReorder(BaseModel):
    step_ids: list[str] = Field(default_factory=list)


class PublicConsentFormUpsert(BaseModel):
    title: str = "Event consent"
    body: str
    require_signature: bool = True

    @field_validator("title", "body", mode="after")
    @classmethod
    def clean_consent_text(cls, v):
        cleaned = (v or "").strip()
        if not cleaned:
            raise ValueError("value is required")
        return cleaned


class PublicConsentFormOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    event_id: str
    title: str
    body: str
    version: int
    is_active: bool
    require_signature: bool
    created_at: datetime
    updated_at: datetime


class PublicConsentSignatureOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    guest_id: str
    signer_name: str
    signed_at: datetime


class PublicFeedbackReminderRequest(BaseModel):
    channels: list[str] = Field(default_factory=lambda: ["email"])
    subject: Optional[str] = None
    message: Optional[str] = None


# ── Event Calendars ───────────────────────────────────────────────────────────

class ContactListCreate(BaseModel):
    name: str


class ContactListOut(BaseModel):
    id: str
    name: str
    contact_count: int = 0
    created_at: datetime


class ContactCreate(BaseModel):
    first_name: str
    last_name: Optional[str] = None
    email: EmailStr


class ContactPaste(BaseModel):
    text: str   # one "Name,email@x.com" (or "First Last,email") per line


class ContactOut(BaseModel):
    id: str
    first_name: str
    last_name: Optional[str] = None
    email: str
    created_at: datetime


class CalendarCreate(BaseModel):
    title: str
    description: Optional[str] = None
    visibility: Literal["public", "private"] = "public"
    hide_past_events: bool = True


class CalendarUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    visibility: Optional[Literal["public", "private"]] = None
    hide_past_events: Optional[bool] = None
    logo_width: Optional[int] = None


class CalendarOut(BaseModel):
    id: str
    title: str
    description: Optional[str] = None
    logo_url: Optional[str] = None
    logo_width: Optional[int] = None
    visibility: str
    hide_past_events: bool
    share_token: Optional[str] = None
    event_ids: list[str] = []
    event_click_counts: dict[str, int] = {}
    contact_list_ids: list[str] = []
    view_count: int = 0
    created_at: datetime
    updated_at: datetime


class CalendarContactListsUpdate(BaseModel):
    contact_list_ids: list[str] = []


class CalendarEventReorder(BaseModel):
    event_ids: list[str]


class PublicCalendarEventOut(BaseModel):
    # venue_name/venue_address deliberately excluded — same reasoning as
    # PublicEventOut (public_api.py): many events use a private home address,
    # and a calendar page is even more exposed than an API response (browsable,
    # shareable, potentially search-indexed).
    id: str
    name: str
    event_date: datetime
    invite_cover_image: Optional[str] = None
    logo_url: Optional[str] = None
    invite_message: Optional[str] = None
    rsvp_status: Optional[str] = None
    admitted: Optional[bool] = None
    register_url: str


class PublicCalendarContactOut(BaseModel):
    first_name: str
    email: str


class PublicCalendarOut(BaseModel):
    mode: Literal["public", "private"]
    title: str
    description: Optional[str] = None
    logo_url: Optional[str] = None
    logo_width: Optional[int] = None
    contact: Optional[PublicCalendarContactOut] = None
    events: list[PublicCalendarEventOut] = []


# Resolve forward refs declared before their targets (MenuCategoryOut).
GuestJourneyOut.model_rebuild()


# ── Donation Tracker ─────────────────────────────────────────────────────────

DonationChannel = Literal["festio_pay", "cash_app", "zelle", "paypal", "bank_transfer", "offline", "pledge"]
DonationStatus = Literal["initiated", "pending_verification", "confirmed", "pledged", "failed", "refunded", "cancelled"]


class DonationChannelConfig(BaseModel):
    type: DonationChannel
    enabled: bool = True
    label: str
    public_instructions: Optional[str] = None
    # Cash App: the recipient's cash.app link (e.g. https://cash.app/$handle).
    # Festio Pay: the provider checkout URL. Nothing else uses this.
    checkout_url: Optional[str] = None
    # PayPal / Zelle recipient contact -- never used to construct a paypal.me
    # or any other guessed URL, only displayed for the donor to copy.
    recipient_email: Optional[str] = None
    recipient_phone: Optional[str] = None
    # Bank transfer receiving-account details. routing_number, account_type
    # and account_holder_name are frequently unverified when a campaign is
    # first set up -- the public page shows "Pending verification" for any
    # of these left blank rather than fabricating a value.
    bank_name: Optional[str] = None
    account_number: Optional[str] = None
    routing_number: Optional[str] = None
    account_type: Optional[str] = None
    account_holder_name: Optional[str] = None


class DonationCampaignUpdate(BaseModel):
    enabled: bool = False
    title: str = Field(default="Support this event", min_length=1, max_length=255)
    description: Optional[str] = None
    goal_minor: int = Field(default=0, ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=10)
    public_total_mode: Literal["confirmed_only", "confirmed_and_pledged_separate"] = "confirmed_only"
    show_donor_names: bool = True
    show_donor_amounts: bool = True
    show_pledged_total: bool = False
    celebrate_milestones: bool = True
    milestones_minor: list[int] = Field(default_factory=list)
    channels: list[DonationChannelConfig] = Field(default_factory=list)


class DonationContributionCreate(BaseModel):
    channel: DonationChannel
    amount_minor: int = Field(gt=0)
    donor_name: Optional[str] = Field(default=None, max_length=255)
    donor_email: Optional[EmailStr] = None
    donor_phone: Optional[str] = Field(default=None, max_length=50)
    contact_consent: bool = False
    anonymous_publicly: bool = False
    hide_amount_publicly: bool = False
    message: Optional[str] = Field(default=None, max_length=1000)
    expected_payment_channel: Optional[DonationChannel] = None
    expected_payment_date: Optional[datetime] = None
    provider_reference: Optional[str] = Field(default=None, max_length=255)
    registry_item_id: Optional[str] = Field(default=None, max_length=36)

    @field_validator("donor_email", mode="before")
    @classmethod
    def _blank_email_is_none(cls, value):
        return value or None


class DonationOfflineCreate(DonationContributionCreate):
    status: Literal["pending_verification", "confirmed", "pledged"] = "confirmed"
    # Staff-only context for a contribution with no donor identity at all
    # (e.g. a collection basket count) -- never settable by the public donor
    # form, so it lives here rather than on the shared base schema.
    source: Optional[str] = Field(default=None, max_length=120)


class DonationTransitionIn(BaseModel):
    note: Optional[str] = Field(default=None, max_length=1000)
    provider_reference: Optional[str] = Field(default=None, max_length=255)
    # Confirming at the reported (actually-received) amount reconciles the
    # discrepancy in the same call: amount_minor is updated to this value
    # and reported_amount_minor is cleared.
    reported_amount_minor: Optional[int] = Field(default=None, gt=0)


class DonationDiscrepancyIn(BaseModel):
    reported_amount_minor: int = Field(gt=0)
    note: Optional[str] = Field(default=None, max_length=1000)


class DonationBulkVerifyIn(BaseModel):
    contribution_ids: list[str] = Field(min_length=1, max_length=200)
    note: Optional[str] = Field(default=None, max_length=1000)


class DonationBulkVerifyResult(BaseModel):
    confirmed: list[str] = Field(default_factory=list)
    failed: list[dict] = Field(default_factory=list)


class DonationAuditEntryOut(BaseModel):
    id: str
    contribution_id: str
    donor_name: Optional[str] = None
    reference: str
    amount_minor: int
    currency: str
    channel: str
    from_status: Optional[str] = None
    to_status: str
    actor_name: Optional[str] = None
    note: Optional[str] = None
    created_at: datetime


class DonationContributionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    registry_item_id: Optional[str] = None
    channel: str
    amount_minor: int
    reported_amount_minor: Optional[int] = None
    currency: str
    status: str
    donor_name: Optional[str] = None
    donor_email: Optional[str] = None
    donor_phone: Optional[str] = None
    source: Optional[str] = None
    contact_consent: bool = False
    anonymous_publicly: bool
    hide_amount_publicly: bool
    message: Optional[str] = None
    expected_payment_channel: Optional[str] = None
    expected_payment_date: Optional[datetime] = None
    reference: str
    provider_reference: Optional[str] = None
    evidence_url: Optional[str] = None
    payment_reported_at: Optional[datetime] = None
    refunded_minor: int = 0
    verified_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class DonationPaymentReportIn(BaseModel):
    # Set only when converting a pledge into an actual payment attempt
    # (donor clicks "Continue to Cash App" etc. from their pledge's status
    # page) -- reconciles onto the SAME contribution rather than creating a
    # duplicate. Omit for a plain "I've completed my payment" report.
    channel: Optional[DonationChannel] = None
    provider_reference: Optional[str] = Field(default=None, max_length=255)
    evidence_note: Optional[str] = Field(default=None, max_length=1000)


class DonationPublicContributionOut(BaseModel):
    id: str
    registry_item_id: Optional[str] = None
    access_token: str
    reference: str
    status: str
    channel: str
    amount_minor: int
    payment_reported_at: Optional[datetime] = None
    currency: str
    expected_payment_channel: Optional[str] = None
    expected_payment_date: Optional[datetime] = None
    instructions: Optional[str] = None
    checkout_url: Optional[str] = None
    recipient_email: Optional[str] = None
    recipient_phone: Optional[str] = None
    bank_name: Optional[str] = None
    account_number: Optional[str] = None
    routing_number: Optional[str] = None
    account_type: Optional[str] = None
    account_holder_name: Optional[str] = None


class DonationCampaignOut(DonationCampaignUpdate):
    id: str
    event_id: str
    public_token: str
    public_url: str
    event_name: str
    confirmed_minor: int = 0
    pending_minor: int = 0
    pledged_minor: int = 0
    refunded_minor: int = 0
    donation_count: int = 0
    pledge_count: int = 0
    needs_attention_count: int = 0
    total_potential_minor: int = 0
    recent_public: list[dict] = Field(default_factory=list)
    channel_totals: list[dict] = Field(default_factory=list)
    funds: list[dict] = Field(default_factory=list)


class DonationPublicCampaignOut(BaseModel):
    token: str
    event_name: str
    title: str
    description: Optional[str] = None
    logo_url: Optional[str] = None
    cover_image_url: Optional[str] = None
    goal_minor: int
    currency: str
    confirmed_minor: int
    pledged_minor: int
    donation_count: int = 0
    pledge_count: int = 0
    show_pledged_total: bool
    channels: list[DonationChannelConfig]
    pledge_payment_channels: list[dict] = Field(default_factory=list)
    recent_public: list[dict] = Field(default_factory=list)
    funds: list[dict] = Field(default_factory=list)


# ── Conference Center ───────────────────────────────────────────────────────

class ConferenceProfileUpdate(BaseModel):
    calls_open: bool = False
    enabled_call_types: list[Literal["speaker", "abstract", "exhibitor", "sponsor"]] = Field(default_factory=list)
    welcome_text: Optional[str] = Field(default=None, max_length=3000)
    deadline: Optional[datetime] = None

    @field_validator("deadline", mode="after")
    @classmethod
    def normalize_deadline(cls, value):
        if value is not None and value.tzinfo is not None:
            return value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

class ConferenceSubmissionCreate(BaseModel):
    kind: Literal["speaker", "abstract", "exhibitor", "sponsor"]
    name: str = Field(min_length=1, max_length=255)
    email: EmailStr
    organization: Optional[str] = Field(default=None, max_length=255)
    title: Optional[str] = Field(default=None, max_length=255)
    summary: Optional[str] = Field(default=None, max_length=12000)
    track_id: Optional[str] = None
    website_url: Optional[str] = Field(default=None, max_length=1000)
    details: dict = Field(default_factory=dict)
    consent_accepted: bool = False

class ConferenceSubmissionReview(BaseModel):
    status: Literal["submitted", "under_review", "accepted", "declined", "waitlisted"]
    review_notes: Optional[str] = Field(default=None, max_length=4000)
    promote: bool = False

class ConferenceTrackIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: Optional[str] = None
    color: Optional[str] = Field(default=None, max_length=20)
    audience: Optional[str] = Field(default=None, max_length=160)
    sort_order: int = 0
    is_active: bool = True

class ConferenceOperationIn(BaseModel):
    category: Literal["meeting", "release", "gallery", "integration"]
    title: str = Field(min_length=1, max_length=255)
    status: str = Field(default="draft", max_length=30)
    related_id: Optional[str] = None
    starts_at: Optional[datetime] = None
    data: dict = Field(default_factory=dict)

class ConferenceOperationUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    status: Optional[str] = Field(default=None, max_length=30)
    related_id: Optional[str] = None
    starts_at: Optional[datetime] = None
    data: Optional[dict] = None

class ConferenceTemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    category: str = Field(default="conference", max_length=40)
    definition: dict = Field(default_factory=dict)
