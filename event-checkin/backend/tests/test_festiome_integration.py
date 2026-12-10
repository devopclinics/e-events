"""GuestHub ↔ FestioMe integration and failure-isolation tests."""

import httpx
import pytest
from sqlalchemy import select

from app.main import app
from app.models import Event, EventUser, FestioMeOutbox, Guest
from app.database import get_db
from conftest import _Session


async def _enable_festiome_addon(event_id: str) -> None:
    """FestioMe is a paid add-on; promote the event so the gated endpoints
    are reachable, mirroring how other add-on tests flip is_paid."""
    async with _Session() as s:
        ev = await s.get(Event, event_id)
        ev.is_paid = True
        ev.festiome_addon_enabled = True
        await s.commit()
from app.services.festiome_client import (
    FestioMeClient,
    FestioMeEventLink,
    FestioMeUnavailable,
    get_festiome_client,
)


class FakeFestioMeClient:
    configured = True

    def __init__(self, *, unavailable: bool = False):
        self.unavailable = unavailable
        self.enabled_with = None
        self.subgroups: list[dict] = []
        self.requests: list[dict] = []
        self.decisions: list[tuple] = []
        self.upserted_users: list[dict] = []

    async def event_status(self, external_event_ref: str):
        if self.unavailable:
            raise FestioMeUnavailable("offline")
        return FestioMeEventLink(
            enabled=True,
            festiome_id="fm-1",
            name="A Wedding",
            open_url="/festiome/fm-1",
        )

    async def enable_for_event(self, **payload):
        if self.unavailable:
            raise FestioMeUnavailable("offline")
        self.enabled_with = payload
        return FestioMeEventLink(
            enabled=True,
            festiome_id="fm-1",
            name=payload["name"],
            open_url="/festiome/fm-1",
        )

    async def guest_token(self, external_event_ref: str, **payload):
        if self.unavailable:
            raise FestioMeUnavailable("offline")
        return {"token": "guest-session", "expires_at": "2026-09-01T12:00:00Z"}

    async def upsert_user(self, external_event_ref: str, **payload):
        if self.unavailable:
            raise FestioMeUnavailable("offline")
        self.upserted_users.append({"event_id": external_event_ref, **payload})
        return {"id": "member-1", "role": payload["role"]}

    async def list_subgroups(self, external_event_ref: str):
        if self.unavailable:
            raise FestioMeUnavailable("offline")
        return self.subgroups

    async def list_groups(self, external_event_ref: str):
        if self.unavailable:
            raise FestioMeUnavailable("offline")
        return self.subgroups

    async def create_subgroup(self, external_event_ref: str, **payload):
        if self.unavailable:
            raise FestioMeUnavailable("offline")
        group = {"id": f"g{len(self.subgroups) + 1}", "is_primary": False,
                 "member_count": 0, "pending_request_count": 0, "rules_version": 0, **payload}
        self.subgroups.append(group)
        return group

    async def update_subgroup(self, external_event_ref: str, group_id: str, patch: dict):
        if self.unavailable:
            raise FestioMeUnavailable("offline")
        for group in self.subgroups:
            if group["id"] == group_id:
                group.update(patch)
                return group
        raise FestioMeUnavailable("FestioMe group not found")

    async def list_join_requests(self, external_event_ref: str, group_id: str, *, status="pending"):
        if self.unavailable:
            raise FestioMeUnavailable("offline")
        return [r for r in self.requests if r["group_id"] == group_id and r["status"] == status]

    async def approve_join_request(self, external_event_ref: str, group_id: str, request_id: str, *, role="member"):
        self.decisions.append(("approve", group_id, request_id, role))
        return {"id": "m1", "group_id": group_id, "display_name": "Guest", "role": role, "joined_at": "2026-09-01T00:00:00Z"}

    async def deny_join_request(self, external_event_ref: str, group_id: str, request_id: str):
        self.decisions.append(("deny", group_id, request_id))


@pytest.mark.asyncio
async def test_event_admin_can_read_and_enable_festiome(ctx):
    fake = FakeFestioMeClient()
    app.dependency_overrides[get_festiome_client] = lambda: fake
    await _enable_festiome_addon(ctx.ids["event_a"])
    ctx.login(ctx.ids["user_a"])

    status = await ctx.client.get(f'/api/events/{ctx.ids["event_a"]}/festiome/status')
    assert status.status_code == 200
    assert status.json() == {
        "configured": True,
        "available": True,
        "enabled": True,
        "festiome_id": "fm-1",
        "name": "A Wedding",
        "open_url": "/festiome/fm-1",
        "detail": None,
    }

    enabled = await ctx.client.post(f'/api/events/{ctx.ids["event_a"]}/festiome/enable')
    assert enabled.status_code == 200
    assert fake.enabled_with["external_event_ref"] == ctx.ids["event_a"]
    assert fake.enabled_with["external_org_ref"] == ctx.ids["org_a"]
    assert fake.enabled_with["owner_email"] == "alice@a.com"
    db_gen = app.dependency_overrides[get_db]()
    db = await anext(db_gen)
    try:
        event = await db.get(Event, ctx.ids["event_a"])
        assert event.festiome_enabled is True
        assert event.festiome_id == "fm-1"
        assert event.festiome_open_url == "/festiome/fm-1"
    finally:
        await db_gen.aclose()


