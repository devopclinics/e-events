import csv,io,json,subprocess
from pathlib import Path
import pytest
from app.services.junior_schedule import parse_grid
from app.services.junior_schedule_script import build_script
from test_junior_support_rooms import room,ROOM
from test_junior_team import add,person


def grid():
    return [['PRIVATE INITIAL NOTE'],['JP Day 1 (Friday December 25, 2026)'],['','Group A','Group B','Group C','Group D1','Group D2','Group E',ROOM,'PRIVATE NOTES'],['8:00am-9:00am','- Teacher 1: Existing teacher','','','','','','- Volunteer 1: Support volunteer','- Teacher 1: PRIVATE CHILD NOTE']]


def test_support_column_is_imported_without_changing_six_classrooms():
    raw=grid();old=parse_grid(raw,'America/Chicago');new=parse_grid(raw,'America/Chicago',support_room_names=[ROOM])
    assert [r for r in new if r['classroom']!=ROOM]==old
    support=next(r for r in new if r['classroom']==ROOM)
    assert support['staff']=='Support volunteer' and support['task']=='Support room coverage'
    assert support['required_leads']=='0' and support['required_support']=='1'
    assert 'PRIVATE' not in json.dumps(new)


def test_support_header_canonicalization_and_gala_classification():
    raw=[['JP Day 2 - Gala Night (Saturday December 26, 2026)'],['','All Groups','','','','','','sensory room / storage room'],['7:00pm-12:00am','- Teacher 1: Gala staff','','','','','','- Volunteer 1: Support volunteer']]
    rows=parse_grid(raw,'America/Chicago',support_room_names=[ROOM])
    assert rows[0]['classroom']=='' and rows[0]['task']=='Gala childcare'
    assert rows[1]['classroom']==ROOM and rows[1]['task']=='Support room coverage'


def test_unknown_extra_columns_stay_excluded():
    raw=grid();raw[2][7]='Unconfigured room'
    rows=parse_grid(raw,'America/Chicago',support_room_names=[ROOM])
    assert len(rows)==1 and rows[0]['staff']=='Existing teacher'


def test_google_script_only_sends_recognized_schedule_cells(tmp_path):
    node=Path('/home/dev/.local/lib/python3.12/site-packages/playwright/driver/node')
    if not node.exists():pytest.skip('Node runtime unavailable')
    script=build_script({'layout':'master','supportRooms':[ROOM]})
    program=script+'\nconsole.log(JSON.stringify(festioScheduleGrid('+json.dumps(grid())+', FESTIO)));'
    result=json.loads(subprocess.check_output([str(node),'-e',program],text=True))
    assert result[0]==[] and result[3][7]=='- Volunteer 1: Support volunteer'
    assert all(not row or len(row)<9 or row[8]=='' for row in result)
    assert 'PRIVATE' not in json.dumps(result)
    assert parse_grid(result,'America/Chicago',support_room_names=[ROOM])==parse_grid(grid(),'America/Chicago',support_room_names=[ROOM])
    assert 'sheet.getLastColumn()' in script and 'everyMinutes(5)' in script


@pytest.mark.asyncio
async def test_csv_import_uses_event_support_room_configuration(ctx):
    root=await room(ctx);await add(ctx,root,[person(name='Existing teacher',classrooms=['Group A']),person('support@example.com',name='Support volunteer',classrooms=[ROOM])],notify_email=False)
    raw=grid();raw[2][1]='Group A'
    out=io.StringIO();csv.writer(out).writerows(raw)
    response=await ctx.client.post(root+'/team/schedule/import',json={'filename':'schedule.csv','content':out.getvalue()})
    assert response.status_code==200,response.text
    rows=response.json()['rows'];assert any(r['classroom']==ROOM for r in rows)
    assert response.json()['preview']['issues']==0

@pytest.mark.asyncio
async def test_private_sheet_push_keeps_review_mode_and_support_classification(ctx):
    import re
    from sqlalchemy import select,func
    from conftest import _Session
    from app.junior_models import JuniorVolunteerShift
    root=await room(ctx)
    await add(ctx,root,[person(name='Existing teacher',classrooms=['Group A']),person('support@example.com',name='Support volunteer',classrooms=[ROOM])],notify_email=False)
    conn={'spreadsheet_url':'https://docs.google.com/spreadsheets/d/test-support-book/edit','sheet_name':'Final Teacher Schedule','layout':'master','authority':'review','enabled':True}
    assert (await ctx.client.post(root+'/team/schedule/connection',json=conn)).status_code==200
    script=(await ctx.client.post(root+'/team/schedule/connection/script')).json()['script']
    config=json.loads(re.search(r'const FESTIO = (.*);',script).group(1))
    assert config['supportRooms']==[ROOM]
    data={'spreadsheet_id':'test-support-book','sheet_name':'Final Teacher Schedule','grid':grid()}
    data['grid'][2][1]='Group A'
    response=await ctx.client.post(root+'/team/schedule/source',json=data,headers={'Authorization':'Bearer '+config['token']})
    assert response.status_code==200,response.text
    state=(await ctx.client.get(root+'/team/schedule')).json()
    assert any(row['classroom']==ROOM for row in state['source_rows'])
    async with _Session() as db:assert await db.scalar(select(func.count()).select_from(JuniorVolunteerShift))==0
