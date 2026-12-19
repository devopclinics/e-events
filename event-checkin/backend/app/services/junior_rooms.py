"""Non-classroom rooms can receive staff without becoming child destinations."""
def support_rooms(event):
    return list((event.setup_preferences or {}).get('junior_support_rooms') or [])

def staff_rooms(event, config):
    return list(dict.fromkeys([*((config.classrooms if config else []) or []), *support_rooms(event)]))
