from typing import Literal
from pydantic import BaseModel, Field, HttpUrl, field_validator


class Link(BaseModel):
    label: str = Field(min_length=1, max_length=60)
    url: HttpUrl


def blank_link_is_none(value):
    """A Link whose url is blank (e.g. RSVP not yet enabled for this event)
    isn't a link at all — collapse it to None rather than fail validation."""
    if isinstance(value, dict) and not str(value.get("url") or "").strip():
        return None
    return value


class Session(BaseModel):
    featured: bool = False
    source_baseline: dict = Field(default_factory=dict)
    source_missing: bool = False
    source_id: str = Field(default="", max_length=80)
    day: str = Field(default="", max_length=40)
    date: str = Field(default="", max_length=40)
    title: str = Field(default="", max_length=160)
    display_title: str = Field(default="", max_length=120)
    display_summary: str = Field(default="", max_length=240)
    image_alt: str = Field(default="", max_length=300)
    time: str = Field(default="", max_length=80)
    venue: str = Field(default="", max_length=120)
    audience: str = Field(default="", max_length=120)
    track: str = Field(default="", max_length=80)
    speaker: str = Field(default="", max_length=160)
    # Match ExperienceStep.description: imported programme text must not be truncated.
    description: str = ""
    image_url: HttpUrl | None = None
    action_label: str = Field(default="", max_length=60)
    action_url: HttpUrl | None = None

    @field_validator("action_url", "image_url", mode="before")
    @classmethod
    def blank_url_is_none(cls, value):
        return None if value in (None, "") else value


class Speaker(BaseModel):
    source_baseline: dict = Field(default_factory=dict)
    source_missing: bool = False
    source_id: str = Field(default="", max_length=80)
    name: str = Field(default="", max_length=160)
    title: str = Field(default="", max_length=160)
    organization: str = Field(default="", max_length=160)
    bio: str = Field(default="", max_length=800)
    photo_url: HttpUrl | None = None
    session_titles: list[str] = Field(default_factory=list, max_length=12)

    @field_validator("photo_url", mode="before")
    @classmethod
    def blank_url_is_none(cls, value):
        return None if value in (None, "") else value


class Fact(BaseModel):
    label: str = Field(default="", max_length=80)
    value: str = Field(default="", max_length=300)


class FeatureSection(BaseModel):
    id: str = Field(min_length=1, max_length=60)
    kicker: str = Field(default="", max_length=80)
    title: str = Field(default="", max_length=160)
    summary: str = Field(default="", max_length=1200)
    image_url: HttpUrl | None = None

    facts: list[Fact] = Field(default_factory=list, max_length=10)
    action: Link | None = None
    enabled: bool = True

    @field_validator("image_url", mode="before")
    @classmethod
    def blank_image_url_is_none(cls, value):
        return None if value in (None, "") else value

    @field_validator("action", mode="before")
    @classmethod
    def blank_action_is_none(cls, value):
        return blank_link_is_none(value)


class FAQ(BaseModel):
    question: str = Field(default="", max_length=240)
    answer: str = Field(default="", max_length=1200)


class Exhibitor(BaseModel):
    name: str = Field(default="", max_length=160)
    category: str = Field(default="", max_length=100)
    description: str = Field(default="", max_length=300)
    logo_url: HttpUrl | None = None

    @field_validator("logo_url", mode="before")
    @classmethod
    def blank_logo_url_is_none(cls, value):
        return None if value in (None, "") else value


class Stat(BaseModel):
    value: str = Field(default="", max_length=40)
    label: str = Field(default="", max_length=80)
    detail: str = Field(default="", max_length=120)


class Track(BaseModel):
    title: str = Field(default="", max_length=100)
    description: str = Field(default="", max_length=180)
    icon: str = Field(default="✦", max_length=8)
    color: str = Field(default="", max_length=7)
    image_url: HttpUrl | None = None

    @field_validator("image_url", mode="before")
    @classmethod
    def blank_image_url_is_none(cls, value):
        return None if value in (None, "") else value

    @field_validator("color")
    @classmethod
    def valid_color(cls, value: str) -> str:
        import re
        if value and not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise ValueError("must be a six-digit hex color")
        return value


class NavigationItem(BaseModel):
    id: str = Field(min_length=1, max_length=60)
    label: str = Field(min_length=1, max_length=60)
    destination_type: Literal["section", "speakers", "venue", "rsvp", "festio_live", "festiome", "guesthub", "contact", "custom"] = "custom"
    url: str = Field(default="", max_length=1000)
    enabled: bool = True
    requested_enabled: bool | None = None

    @field_validator("url")
    @classmethod
    def valid_destination(cls, value: str) -> str:
        from urllib.parse import urlparse
        value = value.strip()
        if not value:
            return value
        if value.startswith("#") and len(value) > 1:
            return value
        parsed = urlparse(value)
        if parsed.scheme in {"http", "https"} and parsed.netloc:
            return value
        if parsed.scheme == "mailto" and "@" in parsed.path:
            return value
        raise ValueError("must be an http(s), mailto, or page-section destination")


