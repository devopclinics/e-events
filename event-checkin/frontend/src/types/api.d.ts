// GENERATED FILE — do not hand-edit.
// Source: docs/api-contract/openapi.json (backend OpenAPI document).
// Regenerate: node scripts/generate-api-types.mjs
// Drift check (CI): ./scripts/check-api-contract-drift.sh
//
// Covers every named request/response schema FastAPI generates from the
// Pydantic models in backend/app/schemas.py. Pull one into a plain .js/.jsx
// file with a JSDoc annotation — no build step, no runtime import (a .d.ts
// has no JS output; editors resolve the type-only import statically):
//   /** @type {import('../types/api').GuestOut[]} */
//   const guests = await api.listGuests(eventId)

export interface AcceptIn {
  counts_confirmed: boolean
  headcount: number
  open_movements_reviewed: boolean
  snapshot_token: string
  version: number
}

export interface AccessGrantRequest {
  email: string
  reason?: (string) | null
}

export interface AccessIn {
  event_user_ids: (string)[]
  expected_versions: Record<string, number>
  notify_email?: boolean
  permissions?: ('checkin' | 'children' | 'support' | 'outings' | 'inventory' | 'messages' | 'volunteers' | 'reconcile' | 'attention')[]
  request_id: string
  role: 'admin' | 'volunteer'
}

export interface AccountMemberOut {
  email: string
  is_active: boolean
  is_platform_superadmin: boolean
  name: string
  role: string
  user_id: string
}

export interface AccountOrgOut {
  created_at: string
  event_count: number
  id: string
  is_active: boolean
  members?: (AccountMemberOut)[]
  name: string
  redesign_cohort?: string
  slug: string
}

export interface ActionIn {
  accommodation?: (boolean) | null
  action: 'convention_checkin' | 'dropoff' | 'screening' | 'assign_wristband' | 'clear_allergy' | 'clear_accommodation' | 'classroom' | 'clinic' | 'other' | 'return' | 'outing_depart' | 'outing_return' | 'release'
  adult_name?: (string) | null
  adult_verified?: boolean
  allergy?: (boolean) | null
  contact_id?: (string) | null
  identity_checked?: boolean
  notes?: (string) | null
  outing_id?: (string) | null
  phone?: (string) | null
  programme_date?: (string) | null
  relationship?: ('parent' | 'chaperone' | 'adult_sibling') | null
  request_id: string
  screening_wristband_assigned?: boolean
  session_id?: (string) | null
  version: number
  wristband_assigned?: boolean
}

export interface ActiveToggle {
  active: boolean
}

export interface AddonOverrides {
  overrides?: Record<string, boolean>
}

export interface AffiliateStoreIn {
  active?: boolean
  domain: string
  label: string
  param_key: string
  param_value: string
  sort_order?: number
}

export interface AffiliateStoreOut {
  active: boolean
  domain: string
  id: string
  label: string
  param_key: string
  param_value: string
  sort_order: number
}

export interface AnnouncementRequest {
  body: string
  escalation_channels?: ('email' | 'sms' | 'mms' | 'whatsapp')[]
  escalation_media_url?: (string) | null
  kind?: string
  title: string
  urgent?: boolean
}

export interface Answers {
  dress?: string
  programme?: string
  registration?: string
  time?: string
  venue?: string
}

export interface ApiKeyCreate {
  name: string
  scope?: 'read_only' | 'read_write'
}

export interface ApiKeyCreated {
  created_at: string
  id: string
  key: string
  key_prefix: string
  last_used_at?: (string) | null
  name: string
  revoked_at?: (string) | null
  scope: string
}

export interface ApiKeyOut {
  created_at: string
  id: string
  key_prefix: string
  last_used_at?: (string) | null
  name: string
  revoked_at?: (string) | null
  scope: string
}

export interface app__routers__junior_broadcasts__Send {
  acknowledge_skips?: boolean
  audience: 'parent' | 'volunteer'
  body: string
  channels: ('email' | 'sms' | 'whatsapp')[]
  confirmed?: boolean
  preview_token: string
  recipient_ids?: (string)[]
  request_id: string
  scope?: 'selected' | 'all'
  subject: string
  whatsapp_template_ref?: (string) | null
  whatsapp_values?: Record<string, string>
}

export interface app__routers__meetings__Reply {
  response: 'accepted' | 'maybe' | 'declined'
}

export interface app__routers__quick_invites__Reply {
  email?: (string) | null
  message?: string
  name: string
  party_size?: number
  reply_token?: (string) | null
  request_id: string
  response: 'going' | 'maybe' | 'declined'
}

export interface app__routers__support_web_chat__Send {
  body: string
  request_id: string
}

export interface ApprovedWhatsAppTemplateOut {
  body: string
  category: string
  name: string
  ref: string
  variables: (string)[]
}

export interface ArchiveRequest {
  archived: boolean
  revision: number
}

export interface AssignIn {
  classrooms?: (string)[]
  event_user_ids: (string)[]
  expected_versions?: Record<string, number>
  notify_email?: boolean
  request_id: string
  role?: ('admin' | 'volunteer' | 'scanner' | 'intake' | 'support' | 'inventory' | 'supervisor') | null
}

export interface AssignmentIn {
  can_checkin?: boolean
  can_manage_meals?: boolean
  can_scan_zone?: boolean
  ends_at?: (string) | null
  id?: (string) | null
  is_lead?: boolean
  starts_at?: (string) | null
  table_id?: (string) | null
  zone_id?: (string) | null
}

export interface AssignmentRequest {
  due_at?: (string) | null
  org_id?: (string) | null
  user_ids: (string)[]
}

export interface AssignmentUpdate {
  assignments?: (AssignmentIn)[]
  if_unmodified_since?: (string) | null
  scoped?: boolean
}

export interface AssignUserRequest {
  user_id: string
}

export interface AssistedMenuIn {
  clear_categories?: (string)[]
  combo?: Record<string, string>
  guest_agreed?: boolean
  multi?: Record<string, (string)[]>
  single?: Record<string, string>
}

export interface AttendeeInput {
  channels?: ('email' | 'sms' | 'whatsapp')[]
  email?: (string) | null
  name: string
  phone?: (string) | null
  sms_consent?: boolean
  whatsapp_consent?: boolean
}

export interface AttentionIn {
  channels?: ('email' | 'sms' | 'whatsapp')[]
  confirmed?: boolean
  contact_ids: (string)[]
  custom_message?: (string) | null
  include_reason?: boolean
  message_subject?: (string) | null
  note?: (string) | null
  reason_key?: 'general' | 'diaper' | 'comfort' | 'clothing' | 'other'
  request_id: string
  whatsapp_template_ref?: (string) | null
}

export interface Authority {
  active?: boolean
  guest_id: string
  relationship: 'parent' | 'legal_guardian'
  signer_guest_id: string
  verified: boolean
}

export interface Batch {
  request_key: string
  rows: (Row)[]
}

export interface BatchIn {
  notify_email?: boolean
  request_id: string
  rows: (PersonIn)[]
}

export interface Body_email_proposal_api_events_proposals_email_post {
  confirmed?: boolean
  event_id?: (string) | null
  file: string
  message?: string
  recipient: string
  request_id: string
  subject: string
}

export interface Body_import_contacts_csv_api_organizations_me_contact_lists__list_id__contacts_csv_post {
  file: string
}

export interface Body_issue_api_organization_invoices__invoice_id__issue_post {
  file: string
  version: number
}

export interface Body_upload_asset_api_events__event_id__design_assets_post {
  file: string
}

export interface Body_upload_attachment_api_platform_support_whatsapp_conversations__ident__attachments_post {
  file: string
}

export interface Body_upload_calendar_logo_api_organizations_me_calendars__calendar_id__upload_logo_post {
  file: string
}

export interface Body_upload_certificate_asset_api_events__event_id__certificate_assets_post {
  file: string
}

export interface Body_upload_cover_image_api_events__event_id__upload_cover_post {
  file: string
}

export interface Body_upload_floor_bg_api_events__event_id__floor_plan_bg_post {
  file: string
}

export interface Body_upload_gallery_image_api_events__event_id__conference_center_gallery_upload_post {
  file: string
}

export interface Body_upload_guests_api_events__event_id__guests_upload_post {
  file: string
  mapping?: string
}

export interface Body_upload_logo_api_events__event_id__upload_logo_post {
  file: string
}

export interface Body_upload_material_api_events__event_id__presenter_materials_upload_post {
  availability?: string
  file: string
  kind?: string
  session_step_id?: string
  title?: string
  visibility?: string
}

export interface Body_upload_media_api_events__event_id__media_library_post {
  file: string
}

export interface Body_upload_partner_logo_api_events__event_id__partners_upload_logo_post {
  file: string
}

export interface Body_upload_speaker_photo_api_events__event_id__speakers_upload_photo_post {
  file: string
}

export interface Body_upload_task_attachment_api_events__event_id__tasks__task_id__attachments_post {
  file: string
}

export interface Body_upload_website_asset_api_events__event_id__website_assets_post {
  file: string
}

export interface BroadcastExtraRecipient {
  email?: (string) | null
  name: string
  phone?: (string) | null
}

export interface BroadcastRequest {
  channels?: ('email' | 'sms' | 'whatsapp' | 'mms')[]
  experience_step_id?: (string) | null
  extra_recipients?: (BroadcastExtraRecipient)[]
  guest_ids?: (string)[]
  message: string
  message_type?: 'general' | 'thank_you' | 'feedback' | 'experience_stage'
  mms_media_url?: (string) | null
  subject?: (string) | null
  target?: 'all' | 'admitted' | 'not_admitted' | 'confirmed' | 'declined' | 'no_reply' | 'feedback_nonresponders' | 'none'
  whatsapp_template_ref?: (string) | null
  whatsapp_template_vars?: (Record<string, string>) | null
}

export interface BroadcastResult {
  broadcast_log_id?: (string) | null
  queued: number
  skipped_no_consent: number
  skipped_no_contact: number
  skipped_no_credits?: number
}

export interface BulkAssignGroupRequest {
  guest_ids: (string)[]
  table_group_id?: (string) | null
}

export interface BulkAssignHouseholdRequest {
  guest_ids: (string)[]
  household_id?: (string) | null
}

export interface BulkShiftIn {
  channels: ('email' | 'sms' | 'whatsapp' | 'mms')[]
  classroom?: (string) | null
  consents?: ('email' | 'sms' | 'whatsapp' | 'mms')[]
  enabled?: boolean
  ends_at: string
  event_user_id?: string
  event_user_ids: (string)[]
  exact_times?: (string)[]
  media_url?: (string) | null
  minutes_before?: (number)[]
  notify_email?: boolean
  phone?: (string) | null
  repeat_every_minutes?: (number) | null
  repeat_from_minutes?: number
  request_id: string
  starts_at: string
  station: string
  version?: (number) | null
  whatsapp_template_ref?: (string) | null
  whatsapp_template_vars?: Record<string, string>
}

export interface CalendarContactListsUpdate {
  contact_list_ids?: (string)[]
}

export interface CalendarCreate {
  description?: (string) | null
  hide_past_events?: boolean
  title: string
  visibility?: 'public' | 'private'
}

export interface CalendarEventReorder {
  event_ids: (string)[]
}

export interface CalendarOut {
  contact_list_ids?: (string)[]
  created_at: string
  description?: (string) | null
  event_click_counts?: Record<string, number>
  event_ids?: (string)[]
  hide_past_events: boolean
  id: string
  logo_url?: (string) | null
  logo_width?: (number) | null
  share_token?: (string) | null
  title: string
  updated_at: string
  view_count?: number
  visibility: string
}

export interface CalendarUpdate {
  description?: (string) | null
  hide_past_events?: (boolean) | null
  logo_width?: (number) | null
  title?: (string) | null
  visibility?: ('public' | 'private') | null
}

export interface CancelIn {
  reason: string
  version: number
}

export interface CheckIn {
  physically_present: boolean
  version: number
}

export interface CheckoutOut {
  provider: string
  url: string
}

export interface CheckoutRequest {
  event_id: string
  tier: string
}

export interface ChildIn {
  age_group?: string
  classroom?: string
  confirm_junior?: boolean
  confirm_same_name?: boolean
  guardian?: (ContactIn) | null
  guest_id?: (string) | null
  name: string
  reference?: (string) | null
}

export interface ClassroomIn {
  classrooms: (string)[]
  expected_classrooms: (string)[]
}

export interface ConferenceOperationIn {
  category: 'meeting' | 'release' | 'gallery' | 'integration'
  data?: Record<string, unknown>
  related_id?: (string) | null
  starts_at?: (string) | null
  status?: string
  title: string
}

export interface ConferenceOperationUpdate {
  data?: (Record<string, unknown>) | null
  related_id?: (string) | null
  starts_at?: (string) | null
  status?: (string) | null
  title?: (string) | null
}

export interface ConferenceProfileUpdate {
  calls_open?: boolean
  deadline?: (string) | null
  enabled_call_types?: ('speaker' | 'abstract' | 'exhibitor' | 'sponsor')[]
  welcome_text?: (string) | null
}

export interface ConferenceSubmissionCreate {
  consent_accepted?: boolean
  details?: Record<string, unknown>
  email: string
  kind: 'speaker' | 'abstract' | 'exhibitor' | 'sponsor'
  name: string
  organization?: (string) | null
  summary?: (string) | null
  title?: (string) | null
  track_id?: (string) | null
  website_url?: (string) | null
}

export interface ConferenceSubmissionReview {
  promote?: boolean
  review_notes?: (string) | null
  status: 'submitted' | 'under_review' | 'accepted' | 'declined' | 'waitlisted'
}

export interface ConferenceTemplateIn {
  category?: string
  definition?: Record<string, unknown>
  name: string
}

export interface ConferenceTrackIn {
  audience?: (string) | null
  color?: (string) | null
  description?: (string) | null
  is_active?: boolean
  name: string
  sort_order?: number
}

export interface ConfigIn {
  classrooms?: (string)[]
  dropoff_start_date?: (string) | null
  enabled: boolean
  notifications_enabled?: boolean
  staff?: Record<string, 'admin' | 'volunteer' | 'scanner' | 'intake' | 'support' | 'inventory' | 'supervisor' | Grant>
}