@pytest.mark.asyncio
async def test_cross_tenant_user_cannot_probe_festiome_status(ctx):
    app.dependency_overrides[get_festiome_client] = lambda: FakeFestioMeClient()
    ctx.login(ctx.ids["user_b"])
    response = await ctx.client.get(f'/api/events/{ctx.ids["event_a"]}/festiome/status')
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_official_token_reconciles_event_group_membership(ctx, monkeypatch):
    fake = FakeFestioMeClient()
    app.dependency_overrides[get_festiome_client] = lambda: fake
    monkeypatch.setattr("app.config.settings.festiome_internal_token", "test-secret")
    event_id = ctx.ids["event_a"]
    await _enable_festiome_addon(event_id)
    async with _Session() as s:
        event = await s.get(Event, event_id)
        event.festiome_enabled = True
        await s.commit()

    ctx.login(ctx.ids["user_a"])
    invited = await ctx.client.post(
        f"/api/events/{event_id}/org-members",
        json={"email": "official-chat@a.com", "name": "Official Chat", "role": "staff"},
    )
    official = invited.json()["user"]
    assert (await ctx.client.post(
        f"/api/events/{event_id}/members", json={"user_id": official["id"]}
    )).status_code == 201

    from app.models import User
    async with _Session() as s:
        official_user = await s.get(User, official["id"])
    ctx.login(official_user)
    token = await ctx.client.post("/api/auth/festiome-token")
    assert token.status_code == 200
    assert fake.upserted_users == []  # Assignment alone grants no community access.
    async with _Session() as s:
        assignment = await s.scalar(select(EventUser).where(
            EventUser.event_id == event_id, EventUser.user_id == official["id"]))
        assignment.feature_permissions = {"festiome": "view"}
        await s.commit()
    token = await ctx.client.post("/api/auth/festiome-token")
    assert token.status_code == 200
    assert fake.upserted_users == [{
        "event_id": event_id,
        "subject": official["id"],
        "name": "Official Chat",
        "email": "official-chat@a.com",
        "role": "readonly",
    }]


@pytest.mark.asyncio
async def test_free_event_cannot_use_festiome(ctx):
    """FestioMe is a paid add-on: an unpaid event is refused at the plan gate."""
    app.dependency_overrides[get_festiome_client] = lambda: FakeFestioMeClient()
    ctx.login(ctx.ids["user_a"])
    response = await ctx.client.get(f'/api/events/{ctx.ids["event_a"]}/festiome/status')
    assert response.status_code == 402


@pytest.mark.asyncio
async def test_status_probe_is_soft_when_addon_off_but_actions_are_refused(ctx):
    """status is a read-only probe the Admin UI polls: it returns 200 with
    enabled=False when the add-on is off (never 400, which would spam the
    console). Mutating actions still hard-refuse."""
    fake = FakeFestioMeClient()
    app.dependency_overrides[get_festiome_client] = lambda: fake
    async with _Session() as s:
        ev = await s.get(Event, ctx.ids["event_a"])
        ev.is_paid = True  # paid, but festiome_addon_enabled stays False
        await s.commit()
    ctx.login(ctx.ids["user_a"])

    status = await ctx.client.get(f'/api/events/{ctx.ids["event_a"]}/festiome/status')
    assert status.status_code == 200
    assert status.json()["enabled"] is False
    assert "not enabled" in status.json()["detail"]

    # A mutating action (provisioning) is still refused at the add-on gate.
    enable = await ctx.client.post(f'/api/events/{ctx.ids["event_a"]}/festiome/enable')
    assert enable.status_code == 400


