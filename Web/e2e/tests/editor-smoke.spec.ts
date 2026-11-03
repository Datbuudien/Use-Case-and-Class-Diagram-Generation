// Editor smoke test on the local playground (no backend): open a dataset sample, check what is drawn against the
// file, add a class, connect an inheritance, and export the IR, which must pass the same lint as the dataset.
import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { expect, test, type Download, type Locator, type Page } from '@playwright/test'
import { lintClass, lintUseCase, type ClassDiagram, type UseCaseDiagram } from '@uml/diagram-core'

const SAMPLE_PATH = fileURLToPath(new URL('../../../ml/schema/samples/sample_007.json', import.meta.url))

type SampleFile = { usecase: UseCaseDiagram; class: ClassDiagram }

async function exportAs(page: Page, format: 'json' | 'png' | 'svg'): Promise<Download> {
  await page.getByTestId('export-menu').click()
  const download = page.waitForEvent('download')
  await page.getByTestId(`export-${format}`).click()
  return download
}

const classNode = (canvas: Locator, name: string) =>
  canvas
    .getByTestId('node-classifier')
    .filter({ has: canvas.page().getByTestId('class-name').getByText(name, { exact: true }) })

test('opens sample_007, adds an inheritance and exports lint-clean IR', async ({ page }) => {
  const sample = JSON.parse(await readFile(SAMPLE_PATH, 'utf8')) as SampleFile
  const consoleProblems: string[] = []
  page.on('pageerror', (error) => consoleProblems.push(error.message))
  page.on('console', (message) => {
    // React Flow's development build warns once that the attribution is hidden (proOptions); it is not a problem.
    if (message.text().startsWith('React Flow: It seems like you are hiding the attribution')) return
    if (message.type() === 'error' || message.type() === 'warning') consoleProblems.push(message.text())
  })

  await page.goto('/playground')
  await page.getByTestId('import-input').setInputFiles(SAMPLE_PATH)
  const canvas = page.getByTestId('diagram-canvas')
  const problems = page.getByTestId('problems-panel')

  await test.step('the use case diagram shows every element of the file', async () => {
    await expect(canvas).toHaveAttribute('data-diagram-type', 'usecase')
    await expect(canvas.getByTestId('node-actor')).toHaveCount(sample.usecase.actors.length)
    await expect(canvas.getByTestId('node-usecase')).toHaveCount(sample.usecase.useCases.length)
    await expect(canvas.getByTestId('node-system')).toHaveCount(1)
    await expect(canvas.locator('.react-flow__edge')).toHaveCount(sample.usecase.relations.length)
    await expect(problems).toHaveAttribute('data-count', '0')
  })

  await page.locator('[role="tab"][data-diagram-type="class"]').click()

  await test.step('the class diagram shows every element of the file', async () => {
    await expect(canvas).toHaveAttribute('data-diagram-type', 'class')
    await expect(canvas.getByTestId('node-classifier')).toHaveCount(sample.class.classes.length)
    await expect(canvas.locator('.react-flow__edge')).toHaveCount(sample.class.relations.length)
    await expect(problems).toHaveAttribute('data-count', '0')
  })

  const parent = sample.class.classes.find((classifier) => classifier.kind === 'class')
  if (!parent) throw new Error('sample_007 has no class to inherit from')

  await test.step('add a class and connect it to a parent with an inheritance', async () => {
    await page.getByTestId('palette-class').click()
    await expect(canvas.getByTestId('node-classifier')).toHaveCount(sample.class.classes.length + 1)
    await expect(classNode(canvas, 'Class1')).toBeVisible()

    await page.locator('#relation-tool').click()
    await page.getByRole('option', { name: 'inheritance', exact: true }).click()
    await page.locator('.react-flow__controls-fitview').click()

    const from = classNode(canvas, 'Class1').locator('.react-flow__handle-top.source')
    const to = classNode(canvas, parent.name).locator('.react-flow__handle-bottom.source')
    await from.dragTo(to)
    await expect(canvas.locator('.react-flow__edge')).toHaveCount(sample.class.relations.length + 1)
    await expect(problems).toHaveAttribute('data-count', '0')
  })

  await test.step('the exported IR passes lint and contains the edit', async () => {
    const download = await exportAs(page, 'json')
    expect(download.suggestedFilename()).toBe('class.json')
    const ir = JSON.parse(await readFile(await download.path(), 'utf8')) as ClassDiagram
    expect(lintClass(ir)).toEqual([])
    expect(ir.classes).toHaveLength(sample.class.classes.length + 1)
    const child = ir.classes.find((classifier) => classifier.name === 'Class1')
    const parentId = ir.classes.find((classifier) => classifier.name === parent.name)?.id
    expect(ir.relations).toContainEqual({ id: expect.any(String), type: 'inheritance', from: child?.id, to: parentId })
    // The untouched use case diagram of the sample stays lint clean too.
    expect(lintUseCase(sample.usecase)).toEqual([])
  })

  await test.step('PNG and SVG images are exported', async () => {
    const png = await readFile(await (await exportAs(page, 'png')).path())
    expect(png.subarray(0, 4)).toEqual(Buffer.from([0x89, 0x50, 0x4e, 0x47]))
    expect(png.byteLength).toBeGreaterThan(20_000)
    const svg = await readFile(await (await exportAs(page, 'svg')).path(), 'utf8')
    expect(svg.startsWith('<svg')).toBe(true)
    expect(svg).toContain('uml-hollow-triangle')
  })

  expect(consoleProblems).toEqual([])
})