export interface Consent {
  channels: ('sms' | 'whatsapp')[]
  confirmed_permission?: boolean
  phones: Record<string, string>
  request_id: string
}

export interface ConsentFormOut {
  body: string
  created_at: string
  created_by?: (string) | null
  event_id: string
  id: string
  is_active: boolean
  require_signature: boolean
  title: string
  updated_at: string
  version: number
}

export interface ConsentFormUpsert {
  body: string
  require_signature?: boolean
  title?: string
}

export interface ConsentReceivedOut {
  automation_id?: (string) | null
  automation_name?: (string) | null
  completed_at?: (string) | null
  email?: (string) | null
  first_name: string
  guest_id: string
  last_name: string
  match_method?: (string) | null
  override_reason?: (string) | null
  phone?: (string) | null
  signed_at?: (string) | null
  signer_name?: (string) | null
  source?: (string) | null
  source_label: string
  status: string
}

export interface ConsentSignatureCreate {
  signature_text: string
  signer_name: string
}

export interface ConsentSignatureOut {
  created_at: string
  event_id: string
  form_id: string
  guest_id: string
  id: string
  sent_copy_at?: (string) | null
  signature_text: string
  signed_at: string
  signer_name: string
}

export interface ContactCreate {
  email: string
  first_name: string
  last_name?: (string) | null
}

export interface ContactIn {
  adult_verified?: boolean
  email?: (string) | null
  guardian_guest_id?: (string) | null
  guardian_updated_at?: (string) | null
  name: string
  notify?: boolean
  phone?: (string) | null
  pickup_authorized?: boolean
  relationship: 'parent' | 'chaperone' | 'adult_sibling'
  sms_consent?: boolean
}

export interface ContactListCreate {
  name: string
}

export interface ContactListOut {
  contact_count?: number
  created_at: string
  id: string
  name: string
}

export interface ContactOut {
  created_at: string
  email: string
  first_name: string
  id: string
  last_name?: (string) | null
}

export interface ContactPaste {
  text: string
}

export interface ContactUpdateIn {
  adult_verified?: boolean
  email?: (string) | null
  guardian_guest_id?: (string) | null
  guardian_updated_at?: (string) | null
  name: string
  notify?: boolean
  phone?: (string) | null
  pickup_authorized?: boolean
  relationship: 'parent' | 'chaperone' | 'adult_sibling'
  sms_consent?: boolean
  version: number
}

export interface CorrectionIn {
  age_group?: (string) | null
  classroom?: string
  name: string
  reason: string
  version: number
}

export interface CreditRateUpsert {
  credits_per_unit: number
}

export interface CurrencyRequest {
  currency: 'USD' | 'NGN'
  event_id: string
}

export interface DailyAttendanceResult {
  attendance_date?: (string) | null
  guest?: (GuestOut) | null
  message: string
  recorded_at?: (string) | null
  status: string
}

export interface DashboardBreakdown {
  admitted?: number
  capacity?: (number) | null
  name: string
  pending?: number
  total?: number
}

export interface DashboardChannelDelivery {
  channel: string
  delivered?: number
  failed?: number
  sent?: number
}

export interface DashboardContactStats {
  both_available?: number
  email_available?: number
  invite_failed?: number
  invite_sent?: number
  no_contact?: number
  phone_available?: number
  responses_received?: number
}

export interface DashboardCredits {
  balance?: number
  spent?: number
}

export interface DashboardEmailDelivery {
  bounced?: number
  clicked?: number
  complained?: number
  delayed?: number
  delivered?: number
  failed?: number
  opened?: number
  sent?: number
  suppressed?: number
  tracked?: number
  unknown?: number
}

export interface DashboardInviteDelivery {
  failed?: number
  sent?: number
  unsent?: number
}

export interface DashboardStats {
  admitted: number
  admitted_guests: (GuestOut)[]
  arrival_timeline?: (DashboardTimelinePoint)[]
  catering_served?: (number) | null
  catering_total?: (number) | null
  checked_out?: number
  checkout_enabled?: boolean
  contact_stats?: DashboardContactStats
  credits?: DashboardCredits
  email_delivery?: DashboardEmailDelivery
  invite_delivery?: DashboardInviteDelivery
  message_delivery?: (DashboardChannelDelivery)[]
  pending: number
  pending_guests?: (GuestOut)[]
  rsvp_confirmed?: number
  rsvp_declined?: number
  rsvp_invited?: number
  rsvp_pending?: number
  table_groups?: (DashboardBreakdown)[]
  tables?: (TableReport)[]
  ticket_types?: (DashboardBreakdown)[]
  total: number
  vip_admitted?: number
  vip_total?: number
  walk_in?: number
  zones?: (ZoneOccupancy)[]
}

export interface DashboardTimelinePoint {
  count: number
  label: string
}

export interface Definition {
  audience_kind?: 'everyone' | 'adults' | 'juniors'
  body: string
  conditions?: Record<string, unknown>
  kind?: 'consent' | 'information'
  questions?: (Question)[]
  required?: boolean
  signer_policy?: 'adult_or_guardian' | 'guardian'
  step_id?: (string) | null
  timing?: 'before_arrival' | 'after_admission'
  title: string
  zone_id?: (string) | null
}

export interface DemoRequestCreate {
  consent_email?: (boolean) | null
  consent_sms?: (boolean) | null
  consent_whatsapp?: (boolean) | null
  contact_name: string
  email: string
  event_name?: (string) | null
  guest_count?: (number) | null
  message?: (string) | null
  organization?: (string) | null
  phone?: (string) | null
  preferred_time: string
  timezone?: (string) | null
}

export interface DemoRequestOut {
  message: string
  ok?: boolean
  request_id: string
  status?: string
}

export interface DonationAuditEntryOut {
  actor_name?: (string) | null
  amount_minor: number
  channel: string
  contribution_id: string
  created_at: string
  currency: string
  donor_name?: (string) | null
  from_status?: (string) | null
  id: string
  note?: (string) | null
  reference: string
  to_status: string
}

export interface DonationBulkVerifyIn {
  contribution_ids: (string)[]
  note?: (string) | null
}

export interface DonationBulkVerifyResult {
  confirmed?: (string)[]
  failed?: (Record<string, unknown>)[]
}

export interface DonationCampaignOut {
  celebrate_milestones?: boolean
  channel_totals?: (Record<string, unknown>)[]
  channels?: (DonationChannelConfig)[]
  confirmed_minor?: number
  currency?: string
  description?: (string) | null
  donation_count?: number
  enabled?: boolean
  event_id: string
  event_name: string
  funds?: (Record<string, unknown>)[]
  goal_minor?: number
  id: string
  milestones_minor?: (number)[]
  needs_attention_count?: number
  pending_minor?: number
  pledge_count?: number
  pledged_minor?: number
  public_token: string
  public_total_mode?: 'confirmed_only' | 'confirmed_and_pledged_separate'
  public_url: string
  recent_public?: (Record<string, unknown>)[]
  refunded_minor?: number
  show_donor_amounts?: boolean
  show_donor_names?: boolean
  show_pledged_total?: boolean
  title?: string
  total_potential_minor?: number
}

export interface DonationCampaignUpdate {
  celebrate_milestones?: boolean
  channels?: (DonationChannelConfig)[]
  currency?: string
  description?: (string) | null
  enabled?: boolean
  goal_minor?: number
  milestones_minor?: (number)[]
  public_total_mode?: 'confirmed_only' | 'confirmed_and_pledged_separate'
  show_donor_amounts?: boolean
  show_donor_names?: boolean
  show_pledged_total?: boolean
  title?: string
}

export interface DonationChannelConfig {
  account_holder_name?: (string) | null
  account_number?: (string) | null
  account_type?: (string) | null
  bank_name?: (string) | null
  checkout_url?: (string) | null
  enabled?: boolean
  label: string
  public_instructions?: (string) | null
  recipient_email?: (string) | null
  recipient_phone?: (string) | null
  routing_number?: (string) | null
  type: 'festio_pay' | 'cash_app' | 'zelle' | 'paypal' | 'bank_transfer' | 'offline' | 'pledge'
}

export interface DonationContributionCreate {
  amount_minor: number
  anonymous_publicly?: boolean
  channel: 'festio_pay' | 'cash_app' | 'zelle' | 'paypal' | 'bank_transfer' | 'offline' | 'pledge'
  contact_consent?: boolean
  donor_email?: (string) | null
  donor_name?: (string) | null
  donor_phone?: (string) | null
  expected_payment_channel?: ('festio_pay' | 'cash_app' | 'zelle' | 'paypal' | 'bank_transfer' | 'offline' | 'pledge') | null
  expected_payment_date?: (string) | null
  hide_amount_publicly?: boolean
  message?: (string) | null
  provider_reference?: (string) | null
  registry_item_id?: (string) | null
}

export interface DonationContributionOut {
  amount_minor: number
  anonymous_publicly: boolean
  channel: string
  contact_consent?: boolean
  created_at: string
  currency: string
  donor_email?: (string) | null
  donor_name?: (string) | null
  donor_phone?: (string) | null
  evidence_url?: (string) | null
  expected_payment_channel?: (string) | null
  expected_payment_date?: (string) | null
  hide_amount_publicly: boolean
  id: string
  message?: (string) | null
  payment_reported_at?: (string) | null
  provider_reference?: (string) | null
  reference: string
  refunded_minor?: number
  registry_item_id?: (string) | null
  reported_amount_minor?: (number) | null
  source?: (string) | null
  status: string
  updated_at: string
  verified_at?: (string) | null
}

export interface DonationDiscrepancyIn {
  note?: (string) | null
  reported_amount_minor: number
}

export interface DonationOfflineCreate {
  amount_minor: number
  anonymous_publicly?: boolean
  channel: 'festio_pay' | 'cash_app' | 'zelle' | 'paypal' | 'bank_transfer' | 'offline' | 'pledge'
  contact_consent?: boolean
  donor_email?: (string) | null
  donor_name?: (string) | null
  donor_phone?: (string) | null
  expected_payment_channel?: ('festio_pay' | 'cash_app' | 'zelle' | 'paypal' | 'bank_transfer' | 'offline' | 'pledge') | null
  expected_payment_date?: (string) | null
  hide_amount_publicly?: boolean
  message?: (string) | null
  provider_reference?: (string) | null
  registry_item_id?: (string) | null
  source?: (string) | null
  status?: 'pending_verification' | 'confirmed' | 'pledged'
}

export interface DonationPaymentReportIn {
  channel?: ('festio_pay' | 'cash_app' | 'zelle' | 'paypal' | 'bank_transfer' | 'offline' | 'pledge') | null
  evidence_note?: (string) | null
  provider_reference?: (string) | null
}

export interface DonationPublicCampaignOut {
  channels: (DonationChannelConfig)[]
  confirmed_minor: number
  cover_image_url?: (string) | null
  currency: string
  description?: (string) | null
  donation_count?: number
  event_name: string
  funds?: (Record<string, unknown>)[]
  goal_minor: number
  logo_url?: (string) | null
  pledge_count?: number
  pledge_payment_channels?: (Record<string, unknown>)[]
  pledged_minor: number
  recent_public?: (Record<string, unknown>)[]
  show_pledged_total: boolean
  title: string
  token: string
}

export interface DonationPublicContributionOut {
  access_token: string
  account_holder_name?: (string) | null
  account_number?: (string) | null
  account_type?: (string) | null
  amount_minor: number
  bank_name?: (string) | null
  channel: string
  checkout_url?: (string) | null
  currency: string
  expected_payment_channel?: (string) | null
  expected_payment_date?: (string) | null
  id: string
  instructions?: (string) | null
  payment_reported_at?: (string) | null
  recipient_email?: (string) | null
  recipient_phone?: (string) | null
  reference: string
  registry_item_id?: (string) | null
  routing_number?: (string) | null
  status: string
}

export interface DonationTransitionIn {
  note?: (string) | null
  provider_reference?: (string) | null
  reported_amount_minor?: (number) | null
}

export interface Draft {
  audience: 'parent' | 'volunteer'
  body: string
  channels: ('email' | 'sms' | 'whatsapp')[]
  recipient_ids?: (string)[]
  scope?: 'selected' | 'all'
  subject: string
  whatsapp_template_ref?: (string) | null
  whatsapp_values?: Record<string, string>
}

export interface DueDateRequest {
  due_at?: (string) | null
}

export interface Edit {
  agenda?: string
  attendees: (AttendeeInput)[]
  end: string
  end_fold?: (0 | 1) | null
  invitation_style?: 'aurora' | 'cobalt' | 'terracotta'
  location?: string
  location_type?: 'online' | 'physical'
  nudge_hours_before?: 0 | 24 | 48
  reminder_minutes?: (10 | 30 | 60 | 1440)[]
  revision: number
  shared_with_org_admins?: boolean
  start: string
  start_fold?: (0 | 1) | null
  timezone: string
  title: string
  video_url?: string
  whatsapp_template_id?: (string) | null
}

export interface EmailContact {
  email: string
  name?: string
}

export interface EventBrief {
  checkout_enabled?: boolean
  couples_name: string
  event_date: string
  experience_enabled?: boolean
  external_website_url?: (string) | null
  festiome_addon_enabled?: boolean
  festiome_enabled?: boolean
  guest_hub_layout?: (string) | null
  live_program_enabled?: boolean
  menu_enabled?: boolean
  name: string
  notify_consent_prompt_enabled?: boolean
  notify_sms?: boolean
  notify_whatsapp?: boolean
  partner_pairing_enabled?: boolean
  registry_enabled?: boolean
  registry_message?: (string) | null
  registry_token?: (string) | null
  rsvp_landing_layout?: ('current' | 'welcome') | null
  seat_term?: (string) | null
  seating_enabled?: boolean
  seating_term?: (string) | null
  status: string
  timezone?: (string) | null
  venue_address?: (string) | null
  venue_name?: (string) | null
}

export interface EventCodeUpdate {
  event_code: string
}

export interface EventControls {
  blocked_comm_features?: ('guest_hub' | 'guest_chat' | 'host_messages' | 'announcements' | 'festiome')[]
  blocked_messaging_channels?: ('email' | 'sms' | 'whatsapp' | 'mms')[]
}

