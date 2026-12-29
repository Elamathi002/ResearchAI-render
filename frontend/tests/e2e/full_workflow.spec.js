import { expect, test } from '@playwright/test'

function buildMinimalPdfBuffer(text) {
  const safe = text.replace(/[()\\]/g, '')
  const stream = `BT /F1 12 Tf 72 720 Td (${safe}) Tj ET`
  const pdf = [
    '%PDF-1.4',
    '1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj',
    '2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj',
    '3 0 obj << /Type /Page /Parent 2 0 R /Resources << /Font << /F1 4 0 R >> >> /MediaBox [0 0 612 792] /Contents 5 0 R >> endobj',
    '4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj',
    `5 0 obj << /Length ${stream.length} >> stream\n${stream}\nendstream endobj`,
    'xref',
    '0 6',
    '0000000000 65535 f ',
    '0000000009 00000 n ',
    '0000000058 00000 n ',
    '0000000115 00000 n ',
    '0000000241 00000 n ',
    '0000000311 00000 n ',
    'trailer << /Size 6 /Root 1 0 R >>',
    'startxref',
    '420',
    '%%EOF',
  ].join('\n')
  return Buffer.from(pdf, 'utf-8')
}

test('full research workflow: register, upload, chat, reports, exports, subscription, logout', async ({ page }) => {
  const uniqueEmail = `e2e_${Date.now()}@research.edu`
  await page.goto('/')

  // Register account via auth modal
  const getStarted = page.getByRole('button', { name: /get started|sign up|create account|register/i }).first()
  await expect(getStarted).toBeVisible()
  await getStarted.click()

  await page.getByPlaceholder(/full name/i).or(page.getByLabel(/full name/i)).fill('Playwright Researcher')
  await page.getByPlaceholder(/email/i).or(page.getByLabel(/email/i)).fill(uniqueEmail)
  const passwordInputs = page.locator('input[type="password"]')
  await passwordInputs.nth(0).fill('StrongPass123!')
  if ((await passwordInputs.count()) > 1) {
    await passwordInputs.nth(1).fill('StrongPass123!')
  }
  const termsCheckbox = page.locator('input[type="checkbox"]').first()
  if (await termsCheckbox.isVisible()) {
    await termsCheckbox.check()
  }
  await page.getByRole('button', { name: /create account|register|sign up/i }).last().click()

  // Wait for authenticated dashboard shell
  await expect(page.getByRole('navigation')).toBeVisible({ timeout: 15000 })

  // Upload PDF workflow
  await page.getByRole('button', { name: /upload/i }).first().click()
  const fileInput = page.locator('input[type="file"]').first()
  await fileInput.setInputFiles({
    name: 'e2e_sample_paper.pdf',
    mimeType: 'application/pdf',
    buffer: buildMinimalPdfBuffer('Abstract E2E test research paper on distributed systems.'),
  })
  await page.getByRole('button', { name: /upload pdf|start upload|submit/i }).first().click()
  await expect(page.getByText(/e2e_sample_paper/i).first()).toBeVisible({ timeout: 20000 })

  // Assistant chat workflow (verifies UI + backend response or clear config message)
  await page.getByRole('button', { name: /ai assistant|chat/i }).first().click()
  const chatInput = page.locator('textarea, input[type="text"]').last()
  await chatInput.fill('Summarize my uploaded paper.')
  await page.getByRole('button', { name: /send/i }).first().click()
  await expect(page.locator('body')).toContainText(/summary|llama|research|e2e_sample_paper/i, { timeout: 20000 })

  // Reports & Exports workflow
  await page.getByRole('button', { name: /reports/i }).first().click()
  const titleInput = page.getByLabel(/title/i).or(page.getByPlaceholder(/title/i)).first()
  if (await titleInput.isVisible()) {
    await titleInput.fill('E2E Synthesis Report')
  }
  const topicInput = page.getByLabel(/topic/i).or(page.getByPlaceholder(/topic/i)).first()
  if (await topicInput.isVisible()) {
    await topicInput.fill('Distributed Systems')
  }
  await page.getByRole('button', { name: /generate report/i }).first().click()
  await expect(page.getByText(/E2E Synthesis Report/i).first()).toBeVisible({ timeout: 20000 })

  // Verify export download button triggers file download
  const downloadBtn = page.getByRole('button', { name: /download|export/i }).first()
  if (await downloadBtn.isVisible()) {
    const [download] = await Promise.all([
      page.waitForEvent('download', { timeout: 15000 }),
      downloadBtn.click(),
    ])
    expect(download.suggestedFilename()).toBeTruthy()
  }

  // Subscription view
  await page.getByRole('button', { name: /subscription|billing|plans/i }).first().click()
  await expect(page.getByText(/Subscription Plans/i)).toBeVisible({ timeout: 10000 })
  await expect(page.getByText(/Current Plan: FREE/i)).toBeVisible()

  // Logout workflow
  await page.getByRole('button', { name: /logout|sign out/i }).first().click()
  await expect(page.getByRole('button', { name: /get started|sign in|login/i }).first()).toBeVisible({
    timeout: 10000,
  })
})
