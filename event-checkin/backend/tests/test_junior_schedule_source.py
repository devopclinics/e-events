import pytest
from datetime import datetime,timedelta,timezone
from unittest.mock import AsyncMock
from sqlalchemy import select,func
from conftest import _Session
from test_junior_programme import setup
from test_junior_team import add
from test_junior_schedule import row
from app.models import Event
from app.junior_models import JuniorScheduleState,JuniorVolunteerShift as Shift,JuniorVolunteerMessage as Message
from app.services import junior_schedule_source as source

async def prepare(ctx,monkeypatch,authority='festio'):
 root=await setup(ctx);await add(ctx,root,notify_email=False)
 conn={'spreadsheet_url':'https://docs.google.com/spreadsheets/d/abc123/edit','sheet_name':'Selected schedule','layout':'template','authority':authority,'method':'server','interval_minutes':5,'enabled':True}
 async with _Session() as db:
  event=await db.get(Event,ctx.ids['event_a']);record=await db.get(JuniorScheduleState,event.id)
  if not record:record=JuniorScheduleState(event_id=event.id,data={});db.add(record)
  record.data={**(record.data or {}),'private_source_approval':{'event_id':event.id,'org_id':event.org_id,'spreadsheet_id':'abc123'}};await db.commit()
 r=await ctx.client.post(root+'/team/schedule/connection',json=conn);assert r.status_code==200,r.text
 monkeypatch.setattr(source,'AsyncSessionLocal',_Session)
 monkeypatch.setattr(source,'fetch_grid',AsyncMock(return_value=[list(row('').keys()),list(row('one@example.com').values())]))
 return root,conn

@pytest.mark.asyncio
async def test_private_snapshot_preserves_manual_draft_and_live_edits(ctx,monkeypatch):
 root,conn=await prepare(ctx,monkeypatch)
 draft=[row('one@example.com',task='Manual final plan',start='09:00')]
 state=(await ctx.client.get(root+'/team/schedule')).json()
 assert (await ctx.client.put(root+'/team/schedule/draft',json={'rows':draft,'expected_revision':0})).status_code==200
 p=(await ctx.client.post(root+'/team/schedule/preview',json={'rows':draft})).json()
 assert (await ctx.client.post(root+'/team/schedule/apply',json={'rows':draft,'fingerprint':p['fingerprint']})).status_code==200
 r=await ctx.client.post(root+'/team/schedule/connection/check',json={});assert r.status_code==200,r.text
 assert r.json()['status']=='festio_controls'
 state=(await ctx.client.get(root+'/team/schedule')).json()
 assert state['draft_rows']==draft and state['source_rows'][0]['task']=='Reception' and state['last_received_at'] and not state['last_error']
 async with _Session() as db:
  shifts=(await db.scalars(select(Shift))).all();assert len(shifts)==1 and shifts[0].station=='Manual final plan'
  assert await db.scalar(select(func.count()).select_from(Message))==0
 assert (await ctx.client.post(root+'/team/schedule/connection/script',json={})).status_code==409
 ctx.login(ctx.ids['user_b']);assert (await ctx.client.post(root+'/team/schedule/connection/check',json={})).status_code in (403,404)

@pytest.mark.asyncio
async def test_failed_read_preserves_snapshot_and_pause_stops_reads(ctx,monkeypatch):
 root,conn=await prepare(ctx,monkeypatch)
 assert (await source.refresh(ctx.ids['event_a'],force=True))['checked']
 state=(await ctx.client.get(root+'/team/schedule')).json();snapshot=state['source_rows'];received=state['last_received_at']
 from fastapi import HTTPException
 source.fetch_grid.side_effect=HTTPException(409,'Enable the Google Sheets API in the Festio Google Cloud project')
 result=await source.refresh(ctx.ids['event_a'],force=True);assert result['error']
 state=(await ctx.client.get(root+'/team/schedule')).json();assert state['source_rows']==snapshot and state['last_received_at']==received and state['status']=='connection_error'
 source.fetch_grid.reset_mock();conn['enabled']=False;await ctx.client.post(root+'/team/schedule/connection',json=conn)
 assert not (await source.refresh(ctx.ids['event_a'],force=True))['checked'];source.fetch_grid.assert_not_awaited()