export interface EventCreate {
  admission_note?: (string) | null
  attendance_mode?: 'rsvp' | 'ticketed' | 'hybrid' | 'private'
  checkin_base_url: string
  couples_name?: (string) | null
  description?: (string) | null
  event_date: string
  event_end_date?: (string) | null
  event_type?: (string) | null
  external_website_url?: (string) | null
  hotel_address?: (string) | null
  hotel_name?: (string) | null
  is_test?: boolean
  name: string
  notify_sms?: (boolean) | null
  notify_whatsapp?: (boolean) | null
  rsvp_capacity?: (number) | null
  setup_preferences?: (Record<string, unknown>) | null
  timezone: string
  venue_address?: (string) | null
  venue_name?: (string) | null
}

export interface EventDuplicateIn {
  event_date: string
  event_end_date?: (string) | null
  name?: (string) | null
}

export interface EventLookup {
  event_ids: (string)[]
}

export interface EventMemberOut {
  access_level?: string
  assigned_at: string
  can_manage_guests?: boolean
  can_manage_menu?: boolean
  can_manage_planner_budget?: boolean
  can_manage_planner_documents?: boolean
  can_manage_planner_runsheet?: boolean
  can_manage_planner_tasks?: boolean
  can_manage_planner_vendors?: boolean
  can_reassign_seats: boolean
  can_view_dashboard?: boolean
  can_view_guests?: boolean
  can_view_planner?: boolean
  event_role?: string
  feature_permissions?: (Record<string, string>) | null
  id: string
  section_group_ids?: (string)[]
  updated_at?: (string) | null
  user: UserOut
}

export interface EventOut {
  admission_note?: (string) | null
  attendance_mode?: string
  blocked_comm_features?: ((string)[]) | null
  blocked_messaging_channels?: ((string)[]) | null
  cancelled?: boolean
  channel_policy?: (Record<string, unknown>) | null
  checkin_base_url: string
  checkout_enabled?: boolean
  couples_name: string
  created_at: string
  credit_scope?: string
  daily_checkin_enabled?: boolean
  default_guest_table_group_id?: (string) | null
  description: (string) | null
  enforce_table_groups?: boolean
  engagement_enabled?: boolean
  event_code?: (string) | null
  event_date: string
  event_end_date?: (string) | null
  event_time_tbd?: boolean
  event_type?: (string) | null
  experience_enabled?: boolean
  external_website_url?: (string) | null
  festiome_addon_enabled?: boolean
  festiome_enabled?: boolean
  festiome_id?: (string) | null
  festiome_last_error?: (string) | null
  festiome_last_sync_at?: (string) | null
  festiome_open_url?: (string) | null
  guardian_authorizations?: (Record<string, unknown>) | null
  guardian_designation_scope?: string
  guest_cap?: (number) | null
  guest_hub_layout?: (string) | null
  hotel_address?: (string) | null
  hotel_name?: (string) | null
  id: string
  invite_add_to_calendar_enabled?: boolean
  invite_capacity_bar_enabled?: boolean
  invite_countdown_enabled?: boolean
  invite_cover_image?: (string) | null
  invite_message?: (string) | null
  invite_mode?: string
  invite_share_enabled?: boolean
  invite_theme?: string
  is_paid?: boolean
  is_test?: (boolean) | null
  junior_guardian_handoff_enabled?: boolean
  junior_program_enabled?: boolean
  live_program_enabled?: boolean
  logistics_enabled?: boolean
  logo_url?: (string) | null
  manual_checkin_enabled?: boolean
  menu_enabled: boolean
  menu_selection_timing?: string
  message_credits?: number
  my_access_level?: string
  my_access_role?: string
  my_can_manage_event?: boolean
  my_can_manage_guests?: boolean
  my_can_view_guests?: boolean
  my_feature_permissions?: (Record<string, string>) | null
  my_redesign_accessible?: boolean
  my_redesign_cohort?: string
  name: string
  notify_consent_prompt_enabled?: boolean
  notify_email?: boolean
  notify_mms?: boolean
  notify_rsvp_responses?: boolean
  notify_sms?: boolean
  notify_whatsapp?: boolean
  paid_channels?: boolean
  partner_enabled?: boolean
  partner_pairing_enabled?: boolean
  plan_tier?: string
  planner_enabled?: boolean
  post_event_thankyou_audience?: string
  post_event_thankyou_delay_hours?: number
  post_event_thankyou_enabled?: boolean
  post_event_thankyou_sent_at?: (string) | null
  purchased_addons?: ((string)[]) | null
  registry_enabled?: boolean
  reminders_enabled?: boolean
  rsvp_allow_duplicate_emails?: boolean
  rsvp_capacity?: (number) | null
  rsvp_category_seating_rules?: (Record<string, Record<string, (string) | null>>) | null
  rsvp_collect_email?: boolean
  rsvp_collect_phone?: boolean
  rsvp_confetti_enabled?: boolean
  rsvp_deadline?: (string) | null
  rsvp_email_required?: boolean
  rsvp_enabled?: boolean
  rsvp_invitee_age_options?: ((string)[]) | null
  rsvp_invitee_contact_exempt_types?: ((string)[]) | null
  rsvp_invitee_email_required?: boolean
  rsvp_invitee_phone_required?: boolean
  rsvp_invitee_type_options?: ((string)[]) | null
  rsvp_landing_layout?: ('current' | 'welcome') | null
  rsvp_multi_invitee_enabled?: boolean
  rsvp_multi_invitee_limit?: number
  rsvp_multi_invitee_limit_rules?: (Record<string, number>) | null
  rsvp_phone_required?: boolean
  rsvp_require_approval?: boolean
  rsvp_token?: (string) | null
  seat_assignment_order?: string
  seat_term?: (string) | null
  seating_enabled: boolean
  seating_term?: (string) | null
  section_mode_enabled?: boolean
  self_checkin_config?: (SelfCheckinConfig) | null
  self_checkin_enabled?: boolean
  separate_admission_access_enabled?: boolean
  setup_preferences?: (Record<string, unknown>) | null
  source_last_error?: (string) | null
  source_last_sync_at?: (string) | null
  source_last_warning?: (string) | null
  source_sync_enabled?: boolean
  source_sync_interval_seconds?: number
  source_url?: (string) | null
  speaker_enabled?: boolean
  speaker_show_before_rsvp?: boolean
  status: string
  timezone?: (string) | null
  updated_at?: (string) | null
  venue_access_enabled?: boolean
  venue_address?: (string) | null
  venue_name?: (string) | null
  walk_in_enabled?: boolean
  walk_in_group_choice_enabled?: boolean
  walk_in_table_group_id?: (string) | null
}

export interface EventReminderCreate {
  audience_rsvp_statuses?: (('invited' | 'confirmed' | 'declined' | 'pending' | 'waitlisted')[]) | null
  channels?: ('email' | 'sms' | 'whatsapp')[]
  email_body?: (string) | null
  enabled?: boolean
  label: string
  offset_days?: number
  send_time_local?: string
  sms_body?: (string) | null
  sort_order?: number
  subject?: (string) | null
  whatsapp_body?: (string) | null
  whatsapp_template_ref?: (string) | null
  whatsapp_template_vars?: (Record<string, string>) | null
}

export interface EventReminderOut {
  audience_rsvp_statuses?: ((string)[]) | null
  channels?: (string)[]
  email_body?: (string) | null
  enabled: boolean
  event_id: string
  fire_at_utc: string
  fired_at?: (string) | null
  guests_sent?: number
  guests_targeted?: number
  id: string
  label: string
  last_error?: (string) | null
  offset_days: number
  send_time_local: string
  sms_body?: (string) | null
  sort_order?: number
  status: string
  subject?: (string) | null
  whatsapp_body?: (string) | null
  whatsapp_template_ref?: (string) | null
  whatsapp_template_vars?: (Record<string, string>) | null
}

export interface EventReminderUpdate {
  audience_rsvp_statuses?: (('invited' | 'confirmed' | 'declined' | 'pending' | 'waitlisted')[]) | null
  channels?: (('email' | 'sms' | 'whatsapp')[]) | null
  email_body?: (string) | null
  enabled?: (boolean) | null
  label?: (string) | null
  offset_days?: (number) | null
  send_time_local?: (string) | null
  sms_body?: (string) | null
  sort_order?: (number) | null
  subject?: (string) | null
  whatsapp_body?: (string) | null
  whatsapp_template_ref?: (string) | null
  whatsapp_template_vars?: (Record<string, string>) | null
}

export interface EventResetRequest {
  checkins?: boolean
  group_assignments?: boolean
  guests?: boolean
  seat_assignments?: boolean
  table_groups?: boolean
  tables?: boolean
}

export interface EventSourceUpdate {
  source_sync_enabled?: (boolean) | null
  source_sync_interval_seconds?: (number) | null
  source_url?: (string) | null
}

export interface EventUpdate {
  admission_note?: (string) | null
  attendance_mode?: ('rsvp' | 'ticketed' | 'hybrid' | 'private') | null
  checkin_base_url?: (string) | null
  couples_name?: (string) | null
  description?: (string) | null
  event_date?: (string) | null
  event_end_date?: (string) | null
  event_type?: (string) | null
  external_website_url?: (string) | null
  hotel_address?: (string) | null
  hotel_name?: (string) | null
  name?: (string) | null
  notify_email?: (boolean) | null
  notify_sms?: (boolean) | null
  notify_whatsapp?: (boolean) | null
  timezone?: (string) | null
  venue_address?: (string) | null
  venue_name?: (string) | null
}

export interface ExperienceDashboardOut {
  completed_total?: number
  completion_rate?: number
  event_id: string
  guest_total?: number
  progress_total?: number
  step_count?: number
  steps?: (ExperienceStepDashboardOut)[]
  workflow?: (ExperienceWorkflowOut) | null
}

export interface ExperienceEventOut {
  actor_user_id?: (string) | null
  event_id: string
  event_type: string
  guest_id?: (string) | null
  id: string
  occurred_at: string
  payload?: (Record<string, unknown>) | null
  source: string
  step_id?: (string) | null
  workflow_id: string
}

export interface ExperienceNextStepOut {
  progress?: (GuestExperienceProgressOut) | null
  step: ExperienceStepOut
}

export interface ExperienceProgressUpdate {
  metadata?: (Record<string, unknown>) | null
  override_reason?: (string) | null
  status: 'available' | 'blocked' | 'completed' | 'skipped' | 'failed' | 'overridden'
}

export interface ExperienceStepCreate {
  blocks_checkin?: boolean
  conditions?: (Record<string, unknown>) | null
  config?: (Record<string, unknown>) | null
  description?: (string) | null
  duration_seconds?: (number) | null
  enabled?: boolean
  is_segment?: boolean
  key: string
  required?: boolean
  sort_order?: number
  starts_offset_seconds?: (number) | null
  title: string
  type: 'rsvp' | 'approval' | 'check_in' | 'consent' | 'souvenir' | 'badge' | 'room_assignment' | 'seating_assignment' | 'meal_selection' | 'session_attendance' | 'certificate' | 'checkout' | 'feedback' | 'custom'
}

export interface ExperienceStepDashboardOut {
  available?: number
  blocked?: number
  completed?: number
  completion_rate?: number
  enabled: boolean
  failed?: number
  key: string
  not_started?: number
  overridden?: number
  required: boolean
  skipped?: number
  sort_order: number
  step_id: string
  title: string
  total?: number
  type: string
}

export interface ExperienceStepOut {
  blocks_checkin?: boolean
  conditions?: (Record<string, unknown>) | null
  config?: (Record<string, unknown>) | null
  created_at: string
  description?: (string) | null
  duration_seconds?: (number) | null
  enabled: boolean
  id: string
  is_segment?: boolean
  key: string
  required: boolean
  sort_order: number
  starts_offset_seconds?: (number) | null
  title: string
  type: string
  updated_at: string
  workflow_id: string
}

export interface ExperienceStepReorder {
  step_ids?: (string)[]
}

export interface ExperienceStepUpdate {
  blocks_checkin?: (boolean) | null
  conditions?: (Record<string, unknown>) | null
  config?: (Record<string, unknown>) | null
  description?: (string) | null
  duration_seconds?: (number) | null
  enabled?: (boolean) | null
  is_segment?: (boolean) | null
  key?: (string) | null
  required?: (boolean) | null
  sort_order?: (number) | null
  starts_offset_seconds?: (number) | null
  title?: (string) | null
  type?: ('rsvp' | 'approval' | 'check_in' | 'consent' | 'souvenir' | 'badge' | 'room_assignment' | 'seating_assignment' | 'meal_selection' | 'session_attendance' | 'certificate' | 'checkout' | 'feedback' | 'custom') | null
}

export interface ExperienceWorkflowClone {
  name?: (string) | null
}

export interface ExperienceWorkflowCreate {
  name?: string
  steps?: (ExperienceStepCreate)[]
}

export interface ExperienceWorkflowOut {
  created_at: string
  created_by?: (string) | null
  event_id: string
  id: string
  is_default: boolean
  name: string
  status: string
  steps?: (ExperienceStepOut)[]
  updated_at: string
  version: number
}

export interface FestioMeAccessPolicyRequest {
  adult_guest_ids?: (string)[]
  mode?: 'all_eligible' | 'approved_adults'
}

export interface FestioMeGuestSession {
  expires_at: string
  open_url?: (string) | null
  token: string
}

export interface FestioMeStatus {
  available: boolean
  configured: boolean
  detail?: (string) | null
  enabled: boolean
  festiome_id?: (string) | null
  name?: (string) | null
  open_url?: (string) | null
}

export interface FloorElementIn {
  color?: (string) | null
  height?: number
  id?: (string) | null
  label?: (string) | null
  pos_x?: number
  pos_y?: number
  rotation?: number
  type: string
  width?: number
}

export interface FloorElementOut {
  color?: (string) | null
  event_id: string
  height?: number
  id: string
  label?: (string) | null
  pos_x?: number
  pos_y?: number
  rotation?: number
  type: string
  width?: number
}

export interface FloorPlanOut {
  bg_image_url?: (string) | null
  bg_opacity?: number
  edit_token?: (string) | null
  editable?: boolean
  elements?: (FloorElementOut)[]
  event_id: string
  event_name: string
  height?: number
  seat_term?: string
  seating_term?: string
  share_token?: (string) | null
  tables?: (FloorTableOut)[]
  width?: number
}