class SiteContent(BaseModel):
    readiness_compass: bool = False
    readiness_flyer_update: bool = False
    registration_closed: bool = False
    waiting_list_open: bool = False
    hide_registration_counts: bool = False
    readiness_city: str = Field(default="Houston", max_length=120)
    industry_editorial: bool = False
    convention_editorial: bool = False
    convention_artwork_url: HttpUrl | None = None
    import_history: dict = Field(default_factory=dict)
    speakers_directory_url: HttpUrl | None = None
    schema_version: Literal[1] = 1
    publication_features_version: Literal[2] = 2
    event_name: str = Field(min_length=1, max_length=180)
    eyebrow: str = Field(default="", max_length=100)
    headline: str = Field(min_length=1, max_length=220)
    summary: str = Field(default="", max_length=1200)
    headline_highlight: str = Field(default="", max_length=100)
    intro_title: str = Field(default="", max_length=160)
    intro_summary: str = Field(default="", max_length=1200)
    intro_eyebrow: str = Field(default="", max_length=100)
    closing_title: str = Field(default="", max_length=160)
    closing_summary: str = Field(default="", max_length=400)
    venue_image_url: HttpUrl | None = None
    venue_image_alt: str = Field(default="", max_length=300)
    venue_summary: str = Field(default="", max_length=600)
    timezone: str = "UTC"
    use_event_branding: bool = False
    use_template_style: bool = True
    use_template_artwork: bool = False
    font_pairing: Literal["modern-sans", "classic-serif", "elegant-serif", "display-rounded", "bold-sans"] = "modern-sans"
    image_fit: Literal["cover", "contain"] = "cover"
    image_position: Literal["center", "top", "bottom", "left", "right"] = "center"
    image_alt: str = Field(default="", max_length=300)
    logo_alt: str = Field(default="Event logo", max_length=180)
    guesthub_url: HttpUrl | None = None
    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try: ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError): raise ValueError("Choose a valid IANA event timezone")
        return value

    start_date: str = Field(default="", max_length=60)
    end_date: str = Field(default="", max_length=60)
    venue: str = Field(default="", max_length=180)
    venue_address: str = Field(default="", max_length=300)
    venue_url: HttpUrl | None = None
    hero_image_url: HttpUrl | None = None
    feature_image_url: HttpUrl | None = None
    logo_url: HttpUrl | None = None
    primary_color: str = "#0d5c55"
    accent_color: str = "#d88945"
    primary_action: Link | None = None
    secondary_action: Link | None = None
    sessions: list[Session] = Field(default_factory=list, max_length=2000)

    @field_validator("sessions")
    @classmethod
    def limit_featured_sessions(cls, value):
        if sum(session.featured for session in value) > 6:
            raise ValueError("Choose up to 6 featured programmes for the website. The full timetable stays in GuestHub.")
        return value

    stats: list[Stat] = Field(default_factory=list, max_length=6)
    tracks: list[Track] = Field(default_factory=list, max_length=12)
    highlights: list[str] = Field(default_factory=list, max_length=12)
    visible_sections: list[str] = Field(default_factory=lambda: ["stats", "programme", "tracks", "connect"])
    heritage_message: str = Field(default="", max_length=240)
    festio_live_url: HttpUrl | None = None
    festiome_url: HttpUrl | None = None
    contact_email: str = Field(default="", max_length=180)
    brand_tagline: str = Field(default="", max_length=160)
    footer_tagline: str = Field(default="", max_length=160)
    programme_title: str = Field(default="Featured programmes", max_length=160)
    programme_summary: str = Field(default="A few highlights from the event. Open GuestHub for the full timetable.", max_length=400)
    speakers: list[Speaker] = Field(default_factory=list, max_length=80)
    speakers_confirmed: bool = True
    feature_sections: list[FeatureSection] = Field(default_factory=list, max_length=16)
    exhibitors: list[Exhibitor] = Field(default_factory=list, max_length=60)
    venue_facts: list[Fact] = Field(default_factory=list, max_length=12)
    registration_facts: list[Fact] = Field(default_factory=list, max_length=12)
    faqs: list[FAQ] = Field(default_factory=list, max_length=30)
    festio_live_title: str = Field(default="Festio Live", max_length=100)
    festio_live_description: str = Field(default="Participate in live Q&A, polls and activities.", max_length=240)
    festiome_title: str = Field(default="FestioMe", max_length=100)
    festiome_description: str = Field(default="Your personal event hub, pass and programme.", max_length=240)
    navigation_configured: bool = False
    navigation: list[NavigationItem] = Field(default_factory=list, max_length=20)

    @field_validator("venue_image_url", "venue_url", "hero_image_url", "feature_image_url", "logo_url", "festio_live_url", "festiome_url", "guesthub_url", mode="before")
    @classmethod
    def blank_optional_url_is_none(cls, value):
        return None if value in (None, "") else value

    @field_validator("primary_action", "secondary_action", mode="before")
    @classmethod
    def blank_action_is_none(cls, value):
        return blank_link_is_none(value)

    @field_validator("primary_color", "accent_color")
    @classmethod
    def valid_color(cls, value: str) -> str:
        import re
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise ValueError("must be a six-digit hex color")
        return value


class SiteUpsert(BaseModel):
    expected_revision: str | None = None
    confirm_slug_change: bool = False
    org_id: str = Field(min_length=1, max_length=64)
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=100)
    template_family: Literal[
        "community", "conference", "celebration",
        "modern-professional", "clean-elegant", "storytelling", "bold-dynamic",
        "card-friendly", "conference-programme", "split-visual", "immersive",
        "programme-showcase", "elegant-countdown",
        "premium-convention", "atrium", "orbit", "editorial", "spectrum", "horizon",
        "pathway", "atlas", "assembly", "halo", "mosaic",
        "noor-future", "mosaic-future", "orbit-future",
    ] = "community"
    content: SiteContent


class RevisionRequest(BaseModel):
    expected_revision: str | None = None


class PublishRequest(RevisionRequest):
    content: SiteContent | None = None
    published_by: str = Field(default="system", max_length=120)