@pytest.mark.asyncio
async def test_interval_lease_and_changed_source_ignore_stale_responses(ctx,monkeypatch):
 root,conn=await prepare(ctx,monkeypatch);eid=ctx.ids['event_a']
 await source.refresh(eid,force=True);source.fetch_grid.reset_mock()
 assert not (await source.refresh(eid))['checked'];source.fetch_grid.assert_not_awaited()
 async def changed(connection):
  async with _Session() as db:
   record=await db.get(JuniorScheduleState,eid);state=dict(record.data);state['connection']={**state['connection'],'sheet_name':'New selected tab'};record.data=state;await db.commit()
  return [list(row('').keys()),list(row('one@example.com').values())]
 source.fetch_grid.side_effect=changed
 result=await source.refresh(eid,force=True);assert result.get('connection_changed')

@pytest.mark.asyncio
async def test_review_does_not_apply_sheet_mode_uses_existing_validation(ctx,monkeypatch):
 root,conn=await prepare(ctx,monkeypatch,'review');eid=ctx.ids['event_a']
 await source.refresh(eid,force=True)
 async with _Session() as db:assert await db.scalar(select(func.count()).select_from(Shift))==0
 conn['authority']='sheet';await ctx.client.post(root+'/team/schedule/connection',json=conn)
 await source.refresh(eid,force=True)
 async with _Session() as db:
  shifts=(await db.scalars(select(Shift))).all();assert len(shifts)==1;shifts[0].checked_in_at=datetime.utcnow();await db.commit()
 source.fetch_grid.return_value=[list(row('').keys()),list(row('one@example.com',start='09:00').values())]
 result=await source.refresh(eid,force=True);assert result['status']=='needs_review'
 async with _Session() as db:assert (await db.scalar(select(Shift))).starts_at.hour==14


def test_interval_check_and_reader_account_are_safe(monkeypatch):
 assert source.due({'connection':{'interval_minutes':5}})
 assert not source.due({'connection':{'interval_minutes':5},'last_checked_at':datetime.now(timezone.utc).isoformat()})
 monkeypatch.setattr(source.settings,'firebase_credentials','invalid-json');assert source.reader_email() is None


def test_authenticated_reader_limits_tab_range_and_reports_api_setup(monkeypatch):
    import json
    from types import SimpleNamespace
    from unittest.mock import Mock
    from google.oauth2 import service_account
    from google.auth.transport import requests
    from fastapi import HTTPException
    factory=Mock(return_value=SimpleNamespace(refresh=Mock()))
    monkeypatch.setattr(service_account.Credentials,'from_service_account_info',factory)
    response=SimpleNamespace(status_code=200,content=b'[]',json=lambda:{'values':[['slot']]})
    metadata=SimpleNamespace(status_code=200,iter_content=lambda **kwargs:[json.dumps({'sheets':[{'properties':{'title':"Staff's timetable",'gridProperties':{'rowCount':1021,'columnCount':26}}}]}).encode()])
    response.iter_content=lambda **kwargs:[json.dumps(response.json()).encode()]
    session=Mock();session.__enter__=Mock(return_value=session);session.__exit__=Mock(return_value=False);session.get.side_effect=[metadata,response]
    monkeypatch.setattr(requests,'AuthorizedSession',lambda c:session)
    monkeypatch.setattr(source.settings,'firebase_credentials',json.dumps({'client_email':'reader@example.test'}))
    c={'spreadsheet_id':'selected-book','sheet_name':"Staff's timetable",'layout':'master'}
    assert source._fetch_grid(c)==[['slot']]
    assert factory.call_args.kwargs['scopes']==['https://www.googleapis.com/auth/spreadsheets.readonly']
    call=session.get.call_args
    assert 'selected-book/values/' in call.args[0] and 'Staff%27%27s%20timetable' in call.args[0] and 'A4%3AZ1021' in call.args[0]
    assert call.kwargs['params']=={'valueRenderOption':'FORMATTED_VALUE'}
    response.status_code=403;response.json=lambda:{'error':{'details':[{'reason':'SERVICE_DISABLED'}],'message':'do not expose provider body'}}
    session.get.side_effect=[response]
    with pytest.raises(HTTPException) as e:source._fetch_grid(c)
    assert e.value.detail=='Enable the Google Sheets API in the Festio Google Cloud project'