export interface FloorPlanSave {
  bg_image_url?: (string) | null
  bg_opacity?: (number) | null
  elements?: (FloorElementIn)[]
  height?: (number) | null
  tables?: (FloorTablePos)[]
  width?: (number) | null
}

export interface FloorTableOut {
  capacity: number
  category?: (string) | null
  color?: (string) | null
  id: string
  name: string
  pos_x?: (number) | null
  pos_y?: (number) | null
  rotation?: number
  seated?: number
  shape?: string
  table_group_id?: (string) | null
  table_group_name?: (string) | null
}

export interface FloorTablePos {
  color?: (string) | null
  id: string
  pos_x?: (number) | null
  pos_y?: (number) | null
  rotation?: (number) | null
  shape?: (string) | null
}

export interface FlowEdge {
  count: number
  from_zone?: (string) | null
  to_zone: string
}

export interface FollowupRequest {
  key: string
  revision: number
}

export interface GateIn {
  direction?: 'in' | 'out'
  name: string
  zone_id: string
}

export interface GateOut {
  direction: string
  event_id: string
  id: string
  is_active?: boolean
  name: string
  zone_id: string
  zone_name?: (string) | null
}

export interface GateScanRequest {
  qr_token: string
}

export interface GateScanResult {
  allowed?: boolean
  direction?: (string) | null
  guest_name?: (string) | null
  matched_tags?: (string)[]
  message: string
  notifications?: Record<string, string>
  occupancy?: (number) | null
  seat_number?: (string) | null
  status: string
  table_name?: (string) | null
  zone_name?: (string) | null
}

export interface Grant {
  permissions?: ('checkin' | 'children' | 'support' | 'outings' | 'inventory' | 'messages' | 'volunteers' | 'reconcile' | 'attention')[]
  role?: 'admin' | 'volunteer'
}

export interface GrantRequest {
  add_credits?: (number) | null
  tier?: (string) | null
}

export interface GroupConfig {
  admission_limit?: (number) | null
  enabled?: boolean
}

export interface GroupEntry {
  gate_id?: (string) | null
  quantity?: number
  request_id: string
  zone_id?: (string) | null
}

export interface GroupIn {
  age_groups?: (string)[]
  classrooms?: (string)[]
  key: string
  label: string
  required_staff?: (number) | null
}

export interface GuardianAddRequest {
  child_guest_id: string
  guardian_guest_id: string
  relationship?: string
}

export interface GuardianAuthorizationEntry {
  child_guest_id: string
  confirmed_at?: (string) | null
  guardian_guest_id: string
  relationship?: string
  source?: (string) | null
}

export interface GuardianAuthorizationUpdate {
  authorizations?: (GuardianAuthorizationEntry)[]
  designation_scope?: 'party' | 'any_guest'
  enabled: boolean
}

export interface GuardianConfirmRequest {
  child_guest_ids?: (string)[]
}

export interface GuardianSearchResult {
  guest_id: string
  name: string
}

export interface GuestAppPartyMemberOut {
  admitted: boolean
  checked_out: boolean
  id: string
  is_junior: boolean
  name: string
  qr_token?: (string) | null
  relationship?: (string) | null
  rsvp_status?: (string) | null
  status: string
  status_at?: (string) | null
}

export interface GuestAppPartyOut {
  as_of: string
  members: (GuestAppPartyMemberOut)[]
  viewer_id: string
}

export interface GuestConsentStateOut {
  form?: (ConsentFormOut) | null
  required?: boolean
  signed?: boolean
  signed_at?: (string) | null
}

export interface GuestCreate {
  assigned_table_group_id?: (string) | null
  confirm_duplicate?: boolean
  email?: (string) | null
  first_name: string
  is_test?: boolean
  is_vip?: boolean
  is_walk_in?: boolean
  last_name: string
  phone?: (string) | null
}

export interface GuestDuplicateGroup {
  guests: (GuestOut)[]
  normalized_name: string
}

export interface GuestExperienceOut {
  guest_id: string
  progress: (GuestExperienceProgressOut)[]
  workflow: ExperienceWorkflowOut
}

export interface GuestExperienceProgressOut {
  completed_at?: (string) | null
  completed_by_source?: (string) | null
  completed_by_user_id?: (string) | null
  created_at: string
  event_id: string
  guest_id: string
  id: string
  metadata?: (Record<string, unknown>) | null
  override_reason?: (string) | null
  status: string
  step_id: string
  updated_at: string
  workflow_id: string
}

export interface GuestHubRecoveryRequest {
  destination?: 'home' | 'programme' | 'festiome'
  email: string
  first_name?: string
  last_name?: string
}

export interface GuestHubRecoveryResponse {
  message: string
}

export interface GuestJourneyGuestOut {
  id: string
  name: string
  rsvp_status?: (string) | null
}

export interface GuestJourneyOut {
  completed_count?: number
  consent?: (GuestConsentStateOut) | null
  experience_enabled?: boolean
  guest?: (GuestJourneyGuestOut) | null
  menu_categories?: (MenuCategoryOut)[]
  menu_enabled?: boolean
  menu_has_choices?: boolean
  menu_locked?: boolean
  menu_selectable?: boolean
  next_steps?: (GuestJourneyStepOut)[]
  program?: (GuestProgramOut) | null
  steps?: (GuestJourneyStepOut)[]
  total_count?: number
  workflow?: (GuestJourneyWorkflowOut) | null
}

export interface GuestJourneyStepOut {
  action_url?: (string) | null
  actionable?: boolean
  blocks_checkin?: boolean
  completed_at?: (string) | null
  completion_message?: (string) | null
  description?: (string) | null
  guest_message?: (string) | null
  id: string
  key: string
  metadata?: Record<string, unknown>
  required: boolean
  self_service?: boolean
  session?: (Record<string, unknown>) | null
  status: string
  title: string
  type: string
}

export interface GuestJourneyWorkflowOut {
  id: string
  name: string
  version: number
}

export interface GuestMenuSubmit {
  combo?: Record<string, string>
  multi?: Record<string, (string)[]>
  single?: Record<string, string>
}

export interface GuestOut {
  admit_notified: boolean
  admitted: boolean
  admitted_at: (string) | null
  assigned_table_group_id?: (string) | null
  email?: (string) | null
  email_delivery_at?: (string) | null
  email_delivery_event_type?: (string) | null
  email_delivery_kind?: (string) | null
  email_delivery_status?: (string) | null
  event_id: string
  first_name: string
  household_id?: (string) | null
  household_name?: (string) | null
  id: string
  invite_sent_at: (string) | null
  invite_status?: (string) | null
  invite_token?: (string) | null
  is_junior?: boolean
  is_test?: (boolean) | null
  is_vip?: boolean
  is_walk_in?: boolean
  junior_guardian_for?: (string)[]
  junior_platform_status?: (string) | null
  last_name: string
  meal_served?: boolean
  mms_delivery_at?: (string) | null
  mms_delivery_status?: (string) | null
  mms_provider?: (string) | null
  paid_ticket_pass_design?: (Record<string, unknown>) | null
  phone: (string) | null
  qr_generated_at: (string) | null
  qr_token: string
  rsvp_guest_type?: (string) | null
  rsvp_notes?: (string) | null
  rsvp_relationship?: (string) | null
  rsvp_responded_at?: (string) | null
  rsvp_status?: string
  rsvp_submitter_email?: (string) | null
  rsvp_submitter_guest_id?: (string) | null
  rsvp_submitter_name?: (string) | null
  rsvp_submitter_phone?: (string) | null
  seat_number?: (string) | null
  session_access?: (GuestSessionAccessOut)[]
  shared_group_limit?: (number) | null
  sms_consent?: boolean
  sms_delivery_at?: (string) | null
  sms_delivery_status?: (string) | null
  sms_provider?: (string) | null
  table_group_name?: (string) | null
  table_id?: (string) | null
  ticket_type_id?: (string) | null
  updated_at?: (string) | null
  whatsapp_consent?: boolean
  whatsapp_delivery_at?: (string) | null
  whatsapp_delivery_status?: (string) | null
  whatsapp_provider?: (string) | null
}

export interface GuestPassExchange {
  pass_token: string
}

export interface GuestProgramAudienceOut {
  age_group?: (string) | null
  guest_id: string
  is_self?: boolean
  name: string
}

export interface GuestProgramDayOut {
  date: string
  label: string
  segments?: (GuestProgramSegmentOut)[]
}

export interface GuestProgramOut {
  audiences?: (GuestProgramAudienceOut)[]
  current_segments?: (GuestProgramSegmentOut)[]
  days?: (GuestProgramDayOut)[]
  enabled?: boolean
  feedback_open?: (Record<string, unknown>) | null
  next_segments?: (GuestProgramSegmentOut)[]
  viewer_id?: (string) | null
}

export interface GuestProgramSegmentOut {
  active?: boolean
  age_groups?: (string)[]
  audience_guest_ids?: ((string)[]) | null
  category?: (string) | null
  description?: (string) | null
  ends_at?: (string) | null
  key: string
  room?: (string) | null
  show_end_time?: boolean
  speaker?: (string) | null
  starts_at: string
  state?: 'ended' | 'ongoing' | 'upcoming' | 'scheduled'
  step_id: string
  title: string
}

export interface GuestSessionAccessOut {
  decision: string
  name: string
  restricted: boolean
  zone_id: string
}

export interface GuestShipmentOut {
  email?: (string) | null
  first_name: string
  guest_id: string
  has_address?: boolean
  item?: (string) | null
  last_name: string
  phone?: (string) | null
  quantity?: number
  ship_address1?: (string) | null
  ship_address2?: (string) | null
  ship_city?: (string) | null
  ship_country?: (string) | null
  ship_postal?: (string) | null
  ship_state?: (string) | null
  ship_status?: string
  size?: (string) | null
  tracking_number?: (string) | null
}

export interface GuestShipmentUpdate {
  item?: (string) | null
  quantity?: (number) | null
  ship_status?: ('pending' | 'shipped' | 'delivered') | null
  size?: (string) | null
  tracking_number?: (string) | null
}

export interface GuestSpeakerCreate {
  bio?: (string) | null
  name: string
  photo_url?: (string) | null
  social_links?: (SocialLink)[]
  sort_order?: number
  title?: (string) | null
}

export interface GuestSpeakerOut {
  bio?: (string) | null
  event_id: string
  id: string
  is_active: boolean
  name: string
  photo_url?: (string) | null
  social_links?: (SocialLink)[]
  sort_order: number
  title?: (string) | null
}

export interface GuestSpeakerUpdate {
  bio?: (string) | null
  is_active?: (boolean) | null
  name?: (string) | null
  photo_url?: (string) | null
  social_links?: ((SocialLink)[]) | null
  sort_order?: (number) | null
  title?: (string) | null
}

export interface GuestTagIn {
  color?: (string) | null
  name: string
  rsvp_question_id?: (string) | null
  rsvp_value?: (string) | null
  sort_order?: number
}

export interface GuestTagOut {
  color?: (string) | null
  event_id: string
  guest_count?: number
  id: string
  name: string
  rsvp_question_id?: (string) | null
  rsvp_value?: (string) | null
  sort_order?: number
}

export interface GuestTicketAssign {
  ticket_type_id?: (string) | null
}

export interface GuestUpdate {
  email?: (string) | null
  first_name?: (string) | null
  is_junior?: (boolean) | null
  is_vip?: (boolean) | null
  last_name?: (string) | null
  phone?: (string) | null
  rsvp_guest_type?: (string) | null
  rsvp_relationship?: (string) | null
  seat_number?: (string) | null
  sms_consent?: (boolean) | null
  table_id?: (string) | null
  whatsapp_consent?: (boolean) | null
}

export interface HouseholdCreate {
  default_table_group_id?: (string) | null
  default_table_id?: (string) | null
  description?: (string) | null
  name: string
  sort_order?: (number) | null
}

export interface HouseholdOut {
  default_table_group_id?: (string) | null
  default_table_id?: (string) | null
  description?: (string) | null
  event_id: string
  id: string
  member_count?: number
  name: string
  sort_order?: number
}

export interface HTTPValidationError {
  detail?: (ValidationError)[]
}

export interface ImportIn {
  children: (ChildIn)[]
}

export interface InboundCompletionCondition {
  field: 'subject' | 'body'
  operator: 'contains' | 'equals' | 'starts_with'
  value: string
}

export interface InboundCompletionRules {
  conditions: (InboundCompletionCondition)[]
  match?: 'all' | 'any'
}

export interface InboundEmailAuditOut {
  automation_id?: (string) | null
  automation_name?: (string) | null
  extracted_identifiers?: ((Record<string, unknown>)[]) | null
  failure_code?: (string) | null
  failure_reason?: (string) | null
  from_address?: (string) | null
  guest_email?: (string) | null
  guest_id?: (string) | null
  guest_name?: (string) | null
  id: string
  match_method?: (string) | null
  match_status: string
  original_sender?: (string) | null
  processed_at?: (string) | null
  processing_status: string
  received_at: string
  reviewed_at?: (string) | null
  reviewer_name?: (string) | null
  rule_status: string
  sanitized_excerpt?: (string) | null
  sender_status: string
  subject?: (string) | null
}

export interface InboundEmailAutomationCreate {
  address_prefix?: (string) | null
  completion_rules: InboundCompletionRules
  name: string
  sender_rules: (InboundSenderRule)[]
  status?: 'active' | 'paused'
  step_id: string
}

export interface InboundEmailAutomationOut {
  address_prefix: string
  completion_rules: Record<string, unknown>
  created_at: string
  event_id: string
  id: string
  inbound_address: string
  name: string
  sender_rules?: (Record<string, unknown>)[]
  stats?: Record<string, number>
  status: string
  step_id: string
  updated_at: string
}

export interface InboundEmailAutomationUpdate {
  completion_rules?: (InboundCompletionRules) | null
  name?: (string) | null
  sender_rules?: ((InboundSenderRule)[]) | null
  status?: ('active' | 'paused') | null
  step_id?: (string) | null
}

export interface InboundEmailManualMatch {
  guest_id: string
}

