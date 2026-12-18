"""Event-scoped Junior Programme extensions of shared Guest List identities."""
import uuid
from datetime import datetime
from sqlalchemy import String, Text, Boolean, Integer, DateTime, JSON, ForeignKey, UniqueConstraint, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base


def uid():
    return str(uuid.uuid4())


class JuniorConfig(Base):
    __tablename__ = 'junior_configs'
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id', ondelete='CASCADE'), primary_key=True)
    dropoff_start_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    classrooms: Mapped[list] = mapped_column(JSON, default=list)
    staff: Mapped[dict] = mapped_column(JSON, default=dict)
    notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    volunteer_reminders_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    message_templates: Mapped[list] = mapped_column(JSON, default=list, server_default='[]')


class JuniorAudit(Base):
    __tablename__ = 'junior_audits'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id', ondelete='CASCADE'), index=True)
    actor_id: Mapped[str] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(50))
    detail: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class JuniorChild(Base):
    __tablename__ = 'junior_children'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id', ondelete='CASCADE'), index=True)
    guest_id: Mapped[str | None] = mapped_column(String(36), ForeignKey('guests.id', ondelete='SET NULL', name='fk_junior_child_guest'), nullable=True)
    name: Mapped[str] = mapped_column(String(255))
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    retired_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    retired_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    registration_profile: Mapped[dict] = mapped_column(JSON, default=dict, server_default='{}')
    age_group: Mapped[str] = mapped_column(String(80))
    classroom: Mapped[str] = mapped_column(String(100))
    location: Mapped[str] = mapped_column(String(30), default='not_arrived')
    programme_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    allergy: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    accommodation: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    screening_wristband_assigned: Mapped[bool] = mapped_column(Boolean, default=False)
    allergy_cleared: Mapped[bool] = mapped_column(Boolean, default=False)
    accommodation_cleared: Mapped[bool] = mapped_column(Boolean, default=False)
    allergy_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    accommodation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    __table_args__ = (UniqueConstraint('event_id', 'reference', name='uq_junior_reference'),UniqueConstraint('guest_id',name='uq_junior_guest_link'))


