import asyncio
from types import SimpleNamespace as NS
from app.routers.operations import public_display

class Db:
    def __init__(self,scene,agenda=None):
        self.scene=scene;self.agenda=agenda;self.query=None
    async def scalar(self,query):
        return NS(id='d',event_id='e',org_id='o',name='Room',scene=self.scene,settings={'agenda':self.agenda} if self.agenda else {},assigned_session_id=None,assigned_activity_id=None,assigned_workflow_run_id=None)
    async def execute(self,query):
        self.query=query
        s=NS(id='s',source_step_id='step',title='Zuhr',description='Jama‘ah 12:50pm',category='break',starts_at='2027-01-02T12:40:00-06:00',ends_at='2027-01-02T13:40:00-06:00',timezone='America/Chicago',room=None,speaker=None)
        return NS(scalars=lambda:NS(all=lambda:[s]))

def test_programme_scenes_read_only_published_tenant_sessions():
    for scene in ['welcome','join','agenda','break']:
        db=Db(scene);result=asyncio.run(public_display('code','token',None,db,True))
        assert result['program_sessions'][0]['description']=='Jama‘ah 12:50pm'
        assert result['program_sessions'][0]['timezone']=='America/Chicago'
        params=db.query.compile().params
        assert 'e' in params.values() and 'o' in params.values() and 'published' in params.values()

def test_custom_agenda_and_unrelated_scene_do_not_query_schedule():
    for db in [Db('break',[{'title':'Host override'}]),Db('results')]:
        result=asyncio.run(public_display('code','token',None,db,True))
        assert result['program_sessions']==[] and db.query is None
