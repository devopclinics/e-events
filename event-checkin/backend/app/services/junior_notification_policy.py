"""Automatic guardian updates follow custody handoffs; staff edits stay in history."""
GUARDIAN_HANDOFF_ACTIONS = frozenset({
    'dropoff', 'classroom', 'clinic', 'other', 'return',
    'outing_depart', 'outing_return', 'release',
})


def guardian_actions(event):
    policy=(getattr(event,'setup_preferences',None) or {}).get('junior_guardian_delivery',{})
    value=policy.get('actions') if isinstance(policy,dict) else None
    return GUARDIAN_HANDOFF_ACTIONS if value is None else GUARDIAN_HANDOFF_ACTIONS.intersection(value)


def guardian_channels(event):
    policy=(getattr(event,'setup_preferences',None) or {}).get('junior_guardian_delivery',{})
    value=policy.get('channels') if isinstance(policy,dict) else None
    return ('email','sms') if value is None else tuple(c for c in ('email','sms') if c in value)


def movement_sms(child, movement, local):
    labels={'dropoff':'Drop-off confirmed','release':'Pickup confirmed','outing_depart':'Outing departure confirmed','outing_return':'Returned from outing'}
    label=labels[movement.action]
    body=f"Festio: JP - {child.name}. {label}. {local:%b %d, %I:%M %p %Z}."
    if movement.programme_date!=local.date().isoformat():
        body+=f" Earlier programme day: {movement.programme_date}."
    return body


def guardian_sms_footer(event):
    return bool((getattr(event,'setup_preferences',None) or {}).get('junior_guardian_sms_footer',True))
