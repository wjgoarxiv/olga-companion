import { useEffect, useRef, useState } from 'react';
import { loadProviderSelection, saveProviderSelection, type ProviderSelection } from './providerSelectionApi';
import type { ProviderInfo } from './types';

/** Keep the current choice while the lists still offer it; otherwise fall back to the first one offered. */
function fitToProviders(current: ProviderSelection, next: ProviderInfo[], keepProvider: boolean): ProviderSelection {
  const listed = next.find((candidate) => candidate.provider === current.provider);
  const selected = listed && (listed.has_catalog || keepProvider)
    ? listed
    : next.find((candidate) => candidate.has_catalog);
  if (!selected) return current;
  const model = selected.models.some((candidate) => candidate.id === current.model)
    ? current.model
    : selected.models[0]?.id ?? current.model;
  return { ...current, provider: selected.provider, model };
}

export function useProviderSelection() {
  // One value, so a list and the saved choice arriving together cannot mix one provider with another's model.
  const [selection, setSelection] = useState<ProviderSelection>({ provider: 'openai', model: '', variant: 'medium' });
  const [online, setOnline] = useState(false);
  const [selectionReady, setSelectionReady] = useState(false);
  const selectionReadyRef = useRef(false);
  // Only a choice made in the UI is saved; a fallback the app picks by itself must not replace the saved one.
  const chosenRef = useRef(false);

  function choose(change: Partial<ProviderSelection>) {
    chosenRef.current = true;
    setSelection((current) => ({ ...current, ...change }));
  }

  function applyRuntimeProviders(next: ProviderInfo[]) {
    const keepProvider = selectionReadyRef.current;
    setSelection((current) => fitToProviders(current, next, keepProvider));
  }

  useEffect(() => {
    if (!online) return;
    let cancelled = false;
    void loadProviderSelection()
      .then((saved) => {
        if (cancelled) return;
        if (saved) {
          chosenRef.current = false;
          setSelection(saved);
        }
        selectionReadyRef.current = true;
        setSelectionReady(true);
      })
      .catch(() => {
        if (cancelled) return;
        selectionReadyRef.current = true;
        setSelectionReady(true);
      });
    return () => {
      cancelled = true;
    };
  }, [online]);

  useEffect(() => {
    if (!chosenRef.current || !selectionReady || !selection.provider || !selection.model) return;
    chosenRef.current = false;
    void saveProviderSelection(selection).catch(() => undefined);
  }, [selectionReady, selection]);

  return {
    provider: selection.provider,
    setProvider: (provider: string) => choose({ provider }),
    model: selection.model,
    setModel: (model: string) => choose({ model }),
    effort: selection.variant,
    setEffort: (variant: string) => choose({ variant }),
    setOnline,
    applyRuntimeProviders,
  };
}