class JuniorContact(Base):
    __tablename__ = 'junior_contacts'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    child_id: Mapped[str] = mapped_column(ForeignKey('junior_children.id', ondelete='CASCADE'), index=True)
    guardian_guest_id: Mapped[str | None] = mapped_column(String(36), ForeignKey('guests.id', ondelete='SET NULL', name='fk_junior_contact_guest'), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    relationship: Mapped[str] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    sms_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    adult_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    pickup_authorized: Mapped[bool] = mapped_column(Boolean, default=False)
    notify: Mapped[bool] = mapped_column(Boolean, default=True)
    verified_by: Mapped[str] = mapped_column(String(36))


class JuniorMovement(Base):
    __tablename__ = 'junior_movements'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id', ondelete='CASCADE'), index=True)
    child_id: Mapped[str] = mapped_column(ForeignKey('junior_children.id', ondelete='CASCADE'), index=True)
    request_id: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(40))
    programme_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    wristbands: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    from_location: Mapped[str] = mapped_column(String(30))
    to_location: Mapped[str] = mapped_column(String(30))
    adult_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    relationship: Mapped[str | None] = mapped_column(String(30), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    contact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor_id: Mapped[str] = mapped_column(String(36))
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    __table_args__ = (UniqueConstraint('event_id', 'request_id', name='uq_junior_movement_request'),)


class JuniorOuting(Base):
    __tablename__ = 'junior_outings'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id', ondelete='CASCADE'), index=True)
    name: Mapped[str] = mapped_column(String(255))
    outing_date: Mapped[str] = mapped_column(String(10))
    closed: Mapped[bool] = mapped_column(Boolean, default=False)


class JuniorOutingMember(Base):
    __tablename__ = 'junior_outing_members'
    outing_id: Mapped[str] = mapped_column(ForeignKey('junior_outings.id', ondelete='CASCADE'), primary_key=True)
    child_id: Mapped[str] = mapped_column(ForeignKey('junior_children.id', ondelete='CASCADE'), primary_key=True)
    permission_verified_by: Mapped[str] = mapped_column(String(36))
    source_managed: Mapped[bool] = mapped_column(Boolean, default=False, server_default='false')
    source_authorized: Mapped[bool] = mapped_column(Boolean, default=True, server_default='true')
    source_reference: Mapped[str | None] = mapped_column(String(80), nullable=True)
    departed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    returned_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class JuniorAttentionRequest(Base):
    __tablename__ = 'junior_attention_requests'
    __table_args__ = (UniqueConstraint('event_id', 'request_id', name='uq_junior_attention_request'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id', ondelete='CASCADE'), index=True)
    child_id: Mapped[str] = mapped_column(ForeignKey('junior_children.id', ondelete='CASCADE'), index=True)
    actor_id: Mapped[str] = mapped_column(String(36))
    request_id: Mapped[str] = mapped_column(String(80))
    fingerprint: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(String(300))
    include_reason: Mapped[bool] = mapped_column(Boolean, default=False)
    body: Mapped[str] = mapped_column(Text)
    template_values: Mapped[dict] = mapped_column(JSON)
    whatsapp_template_ref: Mapped[str | None] = mapped_column(String(180), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class JuniorNotification(Base):
    __tablename__ = 'junior_notifications'
    __table_args__ = (CheckConstraint('(movement_id IS NULL) <> (attention_request_id IS NULL)', name='ck_junior_notice_source'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id', ondelete='CASCADE'), index=True)
    movement_id: Mapped[str | None] = mapped_column(ForeignKey('junior_movements.id', ondelete='CASCADE'), index=True, nullable=True)
    attention_request_id: Mapped[str | None] = mapped_column(ForeignKey('junior_attention_requests.id', ondelete='CASCADE', name='fk_junior_notice_attention'), index=True, nullable=True)
    contact_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    channel: Mapped[str] = mapped_column(String(10))
    recipient: Mapped[str | None] = mapped_column(String(255), nullable=True)
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default='queued', index=True)
    error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    provider_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ledger_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    receipt_checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class JuniorInventory(Base):
    __tablename__ = 'junior_inventory'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id', ondelete='CASCADE'), index=True)
    name: Mapped[str] = mapped_column(String(255))
    request_key: Mapped[str | None] = mapped_column(String(80), nullable=True)
    unit: Mapped[str] = mapped_column(String(40), default='items')
    category: Mapped[str] = mapped_column(String(100), default='')
    storage_location: Mapped[str] = mapped_column(String(120), default='')
    minimum_stock: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    __table_args__ = (UniqueConstraint('event_id','request_key',name='uq_junior_inventory_create'),)
    total: Mapped[int] = mapped_column(Integer)
    issued: Mapped[int] = mapped_column(Integer, default=0)
    damaged: Mapped[int] = mapped_column(Integer, default=0)
    lost: Mapped[int] = mapped_column(Integer, default=0)
    consumed: Mapped[int] = mapped_column(Integer, default=0)
    version: Mapped[int] = mapped_column(Integer, default=1)


class JuniorInventoryEntry(Base):
    __tablename__ = 'junior_inventory_entries'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    item_id: Mapped[str] = mapped_column(ForeignKey('junior_inventory.id', ondelete='CASCADE'), index=True)
    request_id: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(20))
    quantity: Mapped[int] = mapped_column(Integer)
    responsible: Mapped[str] = mapped_column(String(255))
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    source_entry_id: Mapped[str | None] = mapped_column(ForeignKey('junior_inventory_entries.id'), nullable=True, index=True)
    allocation_tracked: Mapped[bool] = mapped_column(Boolean, default=False)
    legacy_settlement: Mapped[bool] = mapped_column(Boolean, default=False)
    classroom: Mapped[str | None] = mapped_column(String(100), nullable=True)
    recipient_event_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    actor_id: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    __table_args__ = (UniqueConstraint('item_id', 'request_id', name='uq_junior_inventory_request'),)


class JuniorVolunteerShift(Base):
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime,nullable=True)
    checked_out_at: Mapped[datetime | None] = mapped_column(DateTime,nullable=True)
    __tablename__ = 'junior_volunteer_shifts'
    __table_args__ = (UniqueConstraint('event_id','request_key',name='uq_junior_shift_request'),)
    request_key: Mapped[str] = mapped_column(String(80))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id', ondelete='CASCADE'), index=True)
    event_user_id: Mapped[str] = mapped_column(ForeignKey('event_users.id', ondelete='CASCADE'), index=True)
    station: Mapped[str] = mapped_column(String(120))
    starts_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime)
    plan: Mapped[dict] = mapped_column(JSON)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_by: Mapped[str] = mapped_column(String(36))


class JuniorVolunteerNotice(Base):
    __tablename__ = 'junior_volunteer_notices'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id', ondelete='CASCADE'), index=True)
    shift_id: Mapped[str] = mapped_column(ForeignKey('junior_volunteer_shifts.id', ondelete='CASCADE'), index=True)
    generation: Mapped[int] = mapped_column(Integer)
    due_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    channel: Mapped[str] = mapped_column(String(20))
    recipient: Mapped[str | None] = mapped_column(String(255), nullable=True)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default='scheduled', index=True)
    error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    provider_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ledger_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    __table_args__ = (UniqueConstraint('shift_id','generation','due_at','channel',name='uq_junior_volunteer_notice'),)


class JuniorVolunteerProfile(Base):
    __tablename__ = 'junior_volunteer_profiles'
    event_user_id: Mapped[str] = mapped_column(ForeignKey('event_users.id',ondelete='CASCADE'),primary_key=True)
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id',ondelete='CASCADE'),index=True)
    name: Mapped[str] = mapped_column(String(255))
    staff_type: Mapped[str] = mapped_column(String(20),default='volunteer',server_default='volunteer')
    phone: Mapped[str | None] = mapped_column(String(30),nullable=True)
    messaging_permissions: Mapped[dict] = mapped_column(JSON,default=dict,server_default='{}')
    classrooms: Mapped[list] = mapped_column(JSON,default=list)
    version: Mapped[int] = mapped_column(Integer,default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime,default=datetime.utcnow)


class JuniorVolunteerMessage(Base):
    __tablename__ = 'junior_volunteer_messages'
    __table_args__ = (UniqueConstraint('event_id','request_key',name='uq_junior_team_message'),)
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=uid)
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id',ondelete='CASCADE'),index=True)
    event_user_id: Mapped[str | None] = mapped_column(ForeignKey('event_users.id',ondelete='SET NULL'),nullable=True)
    user_id: Mapped[str] = mapped_column(String(36))
    request_key: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(30))
    recipient: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30),default='queued',index=True)
    error: Mapped[str | None] = mapped_column(String(255),nullable=True)
    provider_id: Mapped[str | None] = mapped_column(String(255),nullable=True)
    ledger_id: Mapped[str | None] = mapped_column(String(36),nullable=True)
    created_by: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime,default=datetime.utcnow)
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime,nullable=True)


