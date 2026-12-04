// Writes the server-rendered page into dist/index.html after `vite build`, so the published HTML carries
// the content and not only an empty root. Run by `npm run build`; it needs the SSR bundle in dist-ssr.
import { readFile, rm, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';

const here = (path) => fileURLToPath(new URL(path, import.meta.url));
const { render } = await import(here('./dist-ssr/entry-server.js'));

const indexPath = here('./dist/index.html');
const template = await readFile(indexPath, 'utf-8');
const marker = '<div id="root"></div>';
if (!template.includes(marker)) {
  throw new Error(`dist/index.html has no ${marker}; cannot prerender`);
}
await writeFile(indexPath, template.replace(marker, `<div id="root">${render()}</div>`));
await rm(here('./dist-ssr'), { recursive: true, force: true });
console.log('Prerendered dist/index.html');