@pytest.mark.asyncio
async def test_organizer_manages_festiome_groups(ctx):
    fake = FakeFestioMeClient()
    app.dependency_overrides[get_festiome_client] = lambda: fake
    await _enable_festiome_addon(ctx.ids["event_a"])
    ctx.login(ctx.ids["user_a"])
    ev = ctx.ids["event_a"]

    created = await ctx.client.post(f"/api/events/{ev}/festiome/groups",
                                    json={"name": "VIP", "join_policy": "request"})
    assert created.status_code == 201
    group_id = created.json()["id"]
    assert created.json()["owner_subject"]

    listed = await ctx.client.get(f"/api/events/{ev}/festiome/groups")
    assert [g["name"] for g in listed.json()] == ["VIP"]
    assert any(u["event_id"] == ev and u["role"] == "admin" for u in fake.upserted_users)

    patched = await ctx.client.patch(f"/api/events/{ev}/festiome/groups/{group_id}",
                                     json={"join_policy": "open"})
    assert patched.status_code == 200 and patched.json()["join_policy"] == "open"

    fake.requests.append({"id": "r1", "group_id": group_id, "status": "pending", "display_name": "Ada"})
    reqs = await ctx.client.get(f"/api/events/{ev}/festiome/groups/{group_id}/join-requests")
    assert len(reqs.json()) == 1

    approve = await ctx.client.post(f"/api/events/{ev}/festiome/groups/{group_id}/join-requests/r1/approve",
                                    json={"role": "member"})
    assert approve.status_code == 200
    deny = await ctx.client.post(f"/api/events/{ev}/festiome/groups/{group_id}/join-requests/r2/deny")
    assert deny.status_code == 204
    assert ("approve", group_id, "r1", "member") in fake.decisions
    assert ("deny", group_id, "r2") in fake.decisions


@pytest.mark.asyncio
async def test_group_management_is_addon_gated(ctx):
    app.dependency_overrides[get_festiome_client] = lambda: FakeFestioMeClient()
    ctx.login(ctx.ids["user_a"])
    ev = ctx.ids["event_a"]
    # Free event: refused at the paid gate.
    assert (await ctx.client.get(f"/api/events/{ev}/festiome/groups")).status_code == 402
    # Paid but no add-on opt-in: refused at the add-on gate.
    async with _Session() as s:
        obj = await s.get(Event, ev)
        obj.is_paid = True
        await s.commit()
    assert (await ctx.client.get(f"/api/events/{ev}/festiome/groups")).status_code == 400


@pytest.mark.asyncio
async def test_festiome_outage_degrades_status_without_affecting_guesthub(ctx):
    app.dependency_overrides[get_festiome_client] = lambda: FakeFestioMeClient(unavailable=True)
    await _enable_festiome_addon(ctx.ids["event_a"])
    ctx.login(ctx.ids["user_a"])

    response = await ctx.client.get(f'/api/events/{ctx.ids["event_a"]}/festiome/status')
    assert response.status_code == 200
    assert response.json()["available"] is False
    assert "GuestHub is unaffected" in response.json()["detail"]

    # GuestHub's own health path remains independent from FestioMe.
    health = await ctx.client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_client_uses_only_internal_versioned_contract():
    seen = []

    async def handler(request: httpx.Request):
        seen.append((request.method, request.url.path, request.headers.get("authorization")))
        if request.method == "GET":
            return httpx.Response(404)
        return httpx.Response(201, json={"id": "fm-2", "enabled": True})

    client = FestioMeClient(
        "http://festiome.test",
        "secret",
        transport=httpx.MockTransport(handler),
    )
    status = await client.event_status("event-1")
    assert status.enabled is False
    await client.enable_for_event(
        external_event_ref="event-1",
        external_org_ref="org-1",
        name="Festio Launch",
        owner_subject="user-1",
        owner_name="Owner",
        owner_email="owner@example.com",
    )
    assert seen == [
        ("GET", "/internal/v1/guesthub/event-links/event-1", "Bearer secret"),
        ("POST", "/internal/v1/guesthub/event-links", "Bearer secret"),
    ]


@pytest.mark.asyncio
async def test_client_member_guest_token_and_announcement_contracts():
    seen = []

    async def handler(request: httpx.Request):
        seen.append((request.method, request.url.path, request.json if hasattr(request, "json") else None))
        return httpx.Response(200, json={"token": "t", "expires_at": "soon", "id": "m1"})

    # httpx Request has no json() helper; record bodies through paths/methods.
    async def simple_handler(request: httpx.Request):
        seen.append((request.method, request.url.path))
        return httpx.Response(200, json={"token": "t", "expires_at": "soon", "id": "m1"})

    client = FestioMeClient("http://festiome.test", "secret", transport=httpx.MockTransport(simple_handler))
    await client.upsert_guest("e1", guest_ref="g1", name="Guest One", email=None, phone=None, status="confirmed")
    await client.remove_guest("e1", "g1")
    await client.guest_token("e1", guest_ref="g1", name="Guest One", email=None)
    await client.publish_announcement(
        "e1", idempotency_key="a1", title="Update", body="Changed", kind="schedule",
        urgent=False, source_ref="s1",
    )
    assert seen == [
        ("PUT", "/internal/v1/guesthub/event-links/e1/members/g1"),
        ("DELETE", "/internal/v1/guesthub/event-links/e1/members/g1"),
        ("POST", "/internal/v1/guesthub/event-links/e1/guest-token"),
        ("POST", "/internal/v1/guesthub/event-links/e1/announcements"),
    ]


