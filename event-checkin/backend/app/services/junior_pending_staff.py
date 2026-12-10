"""Named staff awaiting contact details have no account, grant or invitation."""
from uuid import uuid4
from fastapi import HTTPException
KEY = 'junior_pending_staff'

def people(event):
    return list((event.setup_preferences or {}).get(KEY) or [])

def store(event, rows):
    event.setup_preferences = {**(event.setup_preferences or {}), KEY: rows}

def create(event, name, staff_type='volunteer', role='volunteer', phone=None):
    row={'id':str(uuid4()),'name':name,'staff_type':staff_type,'role':role,'phone':phone,'email':None,'version':1,'status':'contact_pending'}
    store(event,[*people(event),row]);return row

def find(event, ident, version):
    row=next((p for p in people(event) if p['id']==ident),None)
    if not row:raise HTTPException(404,'Pending staff record not found. Refresh the team list.')
    if row['version']!=version:raise HTTPException(409,'This record changed. Refresh before editing.')
    return row
