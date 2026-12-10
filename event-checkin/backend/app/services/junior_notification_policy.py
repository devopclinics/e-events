"""Automatic guardian updates follow custody handoffs; staff edits stay in history."""
GUARDIAN_HANDOFF_ACTIONS = frozenset({
    'dropoff', 'classroom', 'clinic', 'other', 'return',
    'outing_depart', 'outing_return', 'release',
})
