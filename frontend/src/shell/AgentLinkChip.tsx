/* Status-bar sign of Agent Link: the connected AI tool and the tool it is running now, pulsing
   while a call runs. Hidden until any outside tool has been seen; opens Settings → AI tools. */
import type { ReactElement } from 'react';
import { useLocale } from '../i18n/index.ts';
import ProviderLogo from '../ProviderLogo';
import { useAgentLink } from '../agentLink';
import type { LinkSnapshot } from '../agentLinkModel.mjs';

export function AgentLinkChipView({ link, onOpen }: { readonly link: LinkSnapshot; readonly onOpen: () => void }): ReactElement | null {
  const { t } = useLocale();
  if (!link.paused && !link.connected && link.events.length === 0) return null;
  const state = link.paused ? 'paused' : link.activeTool ? 'running' : link.connected ? 'connected' : 'idle';
  const text = link.paused
    ? t('agentLink.chipPaused')
    : link.activeTool
      ? `${link.label ?? ''} · ${link.activeTool}`
      : link.connected ? t('agentLink.chipConnected', { name: link.label ?? '' }) : t('agentLink.chipIdle', { name: link.label ?? '' });
  return (
    <button
      type="button"
      className="wb-status-agent"
      data-link-state={state}
      title={text}
      aria-label={t('agentLink.chipAria', { status: text })}
      onClick={onOpen}
    >
      <span className="agent-link-pulse" aria-hidden="true" />
      {link.product && <ProviderLogo id={link.product} size={12} />}
      <span className="wb-status-agent-text">{text}</span>
    </button>
  );
}

export default function AgentLinkChip({ onOpen }: { readonly onOpen: () => void }): ReactElement | null {
  return <AgentLinkChipView link={useAgentLink()} onOpen={onOpen} />;
}
