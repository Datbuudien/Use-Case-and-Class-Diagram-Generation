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
    if (message.type() === 'error' || message.type() === 'warning') consoleProblems.push(message.text())
  })

  await page.goto('/playground')
  await page.getByTestId('open-sample-input').setInputFiles(SAMPLE_PATH)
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
