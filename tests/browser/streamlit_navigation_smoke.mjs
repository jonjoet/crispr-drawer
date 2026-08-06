#!/usr/bin/env node
/** Confirm the production multipage entrypoint exposes every governed M5 page. */

import { createRequire } from 'node:module';
import { join, resolve } from 'node:path';

const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const [urlArg, artifactArg] = process.argv.slice(2);
if (!urlArg || !artifactArg) {
  throw new Error('usage: streamlit_navigation_smoke.mjs APP_URL ARTIFACT_DIR');
}
const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
const failures = [];
page.on('pageerror', error => failures.push(`pageerror: ${error.message}`));
page.on('console', message => {
  if (message.type() === 'error') failures.push(`console.error: ${message.text()}`);
});

try {
  await page.goto(urlArg, { waitUntil: 'domcontentloaded', timeout: 60_000 });
  await page.getByRole('heading', { name: 'The CRISPR Drawer' }).waitFor();
  for (const [link, heading] of [
    ['Genomes', 'Genome onboarding and inspection'],
    ['Guide Design', 'Guide design'],
    ['Homarm', 'Homarm complete-donor placement'],
    ['Completed Results', 'Completed results'],
  ]) {
    await page.getByRole('link', { name: link, exact: true }).click();
    await page.getByRole('heading', { name: heading }).waitFor();
  }
  await page.screenshot({ path: join(resolve(artifactArg), 'streamlit-navigation.png'), fullPage: true });
  if (failures.length) throw new Error(failures.join('\n'));
  console.log('streamlit production navigation: PASS');
} finally {
  await page.close();
  await browser.close();
}
