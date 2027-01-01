import assert from 'node:assert/strict';
import test from 'node:test';
import { providerSelectionMounter } from './helpers/mount-provider-selection.mjs';

const models = (...ids) => ids.map((id) => ({ id }));
const OPENAI = { provider: 'openai', known: true, has_catalog: true, models: models('gpt-a', 'gpt-b') };
const CLAUDE = { provider: 'claude_cli', known: true, has_catalog: true, models: models('default', 'sonnet', 'opus', 'haiku') };
const LIST = [OPENAI, CLAUDE];
const SAVED = { provider: 'claude_cli', model: 'haiku', variant: 'medium' };

const settle = () => new Promise((resolve) => setTimeout(resolve, 20));

async function mounted(t) {
  const saves = [];
  let answer;
  const loading = new Promise((resolve, reject) => { answer = { resolve, reject }; });
  const mount = await providerSelectionMounter();
  const { probe, unmount } = mount({ load: () => loading, save: async (selection) => { saves.push(selection); } });
  t.after(unmount);
  await settle();
  const hook = () => probe.current;
  const shown = () => ({ provider: hook().provider, model: hook().model, variant: hook().effort });
  return { hook, shown, saves, answer };
}

test('a provider list arriving with the saved choice cannot replace the saved model', async (t) => {
  // 2027-01-01: opening the app rewrote the owner's saved haiku as "default".
  for (const listFirst of [true, false]) {
    const { hook, shown, saves, answer } = await mounted(t);
    hook().applyRuntimeProviders(LIST);
    hook().setOnline(true);
    await settle();
    if (listFirst) hook().applyRuntimeProviders(LIST);
    answer.resolve(SAVED);
    if (!listFirst) {
      await Promise.resolve();
      hook().applyRuntimeProviders(LIST);
    }
    await settle();
    hook().applyRuntimeProviders(LIST);
    await settle();
    assert.deepEqual(shown(), SAVED, `list first: ${listFirst}`);
    assert.deepEqual(saves.filter((saved) => saved.model !== 'haiku'), []);
  }
});

test('a fallback the app picks by itself is shown but never saved', async (t) => {
  const { hook, shown, saves, answer } = await mounted(t);
  hook().applyRuntimeProviders(LIST);
  hook().setOnline(true);
  answer.resolve(SAVED);
  await settle();
  hook().applyRuntimeProviders([OPENAI, { ...CLAUDE, models: models('default', 'sonnet') }]);
  await settle();
  assert.equal(shown().model, 'default');
  assert.deepEqual(saves.filter((saved) => saved.model !== 'haiku'), []);
});

test('a failed read of the saved choice does not overwrite it', async (t) => {
  const { hook, saves, answer } = await mounted(t);
  hook().applyRuntimeProviders(LIST);
  hook().setOnline(true);
  await settle();
  answer.reject(new Error('offline'));
  await settle();
  hook().applyRuntimeProviders(LIST);
  await settle();
  assert.deepEqual(saves, []);
});

test('a choice made by the user is saved once, as one consistent set', async (t) => {
  const { hook, shown, saves, answer } = await mounted(t);
  hook().applyRuntimeProviders(LIST);
  hook().setOnline(true);
  answer.resolve(SAVED);
  await settle();
  saves.length = 0;
  hook().setProvider('openai');
  hook().setModel('gpt-b');
  hook().setEffort('high');
  await settle();
  const chosen = { provider: 'openai', model: 'gpt-b', variant: 'high' };
  assert.deepEqual(shown(), chosen);
  assert.deepEqual(saves, [chosen]);
  hook().applyRuntimeProviders(LIST);
  await settle();
  assert.deepEqual(saves, [chosen]);
});
