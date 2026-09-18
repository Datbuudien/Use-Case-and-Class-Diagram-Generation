import { expect, test } from '@playwright/test'
import { bearer, claimsOf, createProject, createShareLink, registerAccount } from './support/platform'

test.describe('projects, sharing and collaboration tokens through the gateway', () => {
  test('an invited viewer can open the project but not change it', async () => {
    const owner = await registerAccount('Chủ dự án')
    const guest = await registerAccount('Khách')
    const projectId = await createProject(owner, 'Cổng API — hệ thống đặt vé')
    const token = await createShareLink(owner, projectId, 'viewer')

    const redeemed = await guest.api.post(`/api/share/${token}/redeem`, { headers: bearer(guest.accessToken) })
    expect(redeemed.status(), await redeemed.text()).toBe(200)
    expect(await redeemed.json()).toMatchObject({ projectId, role: 'viewer' })

    const mine = await guest.api.get('/api/projects', { headers: bearer(guest.accessToken) })
    expect(await mine.json()).toContainEqual(
      expect.objectContaining({ id: projectId, role: 'viewer', name: 'Cổng API — hệ thống đặt vé' }),
    )

    const rename = await guest.api.patch(`/api/projects/${projectId}`, {
      headers: bearer(guest.accessToken),
      data: { name: 'Đổi trộm' },
    })
    expect(rename.status()).toBe(403)

    const unchanged = await owner.api.get(`/api/projects/${projectId}`, { headers: bearer(owner.accessToken) })
    expect(await unchanged.json()).toMatchObject({ name: 'Cổng API — hệ thống đặt vé' })

    await Promise.all([owner.api.dispose(), guest.api.dispose()])
  })

  /** The role travels inside the collaboration token, so the collaboration server can refuse a viewer's writes. */
  test('hands a viewer a collaboration token that says viewer', async () => {
    const owner = await registerAccount('Chủ dự án')
    const guest = await registerAccount('Khách xem')
    const projectId = await createProject(owner, 'Sơ đồ lớp thư viện')
    const token = await createShareLink(owner, projectId, 'viewer')
    await guest.api.post(`/api/share/${token}/redeem`, { headers: bearer(guest.accessToken) })

    const issued = await guest.api.post(`/api/projects/${projectId}/collab-token`, {
      headers: bearer(guest.accessToken),
    })

    expect(issued.status(), await issued.text()).toBe(200)
    const body = (await issued.json()) as { token: string; role: string; expiresIn: number }
    expect(body).toMatchObject({ role: 'viewer', expiresIn: 300 })
    expect(claimsOf(body.token)).toMatchObject({
      iss: 'uml-auth',
      aud: 'uml-collab',
      sub: guest.id,
      pid: projectId,
      role: 'viewer',
    })

    await Promise.all([owner.api.dispose(), guest.api.dispose()])
  })

  test('a share token is handed out once and never appears again', async () => {
    const owner = await registerAccount('Chủ dự án')
    const projectId = await createProject(owner, 'Chia sẻ một lần')
    const token = await createShareLink(owner, projectId, 'editor')

    const links = await owner.api.get(`/api/projects/${projectId}/share-links`, {
      headers: bearer(owner.accessToken),
    })

    expect(await links.text()).not.toContain(token)
    await owner.api.dispose()
  })

  test('a stranger is told the project does not exist rather than that it is forbidden', async () => {
    const owner = await registerAccount('Chủ dự án')
    const stranger = await registerAccount('Người lạ')
    const projectId = await createProject(owner, 'Riêng tư')

    const response = await stranger.api.get(`/api/projects/${projectId}`, { headers: bearer(stranger.accessToken) })

    expect(response.status()).toBe(404)
    await Promise.all([owner.api.dispose(), stranger.api.dispose()])
  })

  test('keeps the internal API unreachable from outside', async () => {
    const owner = await registerAccount('Chủ dự án')
    const projectId = await createProject(owner, 'Không lộ nội bộ')

    const internal = await owner.api.get(`/api/projects/internal/projects/${projectId}/access?userId=${owner.id}`, {
      headers: bearer(owner.accessToken),
    })

    expect(internal.status()).toBe(404)
    await owner.api.dispose()
  })
})
