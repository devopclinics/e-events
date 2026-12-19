"""Bounded synthetic roster concurrency; uses only conftest's isolated SQLite DB."""
import asyncio
import json
import time
import uuid
import pytest
from sqlalchemy import select,func
from conftest import _Session
from app.models import Guest
from app.junior_models import JuniorChild,JuniorMovement
from test_junior_programme import setup

@pytest.mark.asyncio
async def test_event_sized_roster_repeated_concurrent_reads_preserve_records(ctx):
    root=await setup(ctx)
    async with _Session() as db:
        for i in range(250):
            gid=str(uuid.uuid4());name=f'Synthetic child {i:03}'
            db.add(Guest(id=gid,event_id=ctx.ids['event_a'],first_name='Synthetic',last_name=f'child {i:03}',is_junior=True,rsvp_guest_type='junior'))
            await db.flush()
            db.add(JuniorChild(id=gid,guest_id=gid,event_id=ctx.ids['event_a'],name=name,age_group='5–6',classroom='Group A',location='not_arrived'))
        await db.commit()
    warm=await ctx.client.get(root+'/children')
    assert warm.status_code==200,warm.text
    initial=warm.json()
    assert len(initial)==250
    durations=[]
    async def reader():
        for _ in range(5):
            start=time.monotonic();response=await ctx.client.get(root+'/children');durations.append(time.monotonic()-start)
            assert response.status_code==200,response.text
            assert {r['id'] for r in response.json()}=={r['id'] for r in initial}
    await asyncio.gather(*(reader() for _ in range(20)))
    async with _Session() as db:
        assert await db.scalar(select(func.count()).select_from(JuniorChild))==250
        assert await db.scalar(select(func.count()).select_from(JuniorMovement))==0
    durations.sort()
    print(json.dumps({'synthetic_roster':250,'concurrent_readers':20,'requests':len(durations),'passed':len(durations),'p95_seconds':durations[int(len(durations)*.95)-1],'data_unchanged':True,'scope':'in-process ASGI with SQLite, not production capacity certification'}))