@pytest.mark.asyncio
async def test_guest_pass_exchange_requires_confirmed_matching_pass(ctx):
    fake = FakeFestioMeClient()
    app.dependency_overrides[get_festiome_client] = lambda: fake
    await _enable_festiome_addon(ctx.ids["event_a"])
    db_gen = app.dependency_overrides[get_db]()
    db = await anext(db_gen)
    try:
        guest = await db.scalar(select(Guest).where(Guest.event_id == ctx.ids["event_a"]))
        guest.rsvp_status = "confirmed"
        await db.commit()
        token = guest.qr_token
    finally:
        await db_gen.aclose()

    response = await ctx.client.post(
        f'/api/events/{ctx.ids["event_a"]}/festiome/guest-token',
        json={"pass_token": token},
    )
    assert response.status_code == 200
    assert response.json()["token"] == "guest-session"

    denied = await ctx.client.post(
        f'/api/events/{ctx.ids["event_a"]}/festiome/guest-token',
        json={"pass_token": "00000000-0000-0000-0000-000000000000"},
    )
    assert denied.status_code == 404


@pytest.mark.asyncio
async def test_no_rsvp_invitee_can_exchange_festiome_pass(ctx):
    fake = FakeFestioMeClient()
    app.dependency_overrides[get_festiome_client] = lambda: fake
    event_id = ctx.ids["event_a"]
    await _enable_festiome_addon(event_id)
    async with _Session() as s:
        event = await s.get(Event, event_id)
        event.rsvp_enabled = False
        event.festiome_enabled = True
        guest = await s.scalar(select(Guest).where(Guest.event_id == event_id))
        guest.rsvp_status = "invited"
        token = guest.qr_token
        await s.commit()

    allowed = await ctx.client.post(
        f"/api/events/{event_id}/festiome/guest-token",
        json={"pass_token": token},
    )
    assert allowed.status_code == 200
    assert allowed.json()["token"] == "guest-session"

    async with _Session() as s:
        guest = await s.scalar(select(Guest).where(Guest.event_id == event_id))
        guest.rsvp_status = "declined"
        await s.commit()
    denied = await ctx.client.post(
        f"/api/events/{event_id}/festiome/guest-token",
        json={"pass_token": token},
    )
    assert denied.status_code == 404


@pytest.mark.asyncio
async def test_announcement_is_queued_without_calling_festiome(ctx):
    await _enable_festiome_addon(ctx.ids["event_a"])
    ctx.login(ctx.ids["user_a"])
    response = await ctx.client.post(
        f'/api/events/{ctx.ids["event_a"]}/festiome/announcements',
        json={"title": "Room change", "body": "Meet in room B", "kind": "schedule"},
    )
    assert response.status_code == 202

    db_gen = app.dependency_overrides[get_db]()
    db = await anext(db_gen)
    try:
        row = await db.scalar(select(FestioMeOutbox).where(FestioMeOutbox.event_id == ctx.ids["event_a"]))
        assert row.command == "announcement.publish"
        assert row.status == "pending"
        assert row.payload["body"] == "Meet in room B"
    finally:
        await db_gen.aclose()


@pytest.mark.asyncio
async def test_reconcile_pushes_assigned_staff_into_group(ctx):
    """Reconcile provisions assigned staff up front so organizers see them in
    the roster without waiting for each staffer's own login."""
    from app.models import EventUser
    await _enable_festiome_addon(ctx.ids["event_a"])
    async with _Session() as s:
        s.add(EventUser(event_id=ctx.ids["event_a"], user_id=ctx.ids["user_b"].id, event_role="manager"))
        await s.commit()
    fake = FakeFestioMeClient()
    app.dependency_overrides[get_festiome_client] = lambda: fake
    ctx.login(ctx.ids["user_a"])
    response = await ctx.client.post(f'/api/events/{ctx.ids["event_a"]}/festiome/sync-guests')
    assert response.status_code == 202
    assert response.json()["staff_synced"] == 1
    pushed = {u["email"]: u["role"] for u in fake.upserted_users}
    assert pushed == {"bob@b.com": "moderator"}
