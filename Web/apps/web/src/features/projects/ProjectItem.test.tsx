import { screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { messages } from '@/messages'
import { fakeApi, json, problem } from '@/test/fake-api'
import { renderWithProviders } from '@/test/render'
import { ProjectItem } from './ProjectItem'
import type { Project, ProjectRole } from './api'

const ME = 'u1'

const project = (role: ProjectRole): Project => ({
  id: 'p1',
  name: 'Hệ thống bán vé',
  ownerId: role === 'owner' ? ME : 'u2',
  visibility: 'private',
  role,
  createdAt: '2026-09-18T08:00:00Z',
  updatedAt: '2026-09-18T09:00:00Z',
})

/** The item with its menu open, where everything but opening and sharing the project is. */
const renderItem = async (role: ProjectRole) => {
  const view = renderWithProviders(<ProjectItem project={project(role)} currentUserId={ME} />)
  await view.user.click(screen.getByTestId('project-menu'))
  await screen.findByRole('menu')
  return view
}

afterEach(() => vi.unstubAllGlobals())

/**
 * The service decides every one of these calls again, and answers 403 or 404 to anybody who is not allowed. What is
 * checked here is the other half: an action that cannot succeed is not offered in the first place.
 */
describe('a project in the dashboard', () => {
  it('offers an owner sharing, renaming and deleting, and no way to leave', async () => {
    fakeApi({})

    await renderItem('owner')

    expect(screen.getByTestId('project-share')).toBeInTheDocument()
    expect(screen.getByTestId('project-rename')).toBeInTheDocument()
    expect(screen.getByTestId('project-delete')).toBeInTheDocument()
    // An owner leaves by handing the project on first; the server refuses the last owner leaving.
    expect(screen.queryByTestId('project-leave')).not.toBeInTheDocument()
  })

  it('lets an editor rename and leave, but not share or delete', async () => {
    fakeApi({})

    await renderItem('editor')

    expect(screen.getByTestId('project-rename')).toBeInTheDocument()
    expect(screen.getByTestId('project-leave')).toBeInTheDocument()
    expect(screen.queryByTestId('project-share')).not.toBeInTheDocument()
    expect(screen.queryByTestId('project-delete')).not.toBeInTheDocument()
  })

  it('leaves a viewer with opening and leaving only', async () => {
    fakeApi({})

    await renderItem('viewer')

    // The open menu hides the page behind it from assistive technology.
    expect(screen.getByRole('link', { name: /Hệ thống bán vé/, hidden: true })).toHaveAttribute('href', '/p/p1')
    expect(screen.getByTestId('project-leave')).toBeInTheDocument()
    expect(screen.queryByTestId('project-rename')).not.toBeInTheDocument()
    expect(screen.queryByTestId('project-share')).not.toBeInTheDocument()
    expect(screen.queryByTestId('project-delete')).not.toBeInTheDocument()
  })

  it('renames a project with the name it was given', async () => {
    let sent: unknown = null
    const api = fakeApi({
      'PATCH /api/projects/p1': ({ body }) => {
        sent = body
        return json({ ...project('owner'), name: 'Bán vé xem phim' })
      },
    })

    const { user } = await renderItem('owner')
    await user.click(screen.getByTestId('project-rename'))
    const field = await screen.findByLabelText(messages.projects.name)
    await user.clear(field)
    await user.type(field, '  Bán vé xem phim  ')
    await user.click(screen.getByTestId('rename-project-submit'))

    expect(api.calledWith('PATCH /api/projects/p1')).toBe(1)
    // Typed spaces around the name are not part of it.
    expect(sent).toEqual({ name: 'Bán vé xem phim' })
  })

  it('refuses to send an empty name instead of letting the server answer it', async () => {
    const api = fakeApi({})

    const { user } = await renderItem('owner')
    await user.click(screen.getByTestId('project-rename'))
    await user.clear(await screen.findByLabelText(messages.projects.name))
    await user.click(screen.getByTestId('rename-project-submit'))

    expect(await screen.findByRole('alert')).toHaveTextContent(messages.projects.nameRequired)
    expect(api.calledWith('PATCH /api/projects/p1')).toBe(0)
  })

  it('deletes only once the question has been answered', async () => {
    const api = fakeApi({ 'DELETE /api/projects/p1': () => new Response(null, { status: 204 }) })

    const { user } = await renderItem('owner')
    await user.click(screen.getByTestId('project-delete'))

    expect(await screen.findByText(messages.projects.deleteDescription('Hệ thống bán vé'))).toBeInTheDocument()
    expect(api.calledWith('DELETE /api/projects/p1')).toBe(0)

    await user.click(screen.getByTestId('confirm-delete-project'))

    expect(api.calledWith('DELETE /api/projects/p1')).toBe(1)
  })

  it('leaves a shared project by removing the signed-in account from it', async () => {
    const api = fakeApi({ [`DELETE /api/projects/p1/members/${ME}`]: () => new Response(null, { status: 204 }) })

    const { user } = await renderItem('viewer')
    await user.click(screen.getByTestId('project-leave'))
    await user.click(await screen.findByTestId('confirm-leave-project'))

    expect(api.calledWith(`DELETE /api/projects/p1/members/${ME}`)).toBe(1)
  })

  /** A refusal has to stay on screen: closing the question would look as if the project had been deleted. */
  it('keeps the question open and explains a refusal', async () => {
    fakeApi({ 'DELETE /api/projects/p1': () => problem(403, 'forbidden') })

    const { user } = await renderItem('owner')
    await user.click(screen.getByTestId('project-delete'))
    await user.click(await screen.findByTestId('confirm-delete-project'))

    expect(await screen.findByRole('alert')).toHaveTextContent(messages.errors.forbidden)
    expect(screen.getByTestId('confirm-delete-project')).toBeInTheDocument()
  })
})