export interface InboundEmailRevalidationOut {
  outcomes?: Record<string, number>
  revalidated: number
}

export interface InboundEmailReviewOut {
  automation_id?: (string) | null
  candidate_guest_ids?: ((string)[]) | null
  extracted_identifiers?: ((Record<string, unknown>)[]) | null
  failure_code?: (string) | null
  failure_reason?: (string) | null
  from_address?: (string) | null
  id: string
  match_method?: (string) | null
  match_status: string
  matched_guest_id?: (string) | null
  original_sender?: (string) | null
  processed_at?: (string) | null
  processing_status: string
  received_at: string
  resend_email_id: string
  rule_status: string
  sanitized_excerpt?: (string) | null
  sender_status: string
  subject?: (string) | null
}

export interface InboundSenderRule {
  match_type: 'email' | 'domain'
  sender_kind?: 'forwarder' | 'original'
  value: string
}

export interface Input {
  payload: Record<string, unknown>
  version?: number
}

export interface InvitationLink {
  slug?: string
}

export interface InvitationOpeningUpdate {
  continue_mode?: ('auto' | 'manual') | null
  enabled: boolean
  frequency?: 'once' | 'always'
  use_default?: boolean
}

export interface InviteDraft {
  colour?: 'mint' | 'lavender' | 'rose' | 'sky' | 'sand' | 'midnight'
  cover?: string
  creator_email?: (string) | null
  creator_phone?: string
  envelope?: boolean
  event_date: string
  host_name?: string
  message?: string
  name: string
  request_id: string
  style?: 'editorial' | 'arch' | 'minimal' | 'botanical' | 'gala' | 'postcard'
  timezone: string
  venue_name?: string
}

export interface InviteGuestPrefill {
  email?: (string) | null
  email_locked?: boolean
  first_name: string
  last_name: string
  phone?: (string) | null
  phone_locked?: boolean
  rsvp_status?: string
  sms_consent?: boolean
  whatsapp_consent?: boolean
}

export interface InvitePageOut {
  admission_note?: (string) | null
  couples_name: string
  deadline_passed?: boolean
  description: (string) | null
  engagement_enabled?: boolean
  event_code?: (string) | null
  event_date: string
  event_end_date?: (string) | null
  event_time_tbd?: boolean
  event_type?: (string) | null
  experience_enabled?: boolean
  external_registration_url?: (string) | null
  external_website_url?: (string) | null
  festiome_addon_enabled?: boolean
  festiome_enabled?: boolean
  guardian_designation_scope?: string
  guest_hub_layout?: (string) | null
  guest_hub_v2?: boolean
  hotel_address?: (string) | null
  hotel_name?: (string) | null
  id: string
  invite_add_to_calendar_enabled?: boolean
  invite_capacity_bar_enabled?: boolean
  invite_countdown_enabled?: boolean
  invite_cover_image?: (string) | null
  invite_message: (string) | null
  invite_mode?: string
  invite_share_enabled?: boolean
  invite_theme: string
  junior_guardian_handoff_enabled?: boolean
  live_program_enabled?: boolean
  logo_url?: (string) | null
  name: string
  organizer_phones?: (string)[]
  partner_enabled?: boolean
  partner_token?: (string) | null
  questions?: (RSVPQuestionOut)[]
  registry_enabled?: boolean
  registry_token?: (string) | null
  rsvp_allow_duplicate_emails?: boolean
  rsvp_capacity: (number) | null
  rsvp_collect_email: boolean
  rsvp_collect_phone: boolean
  rsvp_confetti_enabled?: boolean
  rsvp_count?: number
  rsvp_deadline?: (string) | null
  rsvp_email_required?: boolean
  rsvp_enabled: boolean
  rsvp_invitee_age_options?: ((string)[]) | null
  rsvp_invitee_contact_exempt_types?: ((string)[]) | null
  rsvp_invitee_email_required?: boolean
  rsvp_invitee_phone_required?: boolean
  rsvp_invitee_type_options?: ((string)[]) | null
  rsvp_landing_layout?: ('current' | 'welcome') | null
  rsvp_multi_invitee_enabled?: boolean
  rsvp_multi_invitee_limit?: number
  rsvp_multi_invitee_limit_rules?: (Record<string, number>) | null
  rsvp_phone_required?: boolean
  rsvp_require_approval?: boolean
  rsvp_token?: (string) | null
  seat_term?: (string) | null
  seating_term?: (string) | null
  self_checkin_enabled?: boolean
  shipping?: (InviteShippingOut) | null
  speaker_enabled?: boolean
  speaker_show_before_rsvp?: boolean
  speaker_token?: (string) | null
  timezone?: (string) | null
  venue_address?: (string) | null
  venue_name?: (string) | null
}

export interface InviteSettingsUpdate {
  event_time_tbd?: (boolean) | null
  guest_hub_layout?: ('classic' | 'companion' | 'journey' | 'complete' | 'app') | null
  invite_add_to_calendar_enabled?: (boolean) | null
  invite_capacity_bar_enabled?: (boolean) | null
  invite_countdown_enabled?: (boolean) | null
  invite_cover_image?: (string) | null
  invite_message?: (string) | null
  invite_mode?: ('open' | 'closed') | null
  invite_share_enabled?: (boolean) | null
  invite_theme?: ('default' | 'gold' | 'rose' | 'midnight' | 'forest') | null
  logo_url?: (string) | null
  rsvp_allow_duplicate_emails?: (boolean) | null
  rsvp_capacity?: (number) | null
  rsvp_category_seating_rules?: (Record<string, Record<string, (string) | null>>) | null
  rsvp_collect_email?: (boolean) | null
  rsvp_collect_phone?: (boolean) | null
  rsvp_confetti_enabled?: (boolean) | null
  rsvp_deadline?: (string) | null
  rsvp_email_required?: (boolean) | null
  rsvp_enabled?: (boolean) | null
  rsvp_invitee_age_options?: ((string)[]) | null
  rsvp_invitee_contact_exempt_types?: ((string)[]) | null
  rsvp_invitee_email_required?: (boolean) | null
  rsvp_invitee_phone_required?: (boolean) | null
  rsvp_invitee_type_options?: ((string)[]) | null
  rsvp_landing_layout?: ('current' | 'welcome') | null
  rsvp_multi_invitee_enabled?: (boolean) | null
  rsvp_multi_invitee_limit?: (number) | null
  rsvp_multi_invitee_limit_rules?: (Record<string, number>) | null
  rsvp_phone_required?: (boolean) | null
  rsvp_require_approval?: (boolean) | null
}

export interface InviteShipmentNeed {
  collect_size?: boolean
  name: string
  shipment_id: string
  size_options?: ((string)[]) | null
}

export interface InviteShippingOut {
  collect_address?: boolean
  shipments?: (InviteShipmentNeed)[]
}

export interface InviteTokenPageOut {
  already_responded?: boolean
  deadline_passed?: boolean
  event: InvitePageOut
  guest: InviteGuestPrefill
  pending_guardian_confirmations?: (PendingGuardianConfirmation)[]
}

export interface IssueRequest {
  eligible_only?: boolean
  guest_ids?: (string)[]
  send_email?: boolean
  template_id: string
}

export interface ItemActionIn {
  action: 'issue' | 'return' | 'damaged' | 'lost'
  notes?: (string) | null
  quantity: number
  request_id: string
  responsible: string
  version: number
}

export interface ItemIn {
  name: string
  total: number
}

export interface JoinRequestDecision {
  role?: 'moderator' | 'member' | 'readonly'
}

export interface JourneyStep {
  denied?: boolean
  deny_reason?: (string) | null
  direction: string
  guardian_guest_id?: (string) | null
  guardian_name?: (string) | null
  guardian_relationship?: (string) | null
  guardian_verification_method?: (string) | null
  scanned_at: string
  scanned_by_email?: (string) | null
  scanned_by_name?: (string) | null
  scanned_by_user_id?: (string) | null
  zone_name?: (string) | null
}

export interface LiveAnonJoinIn {
  anon_id?: string
  display_name?: string
}

export interface LiveAnonJoinOut {
  anon_id: string
  expires_in: number
  token: string
}

export interface LiveGuestPassExchange {
  pass_token: string
}

export interface LiveGuestSession {
  expires_in: number
  token: string
}

export interface LiveJoinInfo {
  code: string
  url: string
}

export interface LiveJoinResolution {
  event_id: string
}

export interface LiveShareLinkIn {
  hours?: number
  role: 'presenter' | 'moderator' | 'analyst'
}

export interface LiveShareLinkOut {
  code: string
  event_id: string
  expires_in: number
  role: string
  token: string
  url: string
}

export interface ManualInviteRecipient {
  email?: (string) | null
  name: string
  phone?: (string) | null
}

export interface ManualInviteRequest {
  channels?: ('email' | 'sms' | 'whatsapp')[]
  recipients: (ManualInviteRecipient)[]
}

export interface ManualInviteResult {
  errors?: (string)[]
  sent: number
  skipped: number
}

export interface MaterialLinkCreate {
  availability?: string
  kind?: string
  presenter_notes?: (string) | null
  session_step_id?: (string) | null
  title: string
  url: string
  visibility?: string
}

export interface MaterialUpdate {
  availability?: (string) | null
  kind?: (string) | null
  presenter_notes?: (string) | null
  session_step_id?: (string) | null
  status?: (string) | null
  title?: (string) | null
  visibility?: (string) | null
}

export interface MealAttendanceCorrectionIn {
  expected_attended_at: string
  reason: string
}

export interface MealAttendanceIn {
  token: string
}

export interface MealProgressIn {
  expected_status: 'pending' | 'preparing' | 'ready' | 'served'
  selection_key: string
  status: 'preparing' | 'ready' | 'served'
}

export interface MealTrackingIn {
  expected_mode: 'headcount' | 'orders' | 'both'
  tracking_mode: 'headcount' | 'orders' | 'both'
}

export interface MediaTitle {
  title: string
}

export interface MeetingInput {
  agenda?: string
  attendees: (AttendeeInput)[]
  end: string
  end_fold?: (0 | 1) | null
  invitation_style?: 'aurora' | 'cobalt' | 'terracotta'
  location?: string
  location_type?: 'online' | 'physical'
  nudge_hours_before?: 0 | 24 | 48
  reminder_minutes?: (10 | 30 | 60 | 1440)[]
  shared_with_org_admins?: boolean
  start: string
  start_fold?: (0 | 1) | null
  timezone: string
  title: string
  video_url?: string
  whatsapp_template_id?: (string) | null
}

export interface MemberRole {
  role: 'owner' | 'admin' | 'staff'
}

export interface MemberRoleUpdate {
  role: 'owner' | 'admin' | 'staff'
}

export interface MenuCategoryCreate {
  day_label?: (string) | null
  display_only?: boolean
  guest_visible?: (boolean) | null
  is_required?: boolean
  max_selections?: (number) | null
  min_selections?: number
  name: string
  selection_type?: string
  sort_order?: number
}

export interface MenuCategoryOut {
  combinations?: (MenuCombinationOut)[]
  day_label?: (string) | null
  display_only?: boolean
  event_id: string
  guest_visible?: boolean
  id: string
  is_required?: boolean
  items?: (MenuItemOut)[]
  max_selections?: (number) | null
  min_selections?: number
  name: string
  selection_type?: string
  sort_order: number
}

export interface MenuCombinationCreate {
  description?: (string) | null
  items?: (MenuCombinationItemIn)[]
  name: string
  sort_order?: number
}

export interface MenuCombinationItemIn {
  menu_item_id: string
  quantity?: number
}

export interface MenuCombinationItemOut {
  menu_item_id: string
  name: string
  quantity: number
}

export interface MenuCombinationOut {
  description?: (string) | null
  id: string
  items?: (MenuCombinationItemOut)[]
  name: string
  sort_order?: number
}

export interface MenuCombinationTotal {
  combination_id: string
  count: number
  name: string
}

export interface MenuDashboardGuest {
  admitted: boolean
  combo?: Record<string, Record<string, unknown>>
  email?: (string) | null
  guest_id: string
  is_vip?: boolean
  meal_served: boolean
  multi?: Record<string, Record<string, unknown>>
  name: string
  seat_number?: (string) | null
  served_categories?: Record<string, boolean>
  single?: Record<string, Record<string, unknown>>
  table_name?: (string) | null
}

export interface MenuDashboardOut {
  combination_totals: (MenuCombinationTotal)[]
  guests: (MenuDashboardGuest)[]
  item_totals: (MenuItemTotal)[]
  meal_attendance_can_configure?: boolean
  meal_requests?: (Record<string, unknown>)[]
  meal_services?: (Record<string, unknown>)[]
  multi_category_serving?: boolean
}

export interface MenuEventOut {
  couples_name?: (string) | null
  id: string
  menu_enabled?: boolean
  name: string
}

export interface MenuItemCreate {
  description?: (string) | null
  name: string
}

export interface MenuItemOut {
  category_id: string
  description: (string) | null
  id: string
  name: string
}

export interface MenuItemTotal {
  category_name: string
  count: number
  item_id: string
  name: string
}

export interface MergeDuplicatesRequest {
  duplicate_ids: (string)[]
}

export interface MessageIn {
  body: string
  event_user_ids: (string)[]
  request_id: string
  subject: string
}

export interface MessageTemplateSave {
  email_body?: (string) | null
  mms_body?: (string) | null
  sms_body?: (string) | null
  subject?: (string) | null
  whatsapp_body?: (string) | null
  whatsapp_template_ref?: (string) | null
  whatsapp_template_vars?: (Record<string, string>) | null
}

export interface Mode {
  mode: string
}

export interface MyJunior {
  checked_in?: boolean
  child_guest_id: string
  child_name: string
  guardians?: (MyJuniorGuardian)[]
}

export interface MyJuniorGuardian {
  guardian_guest_id: string
  name: string
  relationship: string
  status: 'admin' | 'confirmed' | 'pending'
}

export interface MyJuniorsOut {
  designation_scope?: 'party' | 'any_guest'
  juniors?: (MyJunior)[]
  parent_checked_in?: boolean
  party?: (MyPartyMember)[]
}

export interface MyPartyMember {
  guest_id: string
  name: string
}

