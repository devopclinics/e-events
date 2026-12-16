import TeamGroupsPanel from '../components/TeamGroupsPanel'
import StaffAccessProfile from '../components/StaffAccessProfile'
import StaffAccessGuide from '../components/StaffAccessGuide'
import { STAFF_FEATURES } from '../lib/staffFeatures'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import RedesignShell, { Icon, ConfirmDialog } from './redesign/RedesignShell'
import { LoadingSkeleton, ErrorRetryState, EmptyState } from './redesign/RedesignPrimitives'
import { useCurrentEvent } from '../hooks/useCurrentEvent'
import { useEventDetails } from '../hooks/useEventDetails'
import { useTasks } from '../hooks/useEventResources'
import { api } from '../api'
import './TeamRedesignPage.css'

// ── Team, Tasks, My Tasks — wired to real data/mutations ───────────────
// Assigning/removing team members and creating/updating/deleting tasks all
// hit the real API (frontend/src/api.js) and refetch from the server after
// a confirmed mutation rather than locally patching state, so this page
// never shows success before the server actually confirms it, and never
// silently clobbers a concurrent change. Per-member permission toggles
// (role/access-level/guest-access/permission chips/scanner sections),
// org-role changes, invite-teammate actions, subtasks, attachments, and task
// activity also use the existing server contracts.

const ROLE_LABEL = { staff: 'Staff', manager: 'Event manager' }
const EVENT_ROLE_OPTIONS = ['staff', 'manager']
const ACCESS_LEVEL_OPTIONS = ['edit', 'view']
const GUEST_ACCESS_OPTIONS = ['none', 'view', 'manage']
const ORG_ROLE_OPTIONS = ['owner', 'admin', 'staff']

const PERMS = [
  { key: 'seats', label: 'Seats', icon: 'chair' },
  { key: 'menu', label: 'Menu', icon: 'card' },
  { key: 'dashboard', label: 'Dashboard', icon: 'barchart' },
]
const PLANNER_PERMS = [
  { key: 'can_manage_planner_tasks', label: 'Tasks' },
  { key: 'can_manage_planner_budget', label: 'Budget' },
  { key: 'can_manage_planner_vendors', label: 'Vendors' },
  { key: 'can_manage_planner_documents', label: 'Documents' },
  { key: 'can_manage_planner_runsheet', label: 'Runsheet' },
]

const STATUS_LABEL = { open: 'Open', in_progress: 'In progress', done: 'Done' }
const BOARD_COLUMNS = ['open', 'in_progress', 'done']
const BOARD_TITLE = { open: 'Open', in_progress: 'In Progress', done: 'Done' }



function fmtDate(due) {
  if (!due) return null
  return new Date(due).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
}

function initialsOf(name) {
  if (!name) return '?'
  const parts = name.trim().split(/\s+/)
  const s = (parts[0]?.[0] || '') + (parts[1]?.[0] || '')
  return (s || name[0] || '?').toUpperCase()
}

// Stable-ish color variant for an event tag, since real tasks don't carry
// the mock's `evClass` field — just spread events across the 3 existing tag colors.
function evTagClass(eventId) {
  const classes = ['a', 'b', 'c']
  let hash = 0
  for (const ch of String(eventId || '')) hash = (hash * 31 + ch.charCodeAt(0)) % 997
  return classes[hash % classes.length]
}

function permOn(m, key) {
  if (key === 'seats') return !!m.can_reassign_seats
  if (key === 'menu') return !!m.can_manage_menu
  if (key === 'dashboard') return !!m.can_view_dashboard
  return false
}

function guestAccessOf(m) {
  if (m.feature_permissions != null) return m.feature_permissions.guests === 'manage' && m.event_role === 'manager' && m.access_level === 'view' ? 'view' : m.feature_permissions.guests || 'none'
  if (m.event_role === 'manager' && m.access_level === 'view') return 'view'
  if (m.can_manage_guests) return 'manage'
  if (m.can_view_guests) return 'view'
  return 'none'
}

