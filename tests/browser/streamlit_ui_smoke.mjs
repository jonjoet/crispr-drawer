#!/usr/bin/env node
/** Drive the thin Streamlit UI through its governed M5 workflows. */

import { mkdirSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join, resolve } from 'node:path';

const require = createRequire(import.meta.url);
const { chromium } = require('playwright');

const [urlArg, artifactArg] = process.argv.slice(2);
if (!urlArg || !artifactArg) {
  throw new Error('usage: streamlit_ui_smoke.mjs APP_URL ARTIFACT_DIR');
}
const artifactRoot = resolve(artifactArg);
const downloadRoot = join(artifactRoot, 'downloads');
mkdirSync(downloadRoot, { recursive: true });
const failures = [];
const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ acceptDownloads: true, viewport: { width: 1500, height: 1000 } });
page.on('pageerror', error => failures.push(`pageerror: ${error.message}`));
page.on('console', message => {
  if (message.type() === 'error') failures.push(`console.error: ${message.text()}`);
});
page.on('requestfailed', request => failures.push(`requestfailed: ${request.url()}`));

async function chooseFixturePage(name) {
  await page.getByText(name, { exact: true }).first().click();
}

async function chooseSelect(label, option) {
  await page.getByLabel(label).click();
  await page.getByText(option, { exact: true }).last().click();
}

async function waitInput(label, expected) {
  const input = page.getByLabel(label);
  await input.waitFor();
  for (let attempt = 0; attempt < 100; attempt += 1) {
    if (await input.inputValue() === expected) return;
    await page.waitForTimeout(100);
  }
  throw new Error(`${label} did not become ${JSON.stringify(expected)}; got ${JSON.stringify(await input.inputValue())}`);
}

async function download(label, expectedName) {
  const [item] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: label }).click(),
  ]);
  if (item.suggestedFilename() !== expectedName) {
    throw new Error(`download name ${item.suggestedFilename()} != ${expectedName}`);
  }
  const destination = join(downloadRoot, expectedName);
  await item.saveAs(destination);
  if (readFileSync(destination).length < 100) throw new Error(`download too small: ${expectedName}`);
}

try {
  await page.goto(urlArg, { waitUntil: 'domcontentloaded', timeout: 60_000 });
  await page.getByRole('heading', { name: 'Genome onboarding and inspection' }).waitFor();
  await page.getByText(/broken-entry/).first().waitFor();

  await chooseFixturePage('Guide design');
  await page.getByRole('heading', { name: 'Guide design' }).waitFor();
  const genomeChoice = page.getByLabel('Ready guide-design genome');
  await genomeChoice.click();
  await page.getByRole('option', { name: 'Ready Alpha (ready-alpha)' }).waitFor();
  if (await page.getByRole('option', { name: /broken-entry/ }).count()) {
    throw new Error('invalid registry entry became selectable');
  }
  await page.keyboard.press('Escape');
  await page.getByLabel('Target FASTA').locator('input[type=file]').setInputFiles({
    name: 'My Targets.fasta',
    mimeType: 'text/plain',
    buffer: Buffer.from(`>target-good\n${'A'.repeat(80)}\n>target-bad\n${'R'.repeat(80)}\n`),
  });
  await page.getByText(/Copied.*My Targets.fasta.*unique disposable scratch/).waitFor();
  await waitInput('Output name', 'my-targets-guides');
  await page.getByLabel('PAM').fill('TTTA');
  await page.getByLabel('Output name').fill('browser-guide-result');
  await page.getByLabel('Maximum mismatches').fill('2');
  await page.getByLabel('Maximum mismatches').press('Tab');
  await waitInput('PAM', 'TTTA');
  await waitInput('Output name', 'browser-guide-result');

  await chooseSelect('Enzyme', 'Cas9');
  await waitInput('PAM', 'NGG');
  if ((await page.getByLabel('Guide length').inputValue()) !== '20') {
    throw new Error('Cas9 profile did not set guide length 20');
  }
  await page.getByLabel('PAM').fill('NAG');
  await page.getByRole('button', { name: 'Reset selected enzyme defaults' }).click();
  await waitInput('PAM', 'NGG');
  await waitInput('Output name', 'browser-guide-result');

  await chooseSelect('Enzyme', 'Cpf1 (Cas12a)');
  await waitInput('PAM', 'TTTM');
  if ((await page.getByLabel('Guide length').inputValue()) !== '21') {
    throw new Error('Cpf1 profile did not set guide length 21');
  }
  await page.getByRole('button', { name: 'Design guides' }).click();
  await page.getByText(/Completed.*browser-guide-result/).waitFor({ timeout: 60_000 });
  await page.getByText(/Target.*target-bad.*failed/).last().waitFor();
  await page.getByText('fixture candidate warning', { exact: false }).waitFor();
  await page.getByText('Guide result published', { exact: true }).first().waitFor();
  await page.getByText('disconnecting can interrupt an active run', { exact: false }).waitFor();
  await download('Download guide-design ZIP', 'browser-guide-result.jbrowse.zip');
  const guideMetadata = JSON.parse(readFileSync(
    join(artifactRoot, 'results', 'browser-guide-result', 'run_metadata.json'), 'utf8',
  ));
  if (guideMetadata.parameters.scoring_method !== 'KIM_2018') {
    throw new Error('advanced guide scorer was not recorded');
  }

  await chooseFixturePage('Homarm');
  await page.getByRole('heading', { name: 'Homarm complete-donor placement' }).waitFor();
  await page.getByLabel('Complete-donor FASTA').locator('input[type=file]').setInputFiles({
    name: 'Donor design.fa',
    mimeType: 'text/plain',
    buffer: Buffer.from(`>donor-design\n${'A'.repeat(1000)}\n`),
  });
  await page.getByText(/Copied.*Donor design.fa.*unique disposable scratch/).waitFor();
  await waitInput('Output name', 'donor-design-homarm');
  await page.getByRole('button', { name: 'Run Homarm' }).click();
  await page.getByText(/Completed.*donor-design-homarm/).waitFor({ timeout: 60_000 });
  await page.getByText(/Ambiguous placement for.*donor-design/).waitFor();
  await page.getByText('descriptive alignment evidence only', { exact: false }).waitFor();
  await page.getByText('Progress: completed', { exact: true }).waitFor();
  await download('Download Homarm ZIP', 'donor-design-homarm.jbrowse.zip');

  await chooseFixturePage('Completed results');
  await page.getByRole('heading', { name: 'Completed results' }).waitFor();
  const completed = page.getByRole('combobox').last();
  await completed.click();
  await page.getByRole('option', { name: /browser-guide-result/ }).waitFor();
  await page.getByRole('option', { name: /donor-design-homarm/ }).waitFor();
  await page.keyboard.press('Escape');
  await page.screenshot({ path: join(artifactRoot, 'streamlit-ui.png'), fullPage: true });
  if (failures.length) throw new Error(failures.join('\n'));
  console.log('streamlit browser smoke: PASS');
} finally {
  await page.close();
  await browser.close();
}