export interface MyTaskOut {
  assignee_name?: (string) | null
  assignee_user_id?: (string) | null
  completed_at?: (string) | null
  created_at: string
  due_date?: (string) | null
  event_id: string
  event_name: string
  id: string
  notes?: (string) | null
  overdue?: boolean
  planner_milestone_id?: (string) | null
  planner_vendor_id?: (string) | null
  priority?: string
  sort_order?: number
  status?: string
  title: string
  updated_at: string
}

export interface OfferIn {
  counts_confirmed: boolean
  from_shift_id: string
  from_version: number
  headcount: number
  notes?: (string) | null
  open_movements_reviewed: boolean
  request_id: string
  to_shift_id: string
  to_version: number
}

export interface OfflineActionIn {
  action: 'seated' | 'served' | 'attendance'
  captured_at: string
  client_key: string
  expected_record_updated_at?: (string) | null
  expected_seated_at?: (string) | null
  expected_selection_key?: (string) | null
  guest_id: string
  service_id?: (string) | null
  table_id: string
}

export interface OperatorInvite {
  email: string
}

export interface OrganizationEntitlementUpdate {
  credit_delta_units?: (number) | null
  extend_addon_promo_days?: (number) | null
  extend_pass_days?: (number) | null
  guest_cap?: (number) | null
  reason: string
  tier?: (string) | null
}

export interface OrgMemberInvite {
  email: string
  name?: (string) | null
  role?: 'admin' | 'staff'
}

export interface OrgMemberOut {
  invite_email_status?: ('accepted' | 'failed') | null
  role: string
  user: UserOut
}

export interface OrgPlanUpsert {
  active?: boolean
  features?: (string)[]
  label: string
  ngn_monthly?: number
  sort_order?: number
  usd_monthly?: number
}

export interface OrgSubscriptionCheckoutRequest {
  plan_key: string
}

export interface OrgSubscriptionOut {
  current_period_end?: (string) | null
  plan: string
  provider?: (string) | null
  status?: (string) | null
}

export interface OutboxStatus {
  delivered?: number
  failed?: number
  pending?: number
  retry?: number
}

export interface OutingIn {
  child_ids: (string)[]
  name: string
  outing_date: string
  permission_verified: boolean
}

export interface PaidAttendee {
  access_ticket_type_id?: (string) | null
  email?: (string) | null
  first_name: string
  is_donation?: boolean
  last_name?: string
  phone?: (string) | null
  product_name: string
}

export interface PaidOrderDelivery {
  buyer_email: string
  delivery_settings?: Record<string, unknown>
}

export interface PaidOrderFulfillment {
  amount?: number
  attendees: (PaidAttendee)[]
  buyer_email: string
  currency?: string
  delivery_settings?: Record<string, unknown>
  event_id: string
  is_test?: (boolean) | null
  order_id: string
  ticket_amount?: (number) | null
}

export interface PaidTicketTransfer {
  guest_id: string
  order_id: string
  recipient_email: string
  recipient_name: string
}

export interface PaidTicketVoid {
  guest_ids?: (string)[]
}

export interface PairRequest {
  partner_email: string
  partner_first_name: string
  partner_last_name: string
}

export interface PartnerCategoryCreate {
  name: string
  sort_order?: number
}

export interface PartnerCategoryOut {
  event_id: string
  id: string
  name: string
  sort_order: number
}

export interface PartnerCategoryUpdate {
  name?: (string) | null
  sort_order?: (number) | null
}

export interface PartnerCreate {
  category_id?: (string) | null
  description?: (string) | null
  logo_url?: (string) | null
  name: string
  sort_order?: number
  website_url?: (string) | null
}

export interface PartnerInfo {
  admitted?: boolean
  email: string
  first_name: string
  last_name: string
}

export interface PartnerOut {
  category_id?: (string) | null
  category_name?: (string) | null
  description?: (string) | null
  event_id: string
  id: string
  is_active: boolean
  logo_url?: (string) | null
  name: string
  sort_order: number
  website_url?: (string) | null
}

export interface PartnerPageOut {
  categories?: (PartnerCategoryOut)[]
  event_name: string
  partners?: (PartnerOut)[]
}

export interface PartnerSettingsOut {
  partner_token?: (string) | null
}

export interface PartnerUpdate {
  category_id?: (string) | null
  description?: (string) | null
  is_active?: (boolean) | null
  logo_url?: (string) | null
  name?: (string) | null
  sort_order?: (number) | null
  website_url?: (string) | null
}

export interface PeakBucket {
  ins?: number
  outs?: number
  t: string
}

export interface PendingGuardianConfirmation {
  child_guest_id: string
  child_name: string
  relationship: string
}

export interface PersonIn {
  classrooms?: (string)[]
  email: string
  name: string
  permissions?: (('checkin' | 'children' | 'support' | 'outings' | 'inventory' | 'messages' | 'volunteers' | 'reconcile' | 'attention')[]) | null
  phone?: (string) | null
  role?: 'admin' | 'volunteer' | 'scanner' | 'intake' | 'support' | 'inventory' | 'supervisor'
}

export interface PlaceholderNameIn {
  if_unmodified_since?: (string) | null
  name: string
}

export interface PlanUpsert {
  active?: boolean
  credits?: number
  guest_cap?: (number) | null
  kind: 'tier' | 'pack' | 'addon'
  label: string
  ngn?: number
  sort_order?: number
  usd?: number
}

export interface PlatformSettingsOut {
  addon_promo_until?: (string) | null
  support_chat_enabled: boolean
}

export interface PlatformSettingsUpdate {
  addon_promo_until?: (string) | null
  clear_addon_promo?: boolean
  support_chat_enabled?: (boolean) | null
}

export interface PracticalRequest {
  link?: (string) | null
  note: string
}

export interface PracticalReview {
  notes?: (string) | null
  status: 'approved' | 'rejected'
}

export interface Preview {
  context?: Record<string, unknown>
  settings: SettingsPayload
  text: string
}

export interface Profile {
  aliases?: (string)[]
  answers?: Answers
  approved?: boolean
  id: string
  name: string
}

export interface ProgramSegmentImport {
  items: (ProgramSegmentImportItem)[]
}

export interface ProgramSegmentImportItem {
  announce?: boolean
  announcement_body?: (string) | null
  announcement_title?: (string) | null
  category?: (string) | null
  description?: (string) | null
  duration_seconds: number
  key: string
  starts_offset_seconds: number
  title: string
}

export interface PublicCalendarContactOut {
  email: string
  first_name: string
}

export interface PublicCalendarEventOut {
  admitted?: (boolean) | null
  event_date: string
  id: string
  invite_cover_image?: (string) | null
  invite_message?: (string) | null
  logo_url?: (string) | null
  name: string
  register_url: string
  rsvp_status?: (string) | null
}

export interface PublicCalendarOut {
  contact?: (PublicCalendarContactOut) | null
  description?: (string) | null
  events?: (PublicCalendarEventOut)[]
  logo_url?: (string) | null
  logo_width?: (number) | null
  mode: 'public' | 'private'
  title: string
}

export interface PublicConsentFormOut {
  body: string
  created_at: string
  event_id: string
  id: string
  is_active: boolean
  require_signature: boolean
  title: string
  updated_at: string
  version: number
}

export interface PublicConsentFormUpsert {
  body: string
  require_signature?: boolean
  title?: string
}

export interface PublicConsentOut {
  form?: (ConsentFormOut) | null
  signature?: (ConsentSignatureOut) | null
  status: 'none' | 'available' | 'signed' | 'invalid' | 'not_admitted'
}

export interface PublicConsentSignatureOut {
  guest_id: string
  id: string
  signed_at: string
  signer_name: string
}

export interface PublicEventOut {
  event_date: string
  event_end_date?: (string) | null
  id: string
  name: string
  status: string
  timezone?: (string) | null
}

export interface PublicExperienceStepIn {
  blocks_checkin?: boolean
  conditions?: (Record<string, unknown>) | null
  config?: (Record<string, unknown>) | null
  description?: (string) | null
  duration_seconds?: (number) | null
  enabled?: boolean
  key: string
  required?: boolean
  sort_order?: number
  starts_offset_seconds?: (number) | null
  title: string
  type: 'rsvp' | 'approval' | 'check_in' | 'consent' | 'souvenir' | 'badge' | 'room_assignment' | 'seating_assignment' | 'meal_selection' | 'session_attendance' | 'certificate' | 'checkout' | 'feedback' | 'custom'
}

export interface PublicExperienceStepOut {
  blocks_checkin?: boolean
  conditions?: (Record<string, unknown>) | null
  config?: (Record<string, unknown>) | null
  created_at: string
  description?: (string) | null
  duration_seconds?: (number) | null
  enabled: boolean
  id: string
  is_segment?: boolean
  key: string
  required: boolean
  sort_order: number
  starts_offset_seconds?: (number) | null
  title: string
  type: string
  updated_at: string
  workflow_id: string
}

export interface PublicExperienceStepReorder {
  step_ids?: (string)[]
}

export interface PublicExperienceStepUpdate {
  blocks_checkin?: (boolean) | null
  conditions?: (Record<string, unknown>) | null
  config?: (Record<string, unknown>) | null
  description?: (string) | null
  duration_seconds?: (number) | null
  enabled?: (boolean) | null
  key?: (string) | null
  required?: (boolean) | null
  sort_order?: (number) | null
  starts_offset_seconds?: (number) | null
  title?: (string) | null
  type?: ('rsvp' | 'approval' | 'check_in' | 'consent' | 'souvenir' | 'badge' | 'room_assignment' | 'seating_assignment' | 'meal_selection' | 'session_attendance' | 'certificate' | 'checkout' | 'feedback' | 'custom') | null
}

export interface PublicExperienceWorkflowCreate {
  name?: string
  steps?: (PublicExperienceStepIn)[]
}

export interface PublicExperienceWorkflowOut {
  created_at: string
  event_id: string
  id: string
  is_default: boolean
  name: string
  status: string
  steps?: (PublicExperienceStepOut)[]
  updated_at: string
  version: number
}

export interface PublicFeedbackReminderRequest {
  channels?: (string)[]
  message?: (string) | null
  subject?: (string) | null
}

export interface PublicGuestCreate {
  email?: (string) | null
  first_name: string
  is_vip?: boolean
  last_name: string
  phone?: (string) | null
}

export interface PublicGuestOut {
  admitted: boolean
  admitted_at?: (string) | null
  email?: (string) | null
  first_name: string
  id: string
  last_name: string
  phone?: (string) | null
  rsvp_status: string
}

export interface PublicGuestUpdate {
  email?: (string) | null
  first_name?: (string) | null
  is_vip?: (boolean) | null
  last_name?: (string) | null
  phone?: (string) | null
  sms_consent?: (boolean) | null
  whatsapp_consent?: (boolean) | null
}

export interface PublicSeatingTableCreate {
  capacity: number
  category?: (string) | null
  name: string
  sort_order?: (number) | null
}

export interface PublicSeatingTableOut {
  assigned_count?: number
  capacity: number
  category?: (string) | null
  event_id: string
  id: string
  name: string
  sort_order?: number
}

export interface PublicSeatingTableUpdate {
  capacity?: (number) | null
  category?: (string) | null
  name?: (string) | null
  sort_order?: (number) | null
}

export interface PublicStepsBulkCreate {
  steps: (PublicExperienceStepIn)[]
}

export interface PublicTableGroupCreate {
  description?: (string) | null
  name: string
  sort_order?: (number) | null
  table_ids?: ((string)[]) | null
  tag?: (string) | null
}

export interface PublicTableGroupOut {
  assigned_guest_count?: number
  description?: (string) | null
  event_id: string
  id: string
  name: string
  over_capacity?: boolean
  remaining_seats?: number
  sort_order?: number
  table_ids?: (string)[]
  tag: string
  total_seats?: number
}

export interface PublicTableGroupTablesUpdate {
  table_ids?: (string)[]
}

export interface PublicTableGroupUpdate {
  description?: (string) | null
  name?: (string) | null
  sort_order?: (number) | null
  table_ids?: ((string)[]) | null
  tag?: (string) | null
}

export interface PublishIn {
  confirmed?: boolean
  expected_revision: number
}

export interface QaChecklistResultItem {
  case_id: string
  case_title?: (string) | null
  evidence?: (string) | null
  note?: (string) | null
  priority?: (string) | null
  section_id: string
  section_title?: (string) | null
  status: 'pass' | 'issue' | 'blocked' | 'na'
}

export interface QaChecklistSubmissionCreate {
  results?: (QaChecklistResultItem)[]
  summary?: (string) | null
  tester_name: string
  user_agent?: (string) | null
}

export interface QaChecklistSubmissionDetail {
  blocked_count: number
  created_at: string
  id: string
  issue_count: number
  na_count: number
  pass_count: number
  results?: (QaChecklistResultItem)[]
  summary?: (string) | null
  tested_count: number
  tester_name: string
  user_agent?: (string) | null
}

export interface QaChecklistSubmissionOut {
  blocked_count: number
  created_at: string
  id: string
  issue_count: number
  na_count: number
  pass_count: number
  summary?: (string) | null
  tested_count: number
  tester_name: string
  user_agent?: (string) | null
}

export interface Question {
  key: string
  label: string
  options?: (string)[]
  required?: boolean
  type?: 'text' | 'textarea' | 'select' | 'checkbox'
}

export interface QuizSubmission {
  answers: (number)[]
}

export interface ReadBody {
  through?: (string) | null
  unread?: boolean
}

export interface RedesignCohortUpdate {
  redesign_cohort: 'legacy_only' | 'redesign_opt_in' | 'redesign_internal' | 'redesign_cohort' | 'redesign_default' | 'legacy_retired'
}

export interface RedesignTelemetryEvent {
  action?: (string) | null
  duration_ms?: (number) | null
  endpoint?: (string) | null
  event_id?: (string) | null
  event_type: 'render_error' | 'api_error' | 'validation_error' | 'mutation_duration' | 'abandoned_workflow' | 'feature_flag_cohort' | 'sse_or_poll_mode' | 'edit_conflict' | 'fallback_to_legacy'
  feature_flag_cohort?: (string) | null
  mode?: (string) | null
  module?: (string) | null
  org_id?: (string) | null
  reason?: (string) | null
  release_version?: (string) | null
  route: string
  status?: (number) | null
  success?: (boolean) | null
}