/** What is read of a React Flow node wrapper in the page (this project has no DOM types: tsconfig lib is ES only). */
type NodeWrapper = { offsetWidth: number; offsetHeight: number; style: { transform: string } }

/** Flow coordinates of a node (React Flow places it with a translate) and its unscaled size. */
const flowBox = (node: Locator) =>
  node.evaluate((element) => {
    const wrapper = element.closest('.react-flow__node') as unknown as NodeWrapper
    const [x, y] = (wrapper.style.transform.match(/-?[\d.]+/g) ?? []).map(Number)
    return { x: x ?? 0, y: y ?? 0, w: wrapper.offsetWidth, h: wrapper.offsetHeight }
  })

/** Last point of an edge path (`M x,y L x,y` or `M x,y Q cx,cy x,y`), in flow coordinates. */
const pathEnd = async (edge: Locator) => {
  const d = (await edge.locator('path.react-flow__edge-path').getAttribute('d')) ?? ''
  const numbers = (d.match(/-?[\d.]+/g) ?? []).map(Number)
  return { x: numbers.at(-2) ?? Number.NaN, y: numbers.at(-1) ?? Number.NaN }
}

/** Drags with intermediate moves: React Flow only starts a drag after the pointer has travelled (KI-023). */
async function dragBy(page: Page, from: { x: number; y: number }, dx: number, dy: number) {
  await page.mouse.move(from.x, from.y)
  await page.mouse.down()
  for (let step = 1; step <= 10; step += 1) await page.mouse.move(from.x + (dx * step) / 10, from.y + (dy * step) / 10)
  await page.mouse.up()
}

test('a relation keeps the anchor it was dropped on when its node moves', async ({ page }) => {
  await page.goto('/playground')
  await page.locator('[role="tab"][data-diagram-type="class"]').click()
  const canvas = page.getByTestId('diagram-canvas')
  await page.getByTestId('palette-class').click()
  await page.getByTestId('palette-class').click()
  const source = classNode(canvas, 'Class1')
  const target = classNode(canvas, 'Class2')
  await expect(target).toBeVisible()

  await page.locator('#relation-tool').click()
  await page.getByRole('option', { name: 'inheritance', exact: true }).click()

  // Dropped on the body of the target, a few pixels inside its top side, two thirds along it: no handle is there.
  const handle = source.locator('.react-flow__handle-bottom.source')
  const box = (await target.boundingBox())!
  const drop = { x: box.x + box.width * (2 / 3), y: box.y + 4 }
  await handle.hover()
  await page.mouse.down()
  for (let step = 1; step <= 10; step += 1) {
    const start = (await handle.boundingBox())!
    await page.mouse.move(start.x + (drop.x - start.x) * (step / 10), start.y + (drop.y - start.y) * (step / 10))
  }
  await page.mouse.up()
  const edge = canvas.locator('.react-flow__edge')
  await expect(edge).toHaveCount(1)

  const relative = async () => {
    const node = await flowBox(target)
    const end = await pathEnd(edge)
    return { u: (end.x - node.x) / node.w, v: (end.y - node.y) / node.h }
  }
  const before = await relative()
  // On the top side, about where it was dropped — not in the middle, where a floating edge would aim.
  expect(before.v).toBeCloseTo(0, 1)
  expect(before.u).toBeGreaterThan(0.55)

  const header = (await target.getByTestId('class-name').boundingBox())!
  await dragBy(page, { x: header.x + header.width / 2, y: header.y + header.height / 2 }, 260, 180)
  const after = await relative()
  expect(after.u).toBeCloseTo(before.u, 2)
  expect(after.v).toBeCloseTo(before.v, 2)

  await test.step('dragging the end grip slides the anchor along the outline, and it stays there', async () => {
    await edge.click()
    const grip = page.getByTestId('edge-grip-to')
    const at = (await grip.boundingBox())!
    const node = (await target.boundingBox())!
    // Towards the left end of the same side.
    await dragBy(page, { x: at.x + at.width / 2, y: at.y + at.height / 2 }, node.x + 10 - (at.x + at.width / 2), 0)
    const moved = await relative()
    expect(moved.v).toBeCloseTo(0, 1)
    expect(moved.u).toBeLessThan(0.2)
    await page
      .getByTestId('diagram-canvas')
      .locator('.react-flow__pane')
      .click({ position: { x: 5, y: 5 } })
    const kept = await relative()
    expect(kept.u).toBeCloseTo(moved.u, 2)
  })

  await test.step('"Automatic" lets the relation float again', async () => {
    await edge.click({ button: 'right' })
    await page.getByTestId('edge-unpin').click()
    await expect.poll(async () => (await relative()).u).not.toBeCloseTo(before.u, 2)
  })
})
