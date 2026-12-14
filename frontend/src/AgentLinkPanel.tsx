/* Agent Link (plans/agent-link-port.md row 3): which outside AI tool is connected, the tool it is
   running now, its latest calls with their result and time, and a switch that pauses every
   outside call. Shown at the top of Settings → Connect AI tools. */
import { useEffect, useState, type ReactElement } from 'react';
import { useLocale, type I18nKey } from './i18n/index.ts';
import ProviderLogo from './ProviderLogo';
import { agentLinkStore, useAgentLink } from './agentLink';
import { elapsedText, linkTone, type LinkEvent, type LinkSnapshot, type LinkState } from './agentLinkModel.mjs';

const STATE_KEY: Record<LinkState, I18nKey> = {
  connected: 'agentLink.state.connected',
  running: 'agentLink.state.running',
  ok: 'agentLink.state.ok',
  pending: 'agentLink.state.pending',
  error: 'agentLink.state.error',
  refused: 'agentLink.state.refused',
};

function clock(at: string | null): string {
  if (!at) return '';
  const date = new Date(at);
  if (Number.isNaN(date.getTime())) return '';
  return [date.getHours(), date.getMinutes(), date.getSeconds()].map((part) => String(part).padStart(2, '0')).join(':');
}

/** Seconds of the running call, ticking between polls. */
function useTicking(base: number | null, running: boolean): number | null {
  const [since, setSince] = useState(() => Date.now());
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { setSince(Date.now()); setNow(Date.now()); }, [base]);
  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => setNow(Date.now()), 100);
    return () => window.clearInterval(id);
  }, [running]);
  if (base === null) return null;
  return running ? base + (now - since) / 1000 : base;
}

export function LinkEventRow({ event }: { readonly event: LinkEvent }): ReactElement {
  const { t } = useLocale();
  const seconds = useTicking(event.elapsed, event.state === 'running');
  const tool = event.state === 'connected' ? t('agentLink.session') : event.tool;
  return (
    <li className="agent-link-event" data-state={event.state}>
      <ProviderLogo id={event.product} size={14} />
      <span className="agent-link-event-main">
        <span className="agent-link-event-head">
          <strong>{event.label}</strong>
          <code className="agent-link-tool">{tool}</code>
        </span>
        {event.summary && event.state === 'error' && <span className="agent-link-summary">{event.summary}</span>}
      </span>
      <span className={`agent-link-badge tone-${linkTone(event.state)}`}>{t(STATE_KEY[event.state])}</span>
      <span className="agent-link-meta">
        {seconds !== null && event.state !== 'connected' && <span className="agent-link-time">{elapsedText(seconds)}</span>}
        <time dateTime={event.at ?? undefined}>{clock(event.at)}</time>
      </span>
    </li>
  );
}

export function AgentLinkView({ link, onPause }: { readonly link: LinkSnapshot; readonly onPause: (paused: boolean) => void }): ReactElement {
  const { t } = useLocale();
  const active = link.events.find((event) => event.id === link.activeId) ?? null;
  const seconds = useTicking(active?.elapsed ?? null, active !== null);
  const status = link.paused
    ? t('agentLink.statusPaused')
    : link.connected ? t('agentLink.statusConnected') : link.lastSeenAt ? t('agentLink.statusIdle') : t('agentLink.statusNone');
  const state = link.paused ? 'paused' : active ? 'running' : link.connected ? 'connected' : 'idle';
  return (
    <article className="settings-card agent-link-card" data-link-state={state} aria-labelledby="agent-link-title">
      <div className="agent-link-top">
        <div className="agent-link-heading">
          <h3 id="agent-link-title" className="settings-h">{t('agentLink.title')}</h3>
          <p className="settings-note">{t('agentLink.lede')}</p>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={link.paused}
          className="agent-link-switch"
          onClick={() => onPause(!link.paused)}
        >
          <span className="agent-link-switch-track" aria-hidden="true"><span /></span>
          <span>{link.paused ? t('agentLink.resume') : t('agentLink.pause')}</span>
        </button>
      </div>
      <div className="agent-link-now" role="status" aria-live="polite">
        <span className="agent-link-pulse" aria-hidden="true" />
        {link.product && <ProviderLogo id={link.product} size={18} />}
        <span className="agent-link-now-text">
          <strong>{status}</strong>
          {link.label && <span>{link.label}{link.client ? <small className="agent-link-client"> · {link.client}</small> : null}</span>}
        </span>
        {active && (
          <span className="agent-link-active">
            {t('agentLink.running')} <code className="agent-link-tool">{active.tool}</code>
            <span className="agent-link-time">{elapsedText(seconds)}</span>
          </span>
        )}
      </div>
      {link.paused && <p className="agent-link-paused-note">{t('agentLink.pausedNote')}</p>}
      <h4 className="agent-link-sub">{t('agentLink.recent')}</h4>
      {link.events.length === 0
        ? <p className="settings-note agent-link-empty">{t('agentLink.empty')}</p>
        : (
          <ol className="agent-link-events">
            {link.events.slice(0, 12).map((event) => <LinkEventRow key={event.id} event={event} />)}
          </ol>
        )}
    </article>
  );
}

export default function AgentLinkPanel(): ReactElement {
  const link = useAgentLink();
  return <AgentLinkView link={link} onPause={(paused) => void agentLinkStore().setPaused(paused)} />;
}
