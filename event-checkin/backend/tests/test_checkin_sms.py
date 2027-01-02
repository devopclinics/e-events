from types import SimpleNamespace
from app.services.checkin_sms import admission_sms_copy

def test_existing_events_keep_their_copy_and_footer():
    assert admission_sms_copy(SimpleNamespace(setup_preferences={}), 'Welcome', '3', '5') == ('Welcome', True)

def test_event_can_include_seat_without_footer():
    event = SimpleNamespace(setup_preferences={'checkin_sms': {'include_seating': True, 'include_footer': False}})
    assert admission_sms_copy(event, 'Welcome', '3', '5') == ('Welcome Table: 3, Seat: 5.', False)
    assert admission_sms_copy(event, 'Welcome', '3', None) == ('Welcome Table: 3.', False)
    assert admission_sms_copy(event, 'Welcome', None, None) == ('Welcome For your table assignment, please see the check-in team.', False)