export interface ReferralClaim {
  code: string
}

export interface ReferralInfoOut {
  converted_count: number
  referral_code: string
  referral_link: string
  referred_count: number
  referred_orgs: (ReferredOrgOut)[]
}

export interface ReferredOrgOut {
  converted: boolean
  created_at: string
  name: string
}

export interface RegistryClaimCreate {
  action?: ('reserved' | 'purchased' | 'contributed' | 'pledged' | 'used_external_registry') | null
  amount_minor?: (number) | null
  claimer_email?: (string) | null
  claimer_name: string
  claimer_phone?: (string) | null
  message?: (string) | null
  quantity?: number
  reference?: (string) | null
  relationship?: (string) | null
  thank_you_channel?: ('email' | 'sms' | 'none') | null
}

export interface RegistryClaimOut {
  action?: string
  amount_minor?: (number) | null
  claimer_email?: (string) | null
  claimer_name: string
  claimer_phone?: (string) | null
  created_at?: (string) | null
  currency: string
  id: string
  item_id: string
  item_kind: string
  item_title: string
  message?: (string) | null
  quantity: number
  reference?: (string) | null
  relationship?: (string) | null
  thank_you_channel?: (string) | null
  thank_you_status?: string
}

export interface RegistryItemCreate {
  amount_minor?: (number) | null
  currency?: (string) | null
  description?: (string) | null
  external_url?: (string) | null
  image_url?: (string) | null
  kind?: 'item' | 'fund' | 'link'
  payment_instructions?: (string) | null
  quantity_wanted?: number
  sort_order?: number
  title: string
}

export interface RegistryItemOut {
  amount_minor?: (number) | null
  buy_url?: (string) | null
  claim_count?: number
  currency: string
  description?: (string) | null
  event_id: string
  external_url?: (string) | null
  giving_unavailable_reason?: (string) | null
  giving_url?: (string) | null
  id: string
  image_url?: (string) | null
  is_active: boolean
  kind: string
  payment_instructions?: (string) | null
  pledge_count?: number
  pledged_minor?: number
  quantity_wanted: number
  raised_minor?: number
  remaining?: (number) | null
  reserved_qty?: number
  sort_order: number
  title: string
}

export interface RegistryItemUpdate {
  amount_minor?: (number) | null
  currency?: (string) | null
  description?: (string) | null
  external_url?: (string) | null
  image_url?: (string) | null
  is_active?: (boolean) | null
  kind?: ('item' | 'fund' | 'link') | null
  payment_instructions?: (string) | null
  quantity_wanted?: (number) | null
  sort_order?: (number) | null
  title?: (string) | null
}

export interface RegistryPageOut {
  couples_name?: (string) | null
  event_name: string
  items?: (RegistryItemOut)[]
  registry_message?: (string) | null
}

export interface RegistrySettingsOut {
  registry_message?: (string) | null
  registry_token?: (string) | null
}

export interface RegistrySettingsUpdate {
  registry_message?: (string) | null
}

export interface RegistryUnfurlOut {
  amount_minor?: (number) | null
  currency?: (string) | null
  image_url?: (string) | null
  site_name?: (string) | null
  title?: (string) | null
}

export interface RegistryUnfurlRequest {
  url: string
}

export interface ReleaseRequest {
  title: string
}

export interface ReminderPreviewOut {
  body: string
  subject?: (string) | null
}

export interface ReminderPreviewRequest {
  body?: string
  channel: 'email' | 'sms' | 'whatsapp'
  sample_session_access?: 'conference_dinner' | 'conference_only'
  subject?: (string) | null
}

export interface ReminderRequest {
  org_id?: (string) | null
  user_ids: (string)[]
}

export interface ReminderSendNowRequest {
  confirmation_token: string
}

export interface ReminderTestSendRequest {
  body?: string
  channel: 'email' | 'sms' | 'whatsapp'
  sample_session_access?: 'conference_dinner' | 'conference_only'
  subject?: (string) | null
  to: string
  whatsapp_template_ref?: (string) | null
  whatsapp_template_vars?: (Record<string, string>) | null
}

export interface ReplyBody {
  attachment_id?: (string) | null
  body?: string
  request_id: string
}

export interface RequestIn {
  assignee_user_id?: (string) | null
  assignment_id?: (string) | null
  notes?: string
  priority?: 'low' | 'normal' | 'high'
  request_key: string
  table_id?: (string) | null
  title: string
  zone_id?: (string) | null
}

export interface ResolveIn {
  token: string
}

export interface ReviewChoice {
  note?: string
  reviewer_name: string
  template_id: string
}

export interface ReviewCreate {
  expires_days?: number
  template_ids: (string)[]
}

export interface ReviewIn {
  confirmed?: boolean
  expected_revision: number
  resolved_notes: (string)[]
}

export interface RevokeRequest {
  reason: string
}

export interface Row {
  email?: string
  first_name: string
  id?: (string) | null
  last_name: string
  phone?: string
  revision?: (string) | null
}

export interface RSVPConfirm {
  first_name: string
  id: string
  invite_token?: (string) | null
  last_name: string
  message?: string
  qr_token: string
  rsvp_status?: string
}

export interface RSVPInviteeSubmit {
  age_group?: (string) | null
  email?: (string) | null
  first_name?: string
  full_name?: string
  guest_type?: (string) | null
  is_junior?: boolean
  last_name?: string
  notes?: (string) | null
  phone?: (string) | null
  pickup_authorized_by_invitee_indices?: (number)[]
  relationship?: (string) | null
}

export interface RSVPQuestionCreate {
  is_required?: boolean
  options?: (string) | null
  question: string
  question_type?: 'text' | 'select' | 'boolean'
  sort_order?: number
}

export interface RSVPQuestionOut {
  id: string
  is_required: boolean
  options?: (string) | null
  question: string
  question_type: string
  sort_order: number
}

export interface RSVPQuestionUpdate {
  is_required?: (boolean) | null
  options?: (string) | null
  question?: (string) | null
  question_type?: ('text' | 'select' | 'boolean') | null
  sort_order?: (number) | null
}

export interface RSVPSubmit {
  answers?: Record<string, string>
  email?: (string) | null
  first_name: string
  invitees?: (RSVPInviteeSubmit)[]
  is_test?: boolean
  last_name: string
  phone?: (string) | null
  shipping_address?: (ShippingAddressUpdate) | null
  sizes?: Record<string, string>
  sms_consent?: boolean
  whatsapp_consent?: boolean
}

export interface RSVPTokenSubmit {
  answers?: Record<string, string>
  first_name?: (string) | null
  last_name?: (string) | null
  phone?: (string) | null
  shipping_address?: (ShippingAddressUpdate) | null
  sizes?: Record<string, string>
  sms_consent?: boolean
  status?: 'confirmed' | 'declined'
  whatsapp_consent?: boolean
}

export interface SaveForm {
  audience_kind?: 'everyone' | 'adults' | 'juniors'
  body: string
  conditions?: Record<string, unknown>
  expected_version?: (number) | null
  kind?: 'consent' | 'information'
  questions?: (Question)[]
  required?: boolean
  signer_policy?: 'adult_or_guardian' | 'guardian'
  step_id?: (string) | null
  timing?: 'before_arrival' | 'after_admission'
  title: string
  zone_id?: (string) | null
}

export interface SaveSettings {
  settings: SettingsPayload
  version: number
}

export interface ScanCheckoutRequest {
  guardian_guest_id?: (string) | null
  guardian_token?: (string) | null
}

export interface ScanIn {
  direction?: 'in' | 'out'
  guardian_guest_id?: (string) | null
  guardian_token?: (string) | null
  token: string
  zone_id?: (string) | null
}

export interface ScannerPresentation {
  admission_step_ids?: (string)[]
  attendance_step_ids?: Record<string, string>
  focused?: boolean
  revision: string
  zone_step_ids?: Record<string, (string)[]>
}

export interface ScanResult {
  eligibilities?: (Record<string, string>)[]
  experience_next_steps?: (ExperienceNextStepOut)[]
  guardian_candidates?: (Record<string, string>)[]
  guardian_name?: (string) | null
  guardian_verification_method?: (string) | null
  guest?: (GuestOut) | null
  guest_summary?: Record<string, (string) | null>
  message: string
  remaining_action_count?: number
  seat_number?: (string) | null
  station_action?: (Record<string, unknown>) | null
  status: string
  table_name?: (string) | null
}

export interface ScanZoneRequest {
  direction?: ('in' | 'out') | null
  guardian_guest_id?: (string) | null
  guardian_token?: (string) | null
  zone_id: string
}

export interface ScanZoneResult {
  denied?: boolean
  deny_reason?: (string) | null
  direction: string
  guardian_candidates?: (Record<string, string>)[]
  guardian_name?: (string) | null
  guardian_verification_method?: (string) | null
  guest_name: string
  journey_count?: number
  notifications?: Record<string, string>
  occupancy?: number
  seat_number?: (string) | null
  status: string
  table_name?: (string) | null
  ticket_type?: (string) | null
  zone_name: string
}

export interface ScheduledCommunicationCreate {
  anchor?: ('event_start' | 'event_end' | 'rsvp_deadline' | 'experience_step') | null
  anchor_step_id?: (string) | null
  audience_mode?: 'dynamic' | 'frozen'
  audience_type?: 'all' | 'not_invited' | 'not_responded' | 'confirmed' | 'declined' | 'waitlisted' | 'checked_in' | 'not_checked_in' | 'consent_incomplete'
  channels?: ('email' | 'sms' | 'mms' | 'whatsapp')[]
  communication_type: 'invitation' | 'rsvp_reminder' | 'event_reminder' | 'session_reminder' | 'feedback_request' | 'follow_up' | 'announcement' | 'consent_reminder'
  email_body?: (string) | null
  mms_body?: (string) | null
  mms_media_url?: (string) | null
  name: string
  offset_minutes?: (number) | null
  scheduled_at_local?: (string) | null
  sms_body?: (string) | null
  status?: 'draft' | 'scheduled' | 'paused'
  subject?: (string) | null
  trigger_type?: 'absolute' | 'relative'
  whatsapp_body?: (string) | null
  whatsapp_template_ref?: (string) | null
  whatsapp_template_vars?: (Record<string, string>) | null
}

export interface ScheduledCommunicationOut {
  anchor?: (string) | null
  anchor_step_id?: (string) | null
  audience_mode: string
  audience_type: string
  channels?: (string)[]
  claimed_at?: (string) | null
  communication_type: string
  created_at: string
  email_body?: (string) | null
  event_id: string
  id: string
  last_error?: (string) | null
  mms_body?: (string) | null
  mms_media_url?: (string) | null
  name: string
  offset_minutes?: (number) | null
  recipients_estimated?: number
  recipients_failed?: number
  recipients_sent?: number
  recipients_targeted?: number
  scheduled_at_local: string
  scheduled_for_utc: string
  sent_at?: (string) | null
  sms_body?: (string) | null
  status: string
  subject?: (string) | null
  timezone: string
  trigger_type: string
  updated_at: string
  whatsapp_body?: (string) | null
  whatsapp_template_ref?: (string) | null
  whatsapp_template_vars?: (Record<string, string>) | null
}

export interface ScheduledCommunicationUpdate {
  anchor?: ('event_start' | 'event_end' | 'rsvp_deadline' | 'experience_step') | null
  anchor_step_id?: (string) | null
  audience_mode?: ('dynamic' | 'frozen') | null
  audience_type?: ('all' | 'not_invited' | 'not_responded' | 'confirmed' | 'declined' | 'waitlisted' | 'checked_in' | 'not_checked_in' | 'consent_incomplete') | null
  channels?: (('email' | 'sms' | 'mms' | 'whatsapp')[]) | null
  communication_type?: ('invitation' | 'rsvp_reminder' | 'event_reminder' | 'session_reminder' | 'feedback_request' | 'follow_up' | 'announcement' | 'consent_reminder') | null
  email_body?: (string) | null
  mms_body?: (string) | null
  mms_media_url?: (string) | null
  name?: (string) | null
  offset_minutes?: (number) | null
  scheduled_at_local?: (string) | null
  sms_body?: (string) | null
  status?: ('draft' | 'scheduled' | 'paused' | 'cancelled') | null
  subject?: (string) | null
  trigger_type?: ('absolute' | 'relative') | null
  whatsapp_body?: (string) | null
  whatsapp_template_ref?: (string) | null
  whatsapp_template_vars?: (Record<string, string>) | null
}

export interface SeatAssignRequest {
  seat_number?: (string) | null
  table_id?: (string) | null
}

export interface SeatedIn {
  seated?: boolean
}

export interface SeatingTableCreate {
  capacity: number
  category?: (string) | null
  name: string
  service_section?: (string) | null
  sort_order?: (number) | null
}

export interface SeatingTableOut {
  assigned_count?: number
  capacity: number
  category?: (string) | null
  event_id: string
  id: string
  name: string
  pos_x?: (number) | null
  pos_y?: (number) | null
  rotation?: number
  service_section?: (string) | null
  shape?: string
  sort_order?: number
  updated_at?: (string) | null
}

export interface SelfCheckinConfig {
  geofence_enabled?: boolean
  latitude?: (number) | null
  longitude?: (number) | null
  lookup_enabled?: boolean
  party_enabled?: boolean
  radius_m?: number
}

export interface SelfCheckinGuest {
  id: string
  name: string
}

export interface SelfCheckinLocation {
  accuracy_m: number
  captured_at: string
  latitude: number
  longitude: number
}

export interface SelfCheckinLookupMatch {
  lookup_token: string
  name: string
}

export interface SelfCheckinLookupOut {
  matches?: (SelfCheckinLookupMatch)[]
  message?: (string) | null
}

export interface SelfCheckinPartyMember {
  admitted: boolean
  id: string
  name: string
}

export interface SelfCheckinPartyOut {
  members: (SelfCheckinPartyMember)[]
  viewer_id: string
}

export interface SelfCheckinPartyRequest {
  confirm_arrived?: boolean
  guest_ids?: (string)[]
  location?: (SelfCheckinLocation) | null
  token: string
}

export interface SelfCheckinRequest {
  location?: (SelfCheckinLocation) | null
}