@pytest.mark.asyncio
async def test_revoked_connection_owner_and_check_lease_do_not_replace_snapshot(ctx,monkeypatch):
    import time
    from app.models import User
    root,conn=await prepare(ctx,monkeypatch);eid=ctx.ids['event_a']
    async with _Session() as db:
        record=await db.get(JuniorScheduleState,eid);state=dict(record.data);state['check_lease_until']=time.time()+60;record.data=state;await db.commit()
    assert not (await source.refresh(eid,force=True))['checked'];source.fetch_grid.assert_not_awaited()
    async with _Session() as db:
        record=await db.get(JuniorScheduleState,eid);state=dict(record.data);state['check_lease_until']=0;record.data=state
        owner=await db.get(User,ctx.ids['user_a'].id);owner.is_active=False;await db.commit()
    result=await source.refresh(eid,force=True);assert result['status']=='connection_error'
    source.fetch_grid.assert_not_awaited()
    async with _Session() as db:
        state=(await db.get(JuniorScheduleState,eid)).data;assert not state.get('last_received_at') and not state.get('source_rows')

@pytest.mark.asyncio
async def test_private_reader_binding_cannot_be_supplied_or_reused_for_another_book(ctx,monkeypatch):
    root,conn=await prepare(ctx,monkeypatch)
    foreign={**conn,'spreadsheet_url':'https://docs.google.com/spreadsheets/d/foreign-book/edit','private_source_approval':{'spreadsheet_id':'foreign-book'}}
    response=await ctx.client.post(root+'/team/schedule/connection',json=foreign)
    assert response.status_code==409
    async with _Session() as db:
        record=await db.get(JuniorScheduleState,ctx.ids['event_a']);state=dict(record.data);state['private_source_approval']={**state['private_source_approval'],'org_id':'another-org'};record.data=state;await db.commit()
    result=await source.refresh(ctx.ids['event_a'],force=True)
    assert result['status']=='connection_error';source.fetch_grid.assert_not_awaited()
    state=(await ctx.client.get(root+'/team/schedule')).json()
    assert not state['private_reader_approved'] and 'private_source_approval' not in state

@pytest.mark.asyncio
async def test_manual_draft_saved_during_google_read_is_preserved(ctx,monkeypatch):
    root,conn=await prepare(ctx,monkeypatch);eid=ctx.ids['event_a']
    manual=[row('one@example.com',task='Manual change during sync',start='11:00',end='12:00')]
    async def read_while_editor_saves(connection):
        async with _Session() as db:
            record=await db.get(JuniorScheduleState,eid);state=dict(record.data)
            state.update(draft_rows=manual,draft_revision=7,draft_updated_at='2026-12-20T12:00:00+00:00');record.data=state;await db.commit()
        return [list(row('').keys()),list(row('one@example.com').values())]
    source.fetch_grid.side_effect=read_while_editor_saves
    assert (await source.refresh(eid,force=True))['status']=='festio_controls'
    state=(await ctx.client.get(root+'/team/schedule')).json()
    assert state['draft_rows']==manual and state['draft_revision']==7 and state['source_rows'][0]['task']=='Reception'
    async with _Session() as db:assert await db.scalar(select(func.count()).select_from(Shift))==0