class JuniorVolunteerHandover(Base):
    __tablename__ = 'junior_volunteer_handovers'
    __table_args__ = (UniqueConstraint('event_id','request_key',name='uq_junior_handover_request'),)
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=uid)
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id',ondelete='CASCADE'),index=True)
    request_key: Mapped[str] = mapped_column(String(80))
    from_shift_id: Mapped[str | None] = mapped_column(ForeignKey('junior_volunteer_shifts.id',ondelete='SET NULL'),nullable=True)
    to_shift_id: Mapped[str | None] = mapped_column(ForeignKey('junior_volunteer_shifts.id',ondelete='SET NULL'),nullable=True)
    from_user_id: Mapped[str] = mapped_column(String(36))
    to_user_id: Mapped[str] = mapped_column(String(36))
    from_name: Mapped[str] = mapped_column(String(255))
    to_name: Mapped[str] = mapped_column(String(255))
    from_version: Mapped[int] = mapped_column(Integer)
    to_version: Mapped[int] = mapped_column(Integer)
    classroom: Mapped[str | None] = mapped_column(String(100),nullable=True)
    status: Mapped[str] = mapped_column(String(30),default='pending',index=True)
    version: Mapped[int] = mapped_column(Integer,default=1)
    headcount: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSON)
    accepted_snapshot: Mapped[dict | None] = mapped_column(JSON,nullable=True)
    notes: Mapped[str | None] = mapped_column(Text,nullable=True)
    offered_by: Mapped[str] = mapped_column(String(36))
    accepted_by: Mapped[str | None] = mapped_column(String(36),nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime,default=datetime.utcnow)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime,nullable=True)


class JuniorMessageDelivery(Base):
    __tablename__ = 'junior_message_deliveries'
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=uid)
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id',ondelete='CASCADE'),index=True)
    operation_id: Mapped[str] = mapped_column(String(36),index=True)
    audience: Mapped[str] = mapped_column(String(20))
    channel: Mapped[str] = mapped_column(String(20))
    recipient: Mapped[str] = mapped_column(String(255))
    recipient_name: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    context: Mapped[dict] = mapped_column(JSON)
    actor_id: Mapped[str] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(30),default='queued',index=True)
    error: Mapped[str | None] = mapped_column(String(255),nullable=True)
    provider_id: Mapped[str | None] = mapped_column(String(255),nullable=True)
    ledger_id: Mapped[str | None] = mapped_column(String(36),nullable=True)
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime,nullable=True)
    receipt_checked_at: Mapped[datetime | None] = mapped_column(DateTime,nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime,default=datetime.utcnow)


class JuniorScheduleState(Base):
    """Private, reusable staff schedule connection and reconciliation state."""
    __tablename__ = 'junior_schedule_state'
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id', ondelete='CASCADE'), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class JuniorParticipantSource(Base):
    """Private participant source snapshots; background checks never apply them."""
    __tablename__ = 'junior_participant_sources'
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id', ondelete='CASCADE'), primary_key=True)
    url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    sheet_name: Mapped[str] = mapped_column(String(100), default='Participant list')
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    snapshot: Mapped[list] = mapped_column(JSON, default=list)
    baseline: Mapped[dict] = mapped_column(JSON, default=dict)
    review_preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_applied_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_request_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    last_request_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class JuniorOutingSource(Base):
    """Private outing payment source. Refreshes prepare reviews, never movements."""
    __tablename__ = 'junior_outing_sources'
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id', ondelete='CASCADE'), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class JuniorTeamSource(Base):
    """Independent staff source. It never owns access, groups or classrooms."""
    __tablename__ = 'junior_team_sources'
    event_id: Mapped[str] = mapped_column(ForeignKey('events.id', ondelete='CASCADE'), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
