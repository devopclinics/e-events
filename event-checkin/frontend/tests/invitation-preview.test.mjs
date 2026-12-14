import test from 'node:test'
import assert from 'node:assert/strict'
import { invitationPreviewUrl, previewGuestHubLayout } from '../src/lib/invitationPreview.mjs'

for (const layout of ['classic', 'companion', 'journey', 'complete', 'app']) {
  test(`${layout} targets a GuestHub preview and preserves the selected layout`, () => {
    const url = new URL(invitationPreviewUrl('event/one', 'hub', layout, 2), 'https://festio.events')
    assert.equal(url.pathname, '/invite/event%2Fone')
    assert.equal(url.searchParams.get('studio-surface'), 'hub')
    assert.equal(previewGuestHubLayout(url.search, true), layout)
    assert.equal(url.hash, '#guest-hub')
    assert.equal(previewGuestHubLayout(url.search, false), null)
  })
}
test('Invitation view never applies a GuestHub override', () => {
  const url = new URL(invitationPreviewUrl('event', 'rsvp', 'app'), 'https://festio.events')
  assert.equal(url.searchParams.get('studio-surface'), 'rsvp')
  assert.equal(url.searchParams.has('studio-hub-layout'), false)
  assert.equal(previewGuestHubLayout('?studio-surface=rsvp&studio-hub-layout=app', true), null)
  assert.equal(previewGuestHubLayout('?studio-surface=hub&studio-hub-layout=unknown', true), null)
})