export interface SelfCheckinResult {
  admitted_at?: (string) | null
  admitted_guest?: (string) | null
  guests?: (SelfCheckinGuest)[]
  location_required?: boolean
  lookup_enabled?: boolean
  message?: (string) | null
  name?: (string) | null
  party_enabled?: boolean
  personal_link_required?: boolean
  seat_number?: (string) | null
  seat_term?: (string) | null
  seating_term?: (string) | null
  status: string
  table_name?: (string) | null
  venue_name?: (string) | null
}

export interface SelfCheckinSearch {
  location?: (SelfCheckinLocation) | null
  query: string
}

export interface SendConsentCopyOut {
  ok: boolean
  sent_to: string
}

export interface SendingIn {
  enabled: boolean
}

export interface SendInvites {
  confirm: boolean
  recipients: (EmailContact)[]
}

export interface SessionDecisionUpdate {
  decision: 'allow' | 'block' | 'review'
  guest_ids: (string)[]
}

export interface SessionEntryOverride {
  reason: string
}

export interface SessionIn {
  date: string
  end_time: string
  expected_revision: number
  group?: (string) | null
  groups: (string)[]
  room?: string
  session_type?: string
  start_time: string
  title: string
}

export interface SessionRestrictionUpdate {
  restricted: boolean
}

export interface SessionSeatingUpdate {
  mode: 'default' | 'none' | 'event' | 'assigned'
}

export interface Settings {
  allow_edit?: boolean
  default_zone_ids?: ((string)[]) | null
  enabled?: boolean
  reset_pin?: boolean
}

export interface SettingsIn {
  expected_revision: number
  groups?: (GroupIn)[]
  practice_preview?: boolean
  sessions_required?: boolean
  workflow_id?: (string) | null
}

export interface SettingsPayload {
  enabled?: boolean
  handover?: string
  heading?: string
  intro?: string
  message?: string
  profiles?: (Profile)[]
  welcome?: string
}

export interface ShiftIn {
  channels: ('email' | 'sms' | 'whatsapp' | 'mms')[]
  classroom?: (string) | null
  consents?: ('email' | 'sms' | 'whatsapp' | 'mms')[]
  enabled?: boolean
  ends_at: string
  event_user_id: string
  exact_times?: (string)[]
  media_url?: (string) | null
  minutes_before?: (number)[]
  phone?: (string) | null
  repeat_every_minutes?: (number) | null
  repeat_from_minutes?: number
  request_id: string
  starts_at: string
  station: string
  version?: (number) | null
  whatsapp_template_ref?: (string) | null
  whatsapp_template_vars?: Record<string, string>
}

export interface ShipmentCreate {
  auto_add?: (boolean) | null
  collect_size?: boolean
  name: string
  notes?: (string) | null
  phase?: 'pre' | 'post'
  size_options?: ((string)[]) | null
  vendor_email?: (string) | null
  vendor_name?: (string) | null
  vendor_phone?: (string) | null
}

export interface ShipmentOut {
  auto_add?: boolean
  collect_size: boolean
  created_at?: (string) | null
  event_id: string
  id: string
  line_count?: number
  name: string
  notes?: (string) | null
  phase: string
  sent_at?: (string) | null
  share_token: string
  size_options?: ((string)[]) | null
  vendor_email?: (string) | null
  vendor_name?: (string) | null
  vendor_phone?: (string) | null
  viewed_at?: (string) | null
}

export interface ShipmentUpdate {
  auto_add?: (boolean) | null
  collect_size?: (boolean) | null
  name?: (string) | null
  notes?: (string) | null
  phase?: ('pre' | 'post') | null
  size_options?: ((string)[]) | null
  vendor_email?: (string) | null
  vendor_name?: (string) | null
  vendor_phone?: (string) | null
}

export interface ShippingAddressUpdate {
  ship_address1?: (string) | null
  ship_address2?: (string) | null
  ship_city?: (string) | null
  ship_country?: (string) | null
  ship_postal?: (string) | null
  ship_state?: (string) | null
}

export interface SignRequest {
  expected_email?: string
  expires_days?: number
  label: string
  slot: number
}

export interface SignSubmission {
  consent: boolean
  email?: string
  name: string
  strokes: (((unknown)[])[])[]
  title: string
}

export interface SocialLink {
  platform: string
  url: string
}

export interface SpeakerPageOut {
  event_name: string
  speakers?: (GuestSpeakerOut)[]
}

export interface SpeakerSettingsOut {
  speaker_show_before_rsvp?: boolean
  speaker_token?: (string) | null
}

export interface Start {
  page?: string
  site_slug?: (string) | null
}

export interface StateBody {
  status: string
}

export interface StepIn {
  date: string
  end_time: string
  expected_revision: number
  group?: (string) | null
  groups?: ((string)[]) | null
  room?: string
  start_time: string
  title: string
}

export interface StopNotifications {
  channel: 'sms' | 'whatsapp' | 'reminders'
}

export interface SubGroupCreate {
  description?: string
  join_policy?: 'closed' | 'request' | 'open'
  name: string
  rules?: string
  staff_only?: boolean
  visibility?: 'listed' | 'unlisted'
}

export interface SubGroupUpdate {
  archived?: (boolean) | null
  description?: (string) | null
  join_policy?: ('closed' | 'request' | 'open') | null
  name?: (string) | null
  rules?: (string) | null
  visibility?: ('listed' | 'unlisted') | null
}

export interface SubmitForm {
  accepted?: boolean
  answers?: Record<string, unknown>
  guardian_attestation?: boolean
  guest_id: string
  revision_id: string
  signer_name: string
}

export interface SubtaskCreate {
  title: string
}

export interface SubtaskOut {
  created_at: string
  id: string
  sort_order?: number
  status?: string
  task_id: string
  title: string
}

export interface SubtaskUpdate {
  status?: (string) | null
  title?: (string) | null
}

export interface SupportStaffAccessBody {
  enabled: boolean
}

export interface SyncBody {
  page_token?: (string) | null
}

export interface TableGroupCreate {
  description?: (string) | null
  name: string
  sort_order?: (number) | null
  table_ids?: ((string)[]) | null
  table_orders?: (Record<string, number>) | null
  tag?: (string) | null
}

export interface TableGroupOut {
  assigned_guest_count?: number
  description?: (string) | null
  event_id: string
  id: string
  name: string
  over_capacity?: boolean
  remaining_seats?: number
  seated_guest_count?: number
  sort_order?: number
  table_ids?: (string)[]
  tag: string
  total_seats?: number
}

export interface TableGroupTablesUpdate {
  table_ids?: (string)[]
}

export interface TableReport {
  capacity?: (number) | null
  checked_in?: number
  name: string
  seated?: number
  served?: number
}

export interface TagIdList {
  tag_ids?: (string)[]
}

export interface TaskActivityOut {
  body: string
  created_at: string
  id: string
  kind: string
  user_name?: (string) | null
}

export interface TaskAttachmentOut {
  content_type: string
  created_at: string
  filename: string
  id: string
  size_bytes: number
  task_id: string
  uploaded_by_name?: (string) | null
  url: string
}

export interface TaskCommentCreate {
  body: string
}

export interface TaskCreate {
  assignee_user_id?: (string) | null
  due_date?: (string) | null
  notes?: (string) | null
  planner_milestone_id?: (string) | null
  planner_vendor_id?: (string) | null
  priority?: 'low' | 'normal' | 'high'
  sort_order?: (number) | null
  title: string
}

export interface TaskOut {
  assignee_name?: (string) | null
  assignee_user_id?: (string) | null
  completed_at?: (string) | null
  created_at: string
  due_date?: (string) | null
  event_id: string
  id: string
  notes?: (string) | null
  overdue?: boolean
  planner_milestone_id?: (string) | null
  planner_vendor_id?: (string) | null
  priority?: string
  sort_order?: number
  status?: string
  title: string
  updated_at: string
}

export interface TemplateIn {
  audience: 'parent' | 'volunteer'
  body: string
  id: string
  subject: string
  title: string
}

export interface TemplatePreviewRequest {
  email_body?: (string) | null
  mms_body?: (string) | null
  sms_body?: (string) | null
  subject?: (string) | null
  whatsapp_body?: (string) | null
  whatsapp_template_ref?: (string) | null
  whatsapp_template_vars?: (Record<string, string>) | null
}

export interface TemplateSave {
  active?: boolean
  design?: Record<string, unknown>
  eligibility?: Record<string, unknown>
  name: string
}

export interface TemplateTestSendRequest {
  channel: string
  email_body?: (string) | null
  mms_body?: (string) | null
  sms_body?: (string) | null
  subject?: (string) | null
  to: string
  whatsapp_body?: (string) | null
  whatsapp_template_ref?: (string) | null
  whatsapp_template_vars?: (Record<string, string>) | null
}

export interface TicketDeliveryStatusLookup {
  event_id: string
  orders: (TicketDeliveryStatusOrder)[]
}

export interface TicketDeliveryStatusOrder {
  buyer_email: string
  email_enabled?: boolean
  id: string
  queued_after?: (string) | null
}

export interface TicketSalesReportDelivery {
  csv_content: string
  filename?: string
  html_body: string
  recipient: string
  subject: string
}

export interface TicketTypeCreate {
  allowed_zone_ids?: ((string)[]) | null
  capacity?: (number) | null
  color?: (string) | null
  description?: (string) | null
  name: string
  sort_order?: number
}

export interface TicketTypeOut {
  allowed_zone_ids?: ((string)[]) | null
  assigned_count?: number
  capacity?: (number) | null
  color?: (string) | null
  description?: (string) | null
  event_id: string
  id: string
  is_active: boolean
  name: string
  sort_order: number
}

export interface TicketTypeUpdate {
  allowed_zone_ids?: ((string)[]) | null
  capacity?: (number) | null
  color?: (string) | null
  description?: (string) | null
  is_active?: (boolean) | null
  name?: (string) | null
  sort_order?: (number) | null
}

export interface TicketView {
  event?: (EventBrief) | null
  guest?: (GuestOut) | null
  guest_choices?: Record<string, Record<string, unknown>>
  menu_categories?: (MenuCategoryOut)[]
  menu_locked?: boolean
  partner?: (PartnerInfo) | null
  seat_number?: (string) | null
  status: string
  table_name?: (string) | null
}

export interface TrialRequestCreate {
  contact_name: string
  event_name?: (string) | null
  guest_count?: (number) | null
  phone?: (string) | null
  use_case?: (string) | null
}

export interface TrialRequestOut {
  contact_name: string
  created_at: string
  event_name?: (string) | null
  guest_count?: (number) | null
  id: string
  org_id: string
  org_name?: (string) | null
  phone?: (string) | null
  requester_email?: (string) | null
  resolution_note?: (string) | null
  resolved_at?: (string) | null
  status: string
  use_case?: (string) | null
}

export interface TrialResolve {
  action: 'approve' | 'decline'
  add_credits?: (number) | null
  event_id?: (string) | null
  note?: (string) | null
  tier?: (string) | null
}

export interface Unlock {
  pin: string
}

export interface UserOut {
  created_at: string
  email: string
  id: string
  is_org_admin?: boolean
  is_platform_superadmin?: boolean
  is_support_agent?: boolean
  name: string
  redesign_cohort?: string
  role: string
}

export interface ValidationError {
  ctx?: Record<string, unknown>
  input?: unknown
  loc: (string | number)[]
  msg: string
  type: string
}

export interface VendorPageOut {
  collect_size?: boolean
  event_name: string
  lines?: (GuestShipmentOut)[]
  notes?: (string) | null
  phase: string
  shipment_name: string
  vendor_name?: (string) | null
}

export interface Version {
  confirm_paid_channels?: boolean
  quoted_credit_units?: (number) | null
  revision: number
  send_at?: (string) | null
  send_fold?: (0 | 1) | null
}

export interface WaitlistOfferDelivery {
  email: string
  expires_at: string
  name: string
  offer_url: string
  reminder?: boolean
  ticket_name: string
}

export interface WalkInRegister {
  email?: (string) | null
  first_name: string
  last_name?: (string) | null
  phone?: (string) | null
  table_group_id?: (string) | null
}

export interface WebhookDeliveryOut {
  attempt_count: number
  created_at: string
  delivered_at?: (string) | null
  event_type: string
  id: string
  last_error?: (string) | null
  status: string
}

export interface WebhookEndpointCreate {
  event_types: (string)[]
  url: string
}

export interface WebhookEndpointCreated {
  created_at: string
  event_types: (string)[]
  id: string
  is_active: boolean
  secret: string
  url: string
}

export interface WebhookEndpointOut {
  created_at: string
  event_types: (string)[]
  id: string
  is_active: boolean
  url: string
}

export interface WhatsAppTemplateSubmissionCheckoutOut {
  provider: string
  url: string
}

export interface WhatsAppTemplateSubmissionCreate {
  body: string
  category?: 'UTILITY' | 'MARKETING' | 'AUTHENTICATION'
  name: string
  sample_values?: Record<string, string>
}

export interface WhatsAppTemplateSubmissionOut {
  bird_project_id?: (string) | null
  body: string
  category: string
  created_at: string
  id: string
  is_shared: boolean
  max_retries: number
  name: string
  platform_name: string
  reject_reason?: (string) | null
  retry_count: number
  sample_values: Record<string, string>
  status: string
  updated_at: string
  variables: (string)[]
}

export interface WhatsAppTemplateSubmissionRetry {
  body: string
  category: 'UTILITY' | 'MARKETING' | 'AUTHENTICATION'
  sample_values?: Record<string, string>
}

export interface ZoneCreate {
  capacity?: (number) | null
  description?: (string) | null
  direction_mode?: 'both' | 'entry' | 'exit'
  name: string
  sort_order?: number
}

export interface ZoneOccupancy {
  capacity?: (number) | null
  inside: number
  name: string
}

export interface ZoneOut {
  capacity?: (number) | null
  description?: (string) | null
  direction_mode: string
  event_id: string
  id: string
  is_active: boolean
  name: string
  occupancy?: number
  sort_order: number
}

export interface ZoneUpdate {
  capacity?: (number) | null
  description?: (string) | null
  direction_mode?: ('both' | 'entry' | 'exit') | null
  is_active?: (boolean) | null
  name?: (string) | null
  sort_order?: (number) | null
}
