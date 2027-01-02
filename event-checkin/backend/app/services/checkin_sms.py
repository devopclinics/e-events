"""Event-scoped presentation of check-in SMS messages."""
def admission_sms_copy(event, body, table_name, seat_number):
    config = (getattr(event, 'setup_preferences', None) or {}).get('checkin_sms', {})
    if config.get('include_seating'):
        if table_name:
            seating = f'Table: {table_name}'
            if seat_number:
                seating += f', Seat: {seat_number}'
            body += f' {seating}.'
        else:
            body += ' For your table assignment, please see the check-in team.'
    return body, config.get('include_footer', True) is not False
