import test from 'node:test'
import assert from 'node:assert/strict'
import { shouldEnterGuestHub, invitationLookupUrl, experienceGuestHubEligible } from '../src/lib/guestHubEntry.mjs'

test('explicit shared registration beats a saved confirmed pass', () => {
  for (const hash of ['#/rsvp/register', '#/rsvp/register?next=home']) {
    assert.equal(shouldEnterGuestHub({hasToken:true,personalLink:false,hash}), false)
  }
})
test('personal invitations and this-visit confirmations retain their hub', () => {
  assert.equal(shouldEnterGuestHub({hasToken:true,personalLink:true,hash:'#/rsvp/register'}), true)
  assert.equal(shouldEnterGuestHub({hasToken:true,personalLink:false,hash:'#/rsvp/register',confirmedThisVisit:true}), true)
})
test('returning guests keep their hub on ordinary entry and GuestHub links', () => {
  for (const hash of ['', '#guest-hub', '#/hub/home']) assert.equal(shouldEnterGuestHub({hasToken:true,personalLink:false,hash}), true)
  assert.equal(shouldEnterGuestHub({hasToken:false,personalLink:false,hash:''}), false)
})
test('lookup links stay on the event and only appear for closed registration', () => {
  const event={id:'event',rsvp_enabled:true,invite_mode:'closed',rsvp_token:'share-token'}
  assert.equal(invitationLookupUrl(event),'/rsvp/share-token#/rsvp/register')
  assert.equal(invitationLookupUrl({...event,rsvp_token:null}),'/invite/event#/rsvp/register')
  assert.equal(invitationLookupUrl({...event,rsvp_enabled:false}),'')
  assert.equal(invitationLookupUrl({...event,invite_mode:'open'}),'')
})

test('enabling Experience never bypasses an outstanding RSVP',()=>{
  for (const status of ['invited','pending','waitlisted','declined',undefined]) assert.equal(experienceGuestHubEligible({experienceEnabled:true,rsvpEnabled:true,rsvpStatus:status}),false);
  assert.equal(experienceGuestHubEligible({experienceEnabled:true,rsvpEnabled:true,rsvpStatus:'confirmed'}),true);
  assert.equal(experienceGuestHubEligible({experienceEnabled:true,rsvpEnabled:false,rsvpStatus:'invited'}),true);
  assert.equal(experienceGuestHubEligible({experienceEnabled:false,rsvpEnabled:false,rsvpStatus:'invited'}),false);
});