function TaskDetailPanel({ task, onClose, notify }) {
  const [attachments, setAttachments] = useState([])
  const [subtasks, setSubtasks] = useState([])
  const [activity, setActivity] = useState([])
  const [subtaskTitle, setSubtaskTitle] = useState('')
  const [comment, setComment] = useState('')
  const [busy, setBusy] = useState(false)

  async function loadDetails() {
    if (!task) return
    try {
      const [nextAttachments, nextSubtasks, nextActivity] = await Promise.all([
        api.listTaskAttachments(task.event_id, task.id),
        api.listSubtasks(task.event_id, task.id),
        api.listTaskActivity(task.event_id, task.id),
      ])
      setAttachments(nextAttachments); setSubtasks(nextSubtasks); setActivity(nextActivity)
    } catch (e) { notify(e.message || 'Task details could not be loaded', true) }
  }
  useEffect(() => { loadDetails() }, [task?.id, task?.event_id])
  if (!task) return null
  const due = fmtDate(task.due_date)
  return (
    <div className="tm-detail-backdrop" onClick={onClose}>
      <div className="rr-panel tm-detail" onClick={(e) => e.stopPropagation()}>
        <div className="rd-panel-head tm-detail-head">
          <div>
            <h3>{task.title}</h3>
            <p>
              Assigned to {task.assignee_name || 'Unassigned'}
              {due ? ` · Due ${due}` : ''}
            </p>
          </div>
          <button className="rr-link-btn" onClick={onClose}>Close ✕</button>
        </div>
        <div className="rd-panel-body">
          <div className="tm-detail-section">
            <div className="tm-detail-section-head"><Icon name="file" size={13} /> Attachments</div>
            {attachments.map((a) => (
              <div className="tm-attachment-row" key={a.id}>
                <span>{a.filename || a.name}</span><span className="rd-rowlink">{a.size_bytes ? `${Math.ceil(a.size_bytes / 1024)} KB` : ''}</span>
                <button className="rr-link-btn gr-danger-link" onClick={async () => {
                  try { await api.deleteTaskAttachment(task.event_id, task.id, a.id); await loadDetails(); notify('Attachment removed') }
                  catch (e) { notify(e.message || 'Attachment could not be removed', true) }
                }}>Remove</button>
              </div>
            ))}
            <input type="file" disabled={busy} onChange={async (e) => {
              const file = e.target.files?.[0]
              if (!file) return
              setBusy(true)
              try { await api.uploadTaskAttachment(task.event_id, task.id, file); await loadDetails(); notify(`${file.name} uploaded`) }
              catch (error) { notify(error.message || 'Attachment upload failed', true) }
              finally { setBusy(false); e.target.value = '' }
            }} />
          </div>

          <div className="tm-detail-section">
            <div className="tm-detail-section-head"><Icon name="check" size={13} /> Subtasks</div>
            {subtasks.map((s) => (
              <label className="tm-subtask-row" key={s.id}>
                <input type="checkbox" checked={s.status === 'done'} onChange={async (e) => {
                  try { await api.updateSubtask(task.event_id, task.id, s.id, { status: e.target.checked ? 'done' : 'open' }); await loadDetails() }
                  catch (error) { notify(error.message || 'Subtask could not be updated', true) }
                }} />
                <span className={s.status === 'done' ? 'tm-subtask-done' : ''}>{s.title}</span>
              </label>
            ))}
            {subtasks.length === 0 && <p className="rd-rowlink">No subtasks yet.</p>}
            <div className="rd-row2"><input className="rr-input" value={subtaskTitle} placeholder="New subtask" onChange={(e) => setSubtaskTitle(e.target.value)} /><button className="rr-btn secondary" disabled={!subtaskTitle.trim()} onClick={async () => {
              try { await api.createSubtask(task.event_id, task.id, subtaskTitle.trim()); setSubtaskTitle(''); await loadDetails(); notify('Subtask added') }
              catch (e) { notify(e.message || 'Subtask could not be added', true) }
            }}><Icon name="plus" size={11} /> Add</button></div>
          </div>

          <div className="tm-detail-section">
            <div className="tm-detail-section-head"><Icon name="clock" size={13} /> Activity</div>
            {activity.length === 0 && <p className="rd-rowlink">No activity yet.</p>}
            {activity.map((a) => (
              <div className="tm-activity-row" key={a.id}><strong>{a.user_name || 'Festio'}</strong> {a.body || a.kind} <span>{a.created_at ? new Date(a.created_at).toLocaleString() : ''}</span></div>
            ))}
            <div className="rd-row2" style={{ marginTop: 8 }}>
              <input className="rr-input" value={comment} placeholder="Add a comment…" style={{ marginBottom: 0 }} onChange={(e) => setComment(e.target.value)} />
              <button className="rr-btn secondary" disabled={!comment.trim()} onClick={async () => {
                try { await api.addTaskComment(task.event_id, task.id, comment.trim()); setComment(''); await loadDetails(); notify('Comment posted') }
                catch (e) { notify(e.message || 'Comment could not be posted', true) }
              }}>Post</button>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

function TaskCard({ task, showEvent, onOpen }) {
  const due = fmtDate(task.due_date)
  return (
    <button type="button" className="tm-card" onClick={() => onOpen(task)}>
      {showEvent && task.event_name && <span className={`tm-ev-tag ${evTagClass(task.event_id)}`}>{task.event_name}</span>}
      <span className="tm-card-title">{task.title}</span>
      <span className="tm-card-meta">
        <span className="rd-who"><span className="dot">{initialsOf(task.assignee_name)}</span>{task.assignee_name || 'Unassigned'}</span>
        {due && <span className={task.overdue ? 'tm-overdue' : ''}>{due}</span>}
      </span>
    </button>
  )
}

function TaskBoard({ tasks, showEvent, onOpen }) {
  return (
    <div className="tm-board">
      {BOARD_COLUMNS.map((col) => {
        const inCol = tasks.filter((t) => t.status === col)
        return (
          <div className="tm-board-col" key={col}>
            <div className="tm-board-col-head"><span>{BOARD_TITLE[col]}</span><b>{inCol.length}</b></div>
            {inCol.map((t) => <TaskCard key={t.id} task={t} showEvent={showEvent} onOpen={onOpen} />)}
            {inCol.length === 0 && <span className="tm-board-empty">No tasks</span>}
          </div>
        )
      })}
    </div>
  )
}

function TaskTable({ tasks, showEvent, onOpen, onStatusChange, onEdit, onDelete, busyId }) {
  return (
    <table className="rr-table">
      <thead>
        <tr>
          <th>Task</th>
          {showEvent && <th>Event</th>}
          <th>Assignee</th>
          <th>Due</th>
          <th>Status</th>
          <th />
        </tr>
      </thead>
      <tbody>
        {tasks.map((t) => {
          const due = fmtDate(t.due_date)
          return (
            <tr key={t.id}>
              <td>
                <button type="button" className="tm-tasklink" onClick={() => onOpen(t)}>{t.title}</button>
              </td>
              {showEvent && <td>{t.event_name && <span className={`tm-ev-tag ${evTagClass(t.event_id)}`}>{t.event_name}</span>}</td>}
              <td><span className="rd-who"><span className="dot">{initialsOf(t.assignee_name)}</span>{t.assignee_name || 'Unassigned'}</span></td>
              <td className={t.overdue ? 'tm-overdue' : ''}>{due || '—'}</td>
              <td>
                <select
                  className="rr-select gr-inline-select tm-status-select"
                  value={t.status}
                  disabled={busyId === t.id}
                  aria-label={`Status for ${t.title}`}
                  onChange={(e) => onStatusChange(t, e.target.value)}
                >
                  <option value="open">Open</option>
                  <option value="in_progress">In progress</option>
                  <option value="done">Done</option>
                </select>
              </td>
              <td className="gr-actions">
                {onEdit && <button className="rr-link-btn" onClick={() => onEdit(t)}>Edit</button>}
                {onDelete && <button className="rr-link-btn gr-danger-link" onClick={() => onDelete(t)}>Delete</button>}
              </td>
            </tr>
          )
        })}
        {tasks.length === 0 && (
          <tr><td colSpan={showEvent ? 6 : 5} style={{ textAlign: 'center', padding: '18px 8px', color: 'var(--faint)' }}>No tasks match this filter.</td></tr>
        )}
      </tbody>
    </table>
  )
}

function TeamTab({ eventId, notify, onRequestDelete, canManageAccess, canManageTeam = canManageAccess }) {
  const [profiles,setProfiles] = useState([])
  const [profilesError,setProfilesError] = useState('')
  const [accessBusy,setAccessBusy] = useState(false)
  const [inviteProfile,setInviteProfile] = useState('team_member')
  const [members, setMembers] = useState(null)
  const [membersError, setMembersError] = useState('')
  const [orgMembers, setOrgMembers] = useState(null)
  const [groups, setGroups] = useState([])
  const [assignUserId, setAssignUserId] = useState('')
  const [assigning, setAssigning] = useState(false)
  const [assignError, setAssignError] = useState('')
  const [orgRoles, setOrgRoles] = useState({})

  const [inviteEmail, setInviteEmail] = useState('')
  const [inviting, setInviting] = useState(false)
  const [resending, setResending] = useState('')
  const [inviteRole, setInviteRole] = useState('staff')
  const [confirmInvite, setConfirmInvite] = useState(null)
  const [memberSearch, setMemberSearch] = useState('')
  const [roleFilter, setRoleFilter] = useState('all')
  const [editingMemberId, setEditingMemberId] = useState('')
  const [invitePanelOpen, setInvitePanelOpen] = useState(false)
  const [orgDirectoryOpen, setOrgDirectoryOpen] = useState(false)

  function loadMembers() {
    if (!eventId) return
    setMembersError('')
    return api.listMembers(eventId).then(setMembers).catch((e) => { setMembersError(e.message); setMembers([]) })
  }
  function loadOrgMembers() {
    if (!eventId) return
    api.listOrgMembers(eventId).then((oms) => {
      setOrgMembers(oms)
      setOrgRoles(Object.fromEntries(oms.map((m) => [m.user.id, m.role])))
    }).catch(() => setOrgMembers([]))
  }

  useEffect(() => {
    if (!eventId) { setMembers(null); setOrgMembers(null); return }
    setMembers(null)
    loadMembers()
    if (canManageTeam) loadOrgMembers()
    else setOrgMembers([])
    api.listTableGroups(eventId).then(setGroups).catch(() => setGroups([]))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [eventId, canManageTeam])

  useEffect(()=>{let alive=true;setProfiles([]);setProfilesError('');if(canManageAccess&&eventId&&api.listStaffAccessProfiles)api.listStaffAccessProfiles(eventId).then(rows=>{if(alive)setProfiles(rows)}).catch(()=>{if(alive)setProfilesError('Event roles could not be loaded. Retry opening this editor. Existing access is unchanged.')});return()=>{alive=false}},[eventId,canManageAccess])

  const assignedIds = new Set((members || []).map((m) => m.user.id))
  const unassigned = (orgMembers || []).map((om) => om.user).filter((u) => !assignedIds.has(u.id))

  async function assign() {
    if (!assignUserId) return
    setAssigning(true); setAssignError('')
    try {
      const assigned = await api.assignMember(eventId, assignUserId)
      await loadMembers()
      setAssignUserId('')
      if(canManageAccess&&assigned?.id){setEditingMemberId(assigned.id);setInvitePanelOpen(false)}
      notify('Member assigned. Choose their event role in Edit access.')
    } catch (e) {
      setAssignError(e.message)
    } finally {
      setAssigning(false)
    }
  }

  function requestRemove(m) {
    onRequestDelete({
      title: 'Remove team member',
      message: `Remove ${m.user.name} from this event? They will lose access immediately.`,
      confirmLabel: 'Remove',
      run: async () => {
        await api.removeMember(eventId, m.user.id)
        await loadMembers()
        notify(`${m.user.name} removed from the team.`)
      },
    })
  }

  async function inviteAndAssign(email, role, accessProfile) {
    const orgMember = await api.inviteOrgMember(eventId, { email, role: 'staff', ...(accessProfile ? {access_profile:accessProfile} : {}) })
    if (!accessProfile && !assignedIds.has(orgMember.user.id)) await api.assignMember(eventId, orgMember.user.id)
    if (!accessProfile && role === 'manager') await api.updateMemberPermissions(eventId, orgMember.user.id, { event_role: 'manager' })
    await Promise.all([loadMembers(), loadOrgMembers()])
    return orgMember
  }

  async function sendInvite() {
    if (!inviteEmail.trim()) { notify('Enter an email to send an invite'); return }
    if(canManageAccess&&!profiles.length){notify('Wait for event roles to load before inviting.',true);return}
    setConfirmInvite({ email: inviteEmail.trim(), role: inviteRole, accessProfile:canManageAccess?inviteProfile:null })
  }

  async function confirmInviteAnyway() {
    if (inviting) return
    setInviting(true)
    try {
      const result = await inviteAndAssign(confirmInvite.email, confirmInvite.role, confirmInvite.accessProfile)
      const accepted = result.invite_email_status === 'accepted'
      notify(accepted ? `${confirmInvite.email} added. Invitation email accepted for sending; inbox delivery is not yet confirmed.` : `${confirmInvite.email} added, but the invitation email could not be sent. Use Send invitation email on their team card to retry.`, !accepted)
      setConfirmInvite(null)
      setInviteEmail('')
    } catch (e) { notify(e.message || 'Teammate could not be added', true) }
    finally { setInviting(false) }
  }

  async function updatePermissions(member, patch, message) {
    if(accessBusy)return false
    setAccessBusy(true)
    try {
      // member.updated_at reflects the row this click was made from, so a
      // second admin's concurrent edit to the same member is rejected
      // instead of silently overwritten.
      await api.updateMemberPermissions(eventId, member.user.id, patch, member.updated_at)
      await loadMembers()
      notify(message)
      return true
    } catch (e) {
      if (e.status === 409 && /changed by another|permissions were changed/i.test(e.message || '')) {
        await loadMembers()
        notify('Changed by another operator — refreshed with the latest permissions.', true)
      } else {
        notify(e.message || 'Permissions could not be updated', true)
      }
      return false
    } finally {setAccessBusy(false)}
  }

  async function updateSections(member, ids) {
    try {
      await api.setMemberSections(eventId, member.user.id, ids)
      await loadMembers()
      notify(`${member.user.name}'s scanner sections updated`)
    } catch (e) { notify(e.message || 'Scanner sections could not be updated', true) }
  }

  const filteredMembers = (members || []).filter((member) => {
    const query = memberSearch.trim().toLowerCase()
    const role = member.event_role || 'staff'
    return (roleFilter === 'all' || role === roleFilter)
      && (!query || `${member.user.name || ''} ${member.user.email || ''}`.toLowerCase().includes(query))
  })
  const editingMember = (members || []).find((member) => member.id === editingMemberId)
  const managerCount = (members || []).filter((member) => (member.event_role || 'staff') === 'manager').length
  const guestManagers = (members || []).filter((member) => guestAccessOf(member) === 'manage').length
  const scopedMembers = (members || []).filter((member) => (member.section_group_ids || []).length > 0).length

  return (
    <div className="tm-directory-page">
      {!eventId ? (
        <EmptyState icon="calendar" title="No event selected" message="Choose an event from the top bar to manage its team." />
      ) : members === null ? (
        <LoadingSkeleton rows={4} variant="table" />
      ) : membersError ? (
        <ErrorRetryState message={membersError} onRetry={loadMembers} />
      ) : (
        <>
          {canManageAccess&&<TeamGroupsPanel eventId={eventId} domain="event" people={(members||[]).map(m=>({event_user_id:m.id,name:m.user.name,email:m.user.email,phone:m.user.phone}))} onUpdated={loadMembers}/>}
          <StaffAccessGuide canManageAccess={canManageAccess} onOpenDirectory={() => {setOrgDirectoryOpen(true); requestAnimationFrame(() => document.getElementById('team-organization-directory')?.scrollIntoView({behavior:'smooth',block:'start'}))}} onAddTeammate={() => setInvitePanelOpen(true)} />
          <div className="tm-directory-summary">
            <div><Icon name="team" size={15}/><strong>{members.length}</strong><span>Event team</span></div>
            <div><Icon name="shield" size={15}/><strong>{managerCount}</strong><span>Event managers</span></div>
            <div><Icon name="users" size={15}/><strong>{guestManagers}</strong><span>Guest managers</span></div>
            <div><Icon name="grid" size={15}/><strong>{scopedMembers}</strong><span>Section scoped</span></div>
          </div>

          <div className="rr-panel tm-directory-toolbar">
            <div className="rd-search"><Icon name="search" size={13}/><input value={memberSearch} onChange={(event) => setMemberSearch(event.target.value)} placeholder="Search team by name or email…"/></div>
            <div className="rd-seg">
              <button className={roleFilter === 'all' ? 'on' : ''} onClick={() => setRoleFilter('all')}>All</button>
              <button className={roleFilter === 'manager' ? 'on' : ''} onClick={() => setRoleFilter('manager')}>Managers</button>
              <button className={roleFilter === 'staff' ? 'on' : ''} onClick={() => setRoleFilter('staff')}>Staff</button>
            </div>
            {canManageTeam && <button className="rr-btn primary" onClick={() => setInvitePanelOpen((value) => !value)}><Icon name="plus" size={13}/> Add teammate</button>}
          </div>

          {canManageTeam && invitePanelOpen && <div className="tm-add-grid">
            <div className="rd-panel">
              <div className="rd-panel-head"><h3>Invite teammate</h3><p>Add a new person by email</p></div>
              <div className="rd-panel-body">
                {confirmInvite ? <div className="tm-noaccount-confirm"><p><b>{confirmInvite.email}</b> will receive a team invitation. They can sign in with this email, or create an account using it.</p><div className="rd-row2"><button className="rr-btn secondary" onClick={() => setConfirmInvite(null)}>Cancel</button><button className="rr-btn primary" disabled={inviting} onClick={confirmInviteAnyway}>{inviting ? 'Sending…' : 'Send invitation'}</button></div></div> : <>
                  <label className="rd-field-label">Email address</label><input className="rd-field" type="email" placeholder="name@example.com" value={inviteEmail} onChange={(e) => setInviteEmail(e.target.value)}/>
                  {canManageAccess ? <><label className="rd-field-label">Event role</label><select className="rr-select" value={inviteProfile} disabled={!profiles.length} onChange={e=>setInviteProfile(e.target.value)}>{profiles.map(p=><option key={p.id} value={p.id}>{p.label}</option>)}</select><p className="tm-invite-note">{profiles.find(p=>p.id===inviteProfile)?.description}</p><p className="tm-invite-note">Existing teammates keep their current permissions. Change them using Edit access.</p>{profilesError&&<p role="alert">{profilesError}</p>}</> : <p>New teammates start without feature access. Ask an organization administrator to choose their event role.</p>}
                  <button className="rr-btn primary" style={{ width: '100%', justifyContent: 'center', marginTop: 8 }} onClick={sendInvite}><Icon name="send" size={13}/> Send invite</button>
                </>}
              </div>
            </div>
            <div className="rd-panel">
              <div className="rd-panel-head"><h3>Assign organization member</h3><p>Use someone who already has an account</p></div>
              <div className="rd-panel-body">
                {orgMembers === null ? <LoadingSkeleton rows={2}/> : unassigned.length === 0 ? <p className="rd-rowlink">Every organization member is already on this event.</p> : <>
                  <select className="rr-select" value={assignUserId} onChange={(e) => { setAssignUserId(e.target.value); setAssignError('') }}><option value="">Choose a teammate…</option>{unassigned.map((user) => <option key={user.id} value={user.id}>{user.name} · {user.email}</option>)}</select>
                  {assignError && <p className="rp-field-error">{assignError}</p>}
                  <button className="rr-btn secondary" style={{ width: '100%', justifyContent: 'center', marginTop: 8 }} disabled={assigning || !assignUserId} onClick={assign}>{assigning ? 'Assigning…' : 'Assign to event'}</button>
                </>}
                <p className="tm-invite-note"><Icon name="info" size={11}/> Use one account per staff member to preserve audit history.</p>
              </div>
            </div>
          </div>}

          {members.length === 0 ? <EmptyState icon="team" title="No members yet" message="Use Add teammate to build this event's team." /> : (
            <div className={`tm-directory-layout ${editingMember ? 'has-editor' : ''}`}>
              <div className="tm-member-grid">
                {filteredMembers.map((member) => {
                  const eventRole = member.event_role || 'staff'
                  const accessProfile = profiles.find(p=>p.event_role===eventRole&&p.access_level===(member.access_level||'edit')&&member.feature_permissions!=null&&JSON.stringify(Object.entries(p.feature_permissions).sort())===JSON.stringify(Object.entries(member.feature_permissions).sort()))
                  const guestAccess = guestAccessOf(member)
                  const sections = member.section_group_ids || []
                  const enabledPerms = PERMS.filter((permission) => permOn(member, permission.key))
                  return <article className={`rr-panel tm-member-card ${editingMember?.id === member.id ? 'active' : ''}`} key={member.id}>
                    <div className="tm-member-card-head">
                      <span className="tm-member-avatar">{initialsOf(member.user.name)}</span>
                      <div><h3>{member.user.name}</h3><span>{member.user.email}</span>{member.team_groups?.length>0&&<small className="fg-roster-groups">{member.team_groups.map(g=>`${g.name} · ${g.kind}`).join(' / ')}</small>}</div>
                      <span className={`tm-role ${eventRole}`}>{accessProfile?.label || (member.feature_permissions != null ? 'Custom access' : eventRole === 'manager' ? 'Manager' : 'Staff')}</span>
                    </div>
                    <div className="tm-member-access">
                      <span><Icon name="users" size={11}/> Guests: <b>{guestAccess === 'none' ? 'No access' : guestAccess === 'view' ? 'View' : 'Manage'}</b></span>
                      <span><Icon name="grid" size={11}/> Scanner: <b>{member.feature_permissions != null && !member.feature_permissions.scanner ? 'No access' : sections.length ? `${sections.length} section${sections.length === 1 ? '' : 's'}` : 'All sections'}</b></span>
                    </div>
                    <div className="tm-member-capabilities">
                      {member.feature_permissions != null ? Object.entries(member.feature_permissions).slice(0,3).map(([key,level])=><span key={key}>{STAFF_FEATURES.find(([id])=>id===key)?.[1]||key} · {level}</span>) : enabledPerms.map((permission) => <span key={permission.key}><Icon name={permission.icon} size={10}/>{permission.label}</span>)}
                      {member.feature_permissions != null && Object.keys(member.feature_permissions).length > 3 && <span>+{Object.keys(member.feature_permissions).length-3} more tools · Edit access to review</span>}
                      {member.feature_permissions != null && !Object.keys(member.feature_permissions).length ? <span className="muted">No features enabled</span> : member.feature_permissions == null && !enabledPerms.length && <span className="muted">Existing role permissions</span>}
                    </div>
                    <div className="tm-member-card-actions">
                      <button className="rr-btn secondary" disabled={!canManageAccess} onClick={() => setEditingMemberId(editingMember?.id === member.id ? '' : member.id)}>{editingMember?.id === member.id ? 'Close settings' : 'Edit access'}</button>
                      <button className="rr-btn secondary" disabled={!canManageTeam || !!resending} onClick={async () => {
                        setResending(member.user.id)
                        try {
                          const result = await api.resendTeamInvitation(eventId, member.user.id)
                          const accepted = result.invite_email_status === 'accepted'
                          notify(accepted ? `Invitation email to ${member.user.email} accepted for sending; inbox delivery is not yet confirmed.` : 'Invitation email could not be sent. Please try again or contact support.', !accepted)
                        } catch (e) { notify(e.message || 'Invitation email could not be sent.', true) }
                        finally { setResending('') }
                      }}>{resending === member.user.id ? 'Sending…' : 'Send invitation email'}</button>
                      {canManageTeam && <button className="rr-link-btn gr-danger-link" onClick={() => requestRemove(member)}>Remove</button>}
                    </div>
                  </article>
                })}
                {!filteredMembers.length && <div className="rr-panel rd-panel-body"><EmptyState icon="search" title="No teammates match" message="Clear the search or change the role filter." /></div>}
              </div>

              {editingMember && (() => {
                const eventRole = editingMember.event_role || 'staff'
                const sections = editingMember.section_group_ids || []
                return <aside className="rr-panel tm-member-editor">
                  <div className="tm-member-editor-head"><div><span className="tm-member-avatar">{initialsOf(editingMember.user.name)}</span><div><h3>{editingMember.user.name}</h3><p>Event access settings</p></div></div><button className="rr-link-btn" onClick={() => setEditingMemberId('')}>Close ✕</button></div>
                  <div className="tm-member-editor-body">
                    {editingMember.team_groups?.some(g=>g.kind==='access')&&<p className="rr-panel">Access is inherited from a group. Edit it through Groups & assignments, or remove membership before setting custom access.</p>}<StaffAccessProfile key={editingMember.id} member={editingMember} organizationRole={orgRoles[editingMember.user.id]} profiles={profiles} error={profilesError} busy={accessBusy||editingMember.team_groups?.some(g=>g.kind==='access')} onSave={(patch,message)=>updatePermissions(editingMember,patch,message)}/>
                    <details className="tm-access-custom"><summary>Customize access</summary><p>Advanced controls. Each change saves immediately. Custom permissions override the role defaults.</p><fieldset disabled={accessBusy||editingMember.team_groups?.some(g=>g.kind==='access')} style={{border:0,padding:0,minWidth:0}}>

                    <div className="tm-editor-section"><strong>Feature access · least privilege</strong><button type="button" className="rr-link-btn" aria-controls="staff-access-guide" onClick={() => {const guide=document.getElementById('staff-access-guide');if(guide){guide.open=true;guide.scrollIntoView({behavior:'smooth',block:'start'})}}}>How to set up staff access</button>
                      <p>Organization owners and administrators retain full organization access. Assign an organization Staff role to limit this person.</p>
                      {editingMember.feature_permissions == null ? <><p>This person uses existing role permissions. Start a restricted policy to deny every tool, then allow only the features they need.</p><button className="rr-btn secondary" onClick={() => updatePermissions(editingMember, {feature_permissions: {}}, 'Restricted policy enabled. Select the required features below.')}>Start with no features</button></> : <>
                        <p>Unselected features are blocked in navigation and on the server. View allows reading; Manage permits changes. Paid tools still require event access. A view-only manager cannot make changes, even when a feature is set to Manage. Permission grants remain limited to organization administrators.</p>
                        <div className="tm-perm-row"><button className="tm-perm-chip" onClick={() => updatePermissions(editingMember,{feature_permissions:{scanner:'manage'}},'Check-in only access saved')}>Check-in only</button><button className="tm-perm-chip" onClick={() => updatePermissions(editingMember,{feature_permissions:{guests:'manage',scanner:'manage'}},'Guest desk access saved')}>Guest desk</button><button className="tm-perm-chip" onClick={() => updatePermissions(editingMember,{feature_permissions:{seating:'manage',guests:'view'}},'Seating and read-only guest access saved')}>Seating + guest view</button><button className="tm-perm-chip" onClick={() => updatePermissions(editingMember,{feature_permissions:{}},'All feature access removed')}>Remove all features</button></div>
                        <p>Presets replace the selected features. Seating includes guest-list viewing so the person can assign guests to tables. Connected-service sessions can remain active until their short-lived token expires.</p>
                        <div className="tm-feature-grid">{STAFF_FEATURES.map(([key,label]) => <label key={key}><span>{label}</span><select className="rr-select" aria-label={`${label} access for ${editingMember.user.name}`} value={editingMember.feature_permissions[key] || 'none'} onChange={e => {const policy={...editingMember.feature_permissions}; if(e.target.value==='none') delete policy[key]; else policy[key]=e.target.value; updatePermissions(editingMember, {feature_permissions:policy}, `${label} access updated`)}}><option value="none">No access</option>{!['live','ticketing'].includes(key)&&<option value="view">View</option>}<option value="manage">Manage</option></select></label>)}</div>
                      </>}
                    </div>
                    <label className="rd-field-label">Event role</label>
                    <select className="rr-select" value={eventRole} onChange={(e) => updatePermissions(editingMember, { event_role: e.target.value }, `${editingMember.user.name} role set to ${ROLE_LABEL[e.target.value]}`)}>{EVENT_ROLE_OPTIONS.map((role) => <option key={role} value={role}>{ROLE_LABEL[role]}</option>)}</select>
                    {eventRole === 'manager' && <><label className="rd-field-label">Administrative access</label><select className="rr-select" value={editingMember.access_level || 'edit'} onChange={(e) => updatePermissions(editingMember, { access_level: e.target.value }, `${editingMember.user.name} access updated`)}>{ACCESS_LEVEL_OPTIONS.map((access) => <option key={access} value={access}>{access === 'edit' ? 'Can edit' : 'View only'}</option>)}</select></>}
                    {editingMember.feature_permissions == null && <>
                    <label className="rd-field-label">Guest list access</label>
                    <select className="rr-select" value={guestAccessOf(editingMember)} onChange={(e) => updatePermissions(editingMember, e.target.value === 'manage' ? { can_view_guests: true, can_manage_guests: true } : e.target.value === 'view' ? { can_view_guests: true, can_manage_guests: false } : { can_view_guests: false, can_manage_guests: false }, `${editingMember.user.name} guest access updated`)}>{GUEST_ACCESS_OPTIONS.map((access) => <option key={access} value={access}>{access === 'none' ? 'No access' : access === 'view' ? 'View guests' : 'Manage guests'}</option>)}</select>
                    <label className="rd-field-label">Planner access</label>
                    <select className="rr-select" value={eventRole === 'manager' ? 'manage' : editingMember.can_view_planner ? 'view' : 'none'} disabled={eventRole === 'manager'} onChange={(e) => updatePermissions(editingMember, { can_view_planner: e.target.value !== 'none' }, `${editingMember.user.name} planner access updated`)}><option value="none">No planner access</option><option value="view">View planner</option><option value="manage">Full access (event admins)</option></select>
                    {(eventRole === 'manager' || editingMember.can_view_planner) && <div className="tm-editor-section"><strong>Planner permissions</strong><p>Grant only the areas this person is responsible for. Viewing does not allow edits.</p><div className="tm-editor-options">{PLANNER_PERMS.map((permission) => { const on = eventRole === 'manager' || !!editingMember[permission.key]; return <button key={permission.key} disabled={eventRole === 'manager'} className={on ? 'on' : ''} onClick={() => updatePermissions(editingMember, { [permission.key]: !on }, `${permission.label} ${on ? 'revoked' : 'granted'} for ${editingMember.user.name}`)}><Icon name="check" size={13}/><span>{permission.label}<small>{on ? 'Can manage' : 'View only'}</small></span><i>{on ? '✓' : '+'}</i></button> })}</div></div>}
                    {editingMember.feature_permissions == null && <div className="tm-editor-section"><strong>Operational permissions</strong><div className="tm-editor-options">{PERMS.map((permission) => { const on = permOn(editingMember, permission.key); return <button key={permission.key} className={on ? 'on' : ''} onClick={() => updatePermissions(editingMember, { [permission.key === 'seats' ? 'can_reassign_seats' : permission.key === 'menu' ? 'can_manage_menu' : 'can_view_dashboard']: !on }, `${permission.label} ${on ? 'revoked' : 'granted'} for ${editingMember.user.name}`)}><Icon name={permission.icon} size={13}/><span>{permission.label}<small>{on ? 'Allowed' : 'Not allowed'}</small></span><i>{on ? '✓' : '+'}</i></button> })}</div></div>}
                    </>}
                    {groups.length > 0 && <div className="tm-editor-section"><strong>Scanner sections</strong><p>Choose where this person can scan. All sections is the default.</p><div className="tm-perm-row"><button className={`tm-perm-chip ${sections.length === 0 ? 'on' : ''}`} onClick={() => updateSections(editingMember, [])}>All sections</button>{groups.map((group) => <button key={group.id} className={`tm-perm-chip ${sections.includes(group.id) ? 'on' : ''}`} onClick={() => updateSections(editingMember, sections.includes(group.id) ? sections.filter((id) => id !== group.id) : [...sections, group.id])}>{group.name}</button>)}</div></div>}
                    </fieldset></details>
                  </div>
                </aside>
              })()}
            </div>
          )}

          {canManageTeam && <div id="team-organization-directory" className="rr-panel tm-org-directory">
            <button className="tm-org-directory-toggle" onClick={() => setOrgDirectoryOpen((value) => !value)}><div><Icon name="team" size={15}/><span><strong>Organization directory</strong><small>Manage org-wide roles independently of this event</small></span></div><span>{orgMembers?.length || 0} members {orgDirectoryOpen ? '▲' : '▼'}</span></button>
            {orgDirectoryOpen && <div className="tm-org-directory-grid">{orgMembers === null ? <LoadingSkeleton rows={3}/> : orgMembers.map((member) => <div className="tm-org-person" key={member.user.id}><div className="rd-who"><span className="dot">{initialsOf(member.user.name)}</span><div><div>{member.user.name}</div><small className="tm-email">{member.user.email}</small></div></div><select className="rr-select gr-inline-select" disabled={!canManageAccess} value={orgRoles[member.user.id] ?? member.role} onChange={async (event) => { const role = event.target.value; try { await api.setOrgMemberRole(eventId, member.user.id, role); setOrgRoles((current) => ({ ...current, [member.user.id]: role })); await loadOrgMembers(); notify(`${member.user.name} org role set to ${role}`) } catch (error) { notify(error.message || 'Organization role could not be updated', true) } }}>{ORG_ROLE_OPTIONS.map((role) => <option key={role} value={role}>{role[0].toUpperCase() + role.slice(1)}</option>)}</select></div>)}</div>}
          </div>}

        </>
      )}
    </div>
  )
}

function TasksTab({ eventId, notify, onRequestDelete }) {
  const { data: tasks, loading: tasksLoading, error: tasksError, refresh: refreshTasks } = useTasks(eventId)
  const [taskMembers, setTaskMembers] = useState([])
  const [view, setView] = useState('list')
  const [showCompleted, setShowCompleted] = useState(true)
  const [taskForm, setTaskForm] = useState(null)
  const [savingTask, setSavingTask] = useState(false)
  const [taskFormError, setTaskFormError] = useState('')
  const [statusBusyId, setStatusBusyId] = useState(null)
  const [openTask, setOpenTask] = useState(null)

  function loadTasks() {
    if (!eventId) return
    return Promise.all([refreshTasks(), api.listMembers(eventId).then(setTaskMembers).catch(() => setTaskMembers([]))])
  }

  useEffect(() => {
    if (!eventId) { setTaskMembers([]); return }
    api.listMembers(eventId).then(setTaskMembers).catch(() => setTaskMembers([]))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [eventId])

  // Keep an open detail panel's task fresh whenever the list reloads.
  useEffect(() => {
    if (!openTask || !tasks) return
    const fresh = tasks.find((t) => t.id === openTask.id)
    if (fresh) setOpenTask(fresh)
  }, [tasks, openTask])

  async function saveTask(e) {
    e.preventDefault()
    if (!taskForm.title.trim()) { setTaskFormError('Title is required.'); return }
    setSavingTask(true); setTaskFormError('')
    try {
      const payload = {
        title: taskForm.title.trim(),
        notes: taskForm.notes?.trim() || null,
        assignee_user_id: taskForm.assignee_user_id || null,
        due_date: taskForm.due_date || null,
      }
      if (taskForm.id) await api.updateTask(eventId, taskForm.id, payload, taskForm.updated_at)
      else await api.createTask(eventId, payload)
      const wasEdit = !!taskForm.id
      setTaskForm(null)
      await loadTasks()
      notify(wasEdit ? 'Task updated.' : 'Task created.')
    } catch (e) {
      if (e.status === 409) {
        setTaskForm(null)
        await loadTasks()
        notify('Changed by another operator — refreshed with the latest version. Please redo your edit.', true)
      } else {
        setTaskFormError(e.message)
      }
    } finally {
      setSavingTask(false)
    }
  }

  async function changeStatus(task, status) {
    if (status === task.status) return
    setStatusBusyId(task.id)
    try {
      if (status === 'done') await api.completeTask(eventId, task.id)
      else if (status === 'in_progress') await api.startTask(eventId, task.id)
      else await api.reopenTask(eventId, task.id)
      await loadTasks()
    } catch (e) {
      notify(e.message, true)
    } finally {
      setStatusBusyId(null)
    }
  }

  function openEdit(t) {
    setTaskFormError('')
    setTaskForm({
      id: t.id,
      title: t.title,
      notes: t.notes || '',
      assignee_user_id: t.assignee_user_id || '',
      due_date: t.due_date ? t.due_date.slice(0, 10) : '',
      // Captured at edit-open time so the save can detect whether someone
      // else changed this task (e.g. reassigned it) in the meantime, rather
      // than silently overwriting their change.
      updated_at: t.updated_at,
    })
  }

  function requestDeleteTask(task) {
    onRequestDelete({
      title: 'Delete task',
      message: `Delete task "${task.title}"? All attachments and comments will be removed.`,
      confirmLabel: 'Delete',
      run: async () => {
        await api.deleteTask(eventId, task.id)
        await loadTasks()
        notify('Task deleted.')
      },
    })
  }

  const list = tasks || []
  const openCount = list.filter((t) => t.status !== 'done').length
  const overdueCount = list.filter((t) => t.overdue).length
  const hasCompleted = list.some((t) => t.status === 'done')
  const visibleTasks = showCompleted ? list : list.filter((t) => t.status !== 'done')

  return (
    <>
      <div className="tm-tasks-head">
        <div className="tm-count">
          <b>{openCount} open</b> · <span className={overdueCount > 0 ? 'danger' : ''}>{overdueCount} overdue</span>
        </div>
        <div className="tm-tasks-toolbar">
          {hasCompleted && (
            <label className="gr-required-check"><input type="checkbox" checked={showCompleted} onChange={(e) => setShowCompleted(e.target.checked)} /> Show completed</label>
          )}
          <div className="rd-seg">
            <button className={view === 'list' ? 'on' : ''} onClick={() => setView('list')}>List</button>
            <button className={view === 'board' ? 'on' : ''} onClick={() => setView('board')}>Board</button>
          </div>
          <button className="rr-btn primary" disabled={!eventId}
            onClick={() => setTaskForm((f) => (f ? null : { title: '', notes: '', assignee_user_id: '', due_date: '' }))}>
            <Icon name="plus" size={14} /> Task
          </button>
        </div>
      </div>

      {taskForm && (
        <form onSubmit={saveTask} className="rr-panel ci-form-inset">
          <div className="rd-row2">
            <input className="rd-field" placeholder="Task title" style={{ flex: 2 }}
              value={taskForm.title} onChange={(e) => setTaskForm((f) => ({ ...f, title: e.target.value }))} required />
            <select className="rr-select" style={{ flex: 1, marginBottom: 0 }}
              value={taskForm.assignee_user_id} onChange={(e) => setTaskForm((f) => ({ ...f, assignee_user_id: e.target.value }))}>
              <option value="">Unassigned</option>
              {taskMembers.map((m) => <option key={m.user.id} value={m.user.id}>{m.user.name}</option>)}
            </select>
          </div>
          <div className="rd-row2" style={{ marginTop: 9 }}>
            <input className="rd-field" type="date" style={{ flex: 1 }}
              value={taskForm.due_date} onChange={(e) => setTaskForm((f) => ({ ...f, due_date: e.target.value }))} />
            <input className="rd-field" placeholder="Notes (optional)" style={{ flex: 2 }}
              value={taskForm.notes} onChange={(e) => setTaskForm((f) => ({ ...f, notes: e.target.value }))} />
          </div>
          {taskFormError && <p className="rp-field-error">{taskFormError}</p>}
          <div className="rd-row2" style={{ marginTop: 4 }}>
            <button type="button" className="rr-btn secondary" style={{ flex: 1, justifyContent: 'center' }}
              onClick={() => { setTaskForm(null); setTaskFormError('') }}>Cancel</button>
            <button type="submit" className="rr-btn primary" style={{ flex: 1, justifyContent: 'center' }} disabled={savingTask}>
              {savingTask ? 'Saving…' : taskForm.id ? 'Save changes' : 'Create task'}
            </button>
          </div>
        </form>
      )}

      <div className="rd-panel">
        <div className="rd-panel-body">
          {!eventId ? (
            <EmptyState icon="calendar" title="No event selected" message="Choose an event from the top bar to manage its tasks." />
          ) : tasksLoading ? (
            <LoadingSkeleton rows={5} variant="table" />
          ) : tasksError ? (
            <ErrorRetryState message={tasksError} onRetry={loadTasks} />
          ) : tasks.length === 0 ? (
            <EmptyState icon="file" title="No tasks yet" message="Create a task to start tracking what needs to get done." />
          ) : view === 'list' ? (
            <TaskTable tasks={visibleTasks} showEvent={false} onOpen={setOpenTask} onStatusChange={changeStatus}
              onEdit={openEdit} onDelete={requestDeleteTask} busyId={statusBusyId} />
          ) : (
            <TaskBoard tasks={visibleTasks} showEvent={false} onOpen={setOpenTask} />
          )}
        </div>
      </div>

      <TaskDetailPanel task={openTask} onClose={() => setOpenTask(null)} notify={notify} />
    </>
  )
}

function MyTasksTab({ notify }) {
  const [filter, setFilter] = useState('mine')
  const [view, setView] = useState('list')
  const [openTask, setOpenTask] = useState(null)
  const [tasks, setTasks] = useState(null)
  const [tasksError, setTasksError] = useState('')
  const [statusBusyId, setStatusBusyId] = useState(null)

  function loadTasks() {
    setTasksError('')
    return api.listMyTasks(filter).then(setTasks).catch((e) => { setTasksError(e.message); setTasks([]) })
  }

  useEffect(() => {
    setTasks(null)
    loadTasks()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter])

  useEffect(() => {
    if (!openTask || !tasks) return
    const fresh = tasks.find((t) => t.id === openTask.id)
    if (fresh) setOpenTask(fresh)
  }, [tasks, openTask])

  async function changeStatus(task, status) {
    if (status === task.status) return
    setStatusBusyId(task.id)
    try {
      if (status === 'done') await api.completeTask(task.event_id, task.id)
      else if (status === 'in_progress') await api.startTask(task.event_id, task.id)
      else await api.reopenTask(task.event_id, task.id)
      await loadTasks()
    } catch (e) {
      notify(e.message, true)
    } finally {
      setStatusBusyId(null)
    }
  }

  const list = tasks || []
  const filtered = list

  const groups = [
    { key: 'overdue', label: 'Overdue', items: filtered.filter((t) => t.overdue) },
    { key: 'duesoon', label: 'Due soon', items: filtered.filter((t) => !t.overdue && t.status !== 'done') },
    { key: 'done', label: 'Done', items: filtered.filter((t) => t.status === 'done') },
  ]

  return (
    <>
      <div className="tm-filter-row">
        <div className="rd-seg">
          <button className={filter === 'mine' ? 'on' : ''} onClick={() => setFilter('mine')}>Assigned to me</button>
          <button className={filter === 'others' ? 'on' : ''} onClick={() => setFilter('others')}>Assigned to others</button>
          <button className={filter === 'all' ? 'on' : ''} onClick={() => setFilter('all')}>All</button>
        </div>
        <div className="rd-seg">
          <button className={view === 'list' ? 'on' : ''} onClick={() => setView('list')}>List</button>
          <button className={view === 'board' ? 'on' : ''} onClick={() => setView('board')}>Board</button>
        </div>
      </div>

      {tasks === null ? (
        <div className="rd-panel"><div className="rd-panel-body"><LoadingSkeleton rows={5} variant="table" /></div></div>
      ) : tasksError ? (
        <div className="rd-panel"><div className="rd-panel-body"><ErrorRetryState message={tasksError} onRetry={loadTasks} /></div></div>
      ) : filtered.length === 0 ? (
        <div className="rd-panel"><div className="rd-panel-body"><EmptyState icon="clock" title="No tasks here" message="Nothing assigned in this view." /></div></div>
      ) : view === 'board' ? (
        <div className="rd-panel">
          <div className="rd-panel-head"><h3>Across all your events</h3><p>Every task assigned across events you help run — each row tagged with its event</p></div>
          <div className="rd-panel-body">
            <TaskBoard tasks={filtered} showEvent onOpen={setOpenTask} />
          </div>
        </div>
      ) : (
        groups.map((g) => (
          <div key={g.key} className="rd-panel tm-group-panel">
            <div className="rd-panel-head"><h3>{g.label}</h3><p>{g.items.length} task{g.items.length === 1 ? '' : 's'}</p></div>
            <div className="rd-panel-body">
              <TaskTable tasks={g.items} showEvent onOpen={setOpenTask} onStatusChange={changeStatus} busyId={statusBusyId} />
            </div>
          </div>
        ))
      )}

      <TaskDetailPanel task={openTask} onClose={() => setOpenTask(null)} notify={notify} />
    </>
  )
}

export default function TeamRedesignPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [toast, setToast] = useState('')
  const [toastError, setToastError] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deleteBusy, setDeleteBusy] = useState(false)
  const [currentEventId] = useCurrentEvent()
  const { event, loading: eventLoading } = useEventDetails(currentEventId)
  const showFeature = feature => event?.my_feature_permissions == null || ['view','manage'].includes(event.my_feature_permissions[feature])
  const rawTab = searchParams.get('tab')
  const tab = rawTab === 'tasks' ? 'tasks' : rawTab === 'mytasks' ? 'mytasks' : 'team'

  function notify(message, isError = false) {
    setToast(message)
    setToastError(isError)
    window.setTimeout(() => setToast(''), 2600)
  }

  async function handleDeleteConfirm() {
    if (!deleteTarget || deleteBusy) return
    setDeleteBusy(true)
    try {
      await deleteTarget.run()
      setDeleteTarget(null)
    } catch (e) {
      notify(e.message || 'Something went wrong. Please try again.', true)
    } finally {
      setDeleteBusy(false)
    }
  }

  function goTab(next) {
    setSearchParams(next === 'team' ? { tab: 'team' } : { tab: next })
  }

  const shellProps = tab === 'mytasks'
    ? { topActive: 'mytasks', withEventSidebar: false, eventActive: null }
    : { topActive: 'setup', withEventSidebar: true, eventActive: tab }

  return (
    <RedesignShell {...shellProps}>
      <div className="rr-pagehead">
        <div>
          <div className="rr-title-row">
            <h1>{tab === 'mytasks' ? 'My Tasks' : 'Team & Tasks'}</h1>
          </div>
          <div className="rr-meta">
            <Icon name="team" size={13} /> {tab === 'mytasks' ? 'Across all your events' : (event?.name || (currentEventId ? (eventLoading ? 'Loading event…' : 'Event tasks') : 'No event selected'))}
          </div>
        </div>
      </div>

      <div className="rr-tabs">
        {showFeature('team') && <button className={tab === 'team' ? 'active' : ''} onClick={() => goTab('team')}><Icon name="team" size={13} /> Team</button>}
        {showFeature('tasks') && <button className={tab === 'tasks' ? 'active' : ''} onClick={() => goTab('tasks')}><Icon name="file" size={13} /> Tasks</button>}
        {showFeature('tasks') && <button className={tab === 'mytasks' ? 'active' : ''} onClick={() => goTab('mytasks')}><Icon name="clock" size={13} /> My Tasks</button>}
      </div>

      {tab === 'team' && <TeamTab eventId={currentEventId} canManageTeam={['org_admin','platform_admin'].includes(event?.my_access_role) || (event?.my_access_role === 'event_manager' && event?.my_access_level === 'edit' && (event?.my_feature_permissions == null || event.my_feature_permissions.team === 'manage'))} canManageAccess={['org_admin','platform_admin'].includes(event?.my_access_role)} notify={notify} onRequestDelete={setDeleteTarget} />}
      {tab === 'tasks' && <TasksTab eventId={currentEventId} notify={notify} onRequestDelete={setDeleteTarget} />}
      {tab === 'mytasks' && <MyTasksTab notify={notify} />}

      {toast && <div className="rd-toast" style={toastError ? { background: 'var(--danger)' } : undefined}><Icon name={toastError ? 'info' : 'check'} />{toast}</div>}
      {deleteTarget && (
        <ConfirmDialog
          title={deleteTarget.title}
          message={deleteTarget.message}
          confirmLabel={deleteBusy ? 'Working…' : deleteTarget.confirmLabel}
          onConfirm={handleDeleteConfirm}
          onCancel={() => { if (!deleteBusy) setDeleteTarget(null) }}
        />
      )}
    </RedesignShell>
  )
}
