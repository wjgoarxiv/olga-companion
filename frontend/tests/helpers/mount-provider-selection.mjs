import { mkdtemp, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { rolldown } from 'rolldown';

const hookPath = fileURLToPath(new URL('../../src/useProviderSelection.ts', import.meta.url));
const ENTRY = '\0provider-selection-entry';
const API = '\0provider-selection-api';

const entrySource = `
import { createElement } from 'react';
import { createRoot } from 'react-dom/client';
import { useProviderSelection } from ${JSON.stringify(hookPath)};

// The probe renders nothing, so React needs only an element-shaped container to run effects.
export function mountHook(api) {
  globalThis.__providerSelectionApi = api;
  const doc = { nodeType: 9, addEventListener() {}, removeEventListener() {} };
  const container = {
    nodeType: 1, nodeName: 'DIV', tagName: 'DIV', namespaceURI: 'http://www.w3.org/1999/xhtml',
    ownerDocument: doc, addEventListener() {}, removeEventListener() {},
  };
  doc.documentElement = container;
  globalThis.window ??= globalThis;
  globalThis.HTMLIFrameElement ??= class {};
  const probe = { current: null };
  function Probe() {
    probe.current = useProviderSelection();
    return null;
  }
  const root = createRoot(container);
  root.render(createElement(Probe));
  return { probe, unmount: () => root.unmount() };
}
`;

const apiSource = `
export const loadProviderSelection = () => globalThis.__providerSelectionApi.load();
export const saveProviderSelection = (selection) => globalThis.__providerSelectionApi.save(selection);
`;

let mountPromise;

/** Bundle the real useProviderSelection once, with only its HTTP calls replaced. */
export function providerSelectionMounter() {
  mountPromise ??= (async () => {
    const bundle = await rolldown({
      input: ENTRY,
      platform: 'node',
      plugins: [{
        name: 'provider-selection-entry',
        resolveId: (id) => (id === ENTRY ? id : id === './providerSelectionApi' ? API : null),
        load: (id) => (id === ENTRY ? entrySource : id === API ? apiSource : null),
      }],
      resolve: { extensions: ['.tsx', '.ts', '.mjs', '.js'] },
      transform: { define: { 'process.env.NODE_ENV': '"production"' } },
    });
    const { output } = await bundle.generate({ format: 'esm' });
    const dir = await mkdtemp(join(tmpdir(), 'provider-selection-'));
    const file = join(dir, 'hook.mjs');
    await writeFile(file, output[0].code);
    return (await import(pathToFileURL(file).href)).mountHook;
  })();
  return mountPromise;
}
