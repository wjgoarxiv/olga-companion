/* "How it connects" (plans/agent-link-port.md row 5): a short replay of how an outside AI tool
   registers OLGA Companion from its own side. A CLI pastes its real `mcp add` line (this PC's
   path, secret masked) and prints what that CLI prints; a desktop app opens its MCP file from its
   own menu and the entry appears in it. Copy is the main action and asks the app for a fresh
   secret; "Let the app add it" writes the file for tools the app can write. The windows are
   simplified drawings. */
import { useCallback, useEffect, useRef, useState, type ReactElement } from 'react';
import { createPortal } from 'react-dom';
import { useLocale } from './i18n/index.ts';
import ProviderLogo from './ProviderLogo';
import { Button } from './ui/Button';
import { apiFetch } from './sessionTransport';
import { jsonOrThrow } from './sessionResponse';
import {
  ENTRY_NAME, LINE_MS, PASTE_MS, copyLabelKey, fileLines, fileName, isApp, registerMarks, typed,
  type FileLine, type RegisterMarks,
} from './connectGuide.mjs';
import type { AiTool, AiToolGuide, AiToolOutcome } from './AiToolsPanel';

type CopyState = 'idle' | 'busy' | 'copied' | 'manual' | 'failed';

async function copyText(product: string): Promise<string> {
  const payload = (await jsonOrThrow(await apiFetch(`/api/ai-tools/${product}/command`, { method: 'POST' }))) as { text?: unknown };
  if (typeof payload.text !== 'string') throw new TypeError();
  return payload.text;
}

function WinBar({ title, sub }: { readonly title: string; readonly sub?: string }) {
  return (
    <header className="cp-win-bar">
      <span className="cp-win-dots" aria-hidden="true"><i /><i /><i /></span>
      <span className="cp-win-title">{title}</span>
      {sub && <span className="cp-win-sub">{sub}</span>}
    </header>
  );
}

function CliScene({ tool, guide, command, now, marks }: {
  readonly tool: AiTool; readonly guide: AiToolGuide; readonly command: string; readonly now: number; readonly marks: RegisterMarks;
}) {
  const done = now >= marks.typedAt;
  const printed = now >= marks.outAt;
  const prompt = guide.prompt ?? '>';
  const output = guide.output ?? [];
  return (
    <section className="cp-win cp-term" aria-label={tool.label}>
      <WinBar title={guide.terminal ?? tool.label} sub={tool.label} />
      <div className="cp-term-screen">
        <p className="cp-sr">{command}</p>
        <p className="cp-term-line" aria-hidden="true">
          <span className="cp-prompt">{prompt}</span> {typed(command, now, 600, PASTE_MS)}{!done && <span className="cp-cursor" />}
        </p>
        {printed && output.map((line, index) => <p key={index} className={index === 0 ? 'cp-term-ok' : 'cp-term-dim'}>{line}</p>)}
        {printed && <p className="cp-term-line" aria-hidden="true"><span className="cp-prompt">{prompt}</span> <span className="cp-cursor" /></p>}
      </div>
    </section>
  );
}

function AppScene({ tool, guide, lines, now, marks }: {
  readonly tool: AiTool; readonly guide: AiToolGuide; readonly lines: readonly FileLine[]; readonly now: number; readonly marks: RegisterMarks;
}) {
  if (now >= marks.fileAt) {
    let added = 0;
    const file = fileName(tool.path);
    return (
      <section className="cp-win cp-file" aria-label={file}>
        <WinBar title={file} sub={tool.path ?? undefined} />
        <ol className="cp-file-lines">
          {lines.map((line, index) => {
            if (line.mark === 'add') {
              const at = marks.linesAt + added * LINE_MS;
              added += 1;
              if (now < at) return null;
            }
            return (
              <li key={index} data-mark={line.mark}>
                <span className="cp-gutter" aria-hidden="true">{line.mark === 'add' ? '+' : ''}</span>
                <code>{line.text}</code>
              </li>
            );
          })}
        </ol>
      </section>
    );
  }
  const pressed = now >= marks.pressAt;
  return (
    <section className="cp-win cp-app" aria-label={tool.label}>
      <WinBar title={guide.window ?? tool.label} />
      <div className="cp-app-body">
        <nav className="cp-app-nav" aria-hidden="true">
          {(guide.nav ?? []).map((item, index) => <span key={item} data-on={index === 1 && now >= marks.menuAt ? 'true' : 'false'}>{item}</span>)}
        </nav>
        <div className="cp-app-main">
          {now >= marks.menuAt && (
            <>
              <p className="cp-app-head">{guide.panel}</p>
              <span className="cp-fake-button" data-on={pressed ? 'true' : 'false'}>{guide.button}</span>
            </>
          )}
        </div>
      </div>
    </section>
  );
}

export default function ConnectPreview({ tools, initialId, busy, outcome, onConnect, onChanged, onClose }: {
  readonly tools: readonly AiTool[];
  readonly initialId: string;
  readonly busy: boolean;
  /** The result of "Let the app add it" for the shown tool's row. */
  readonly outcome: AiToolOutcome;
  readonly onConnect: (product: string) => void;
  readonly onChanged: () => void;
  readonly onClose: () => void;
}): ReactElement | null {
  const { t } = useLocale();
  const [id, setId] = useState(initialId);
  const [run, setRun] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const [copy, setCopy] = useState<CopyState>('idle');
  const [manual, setManual] = useState('');
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const copyRef = useRef<HTMLButtonElement | null>(null);
  // Plays unless motion is off (Settings or the OS); then the finished step shows at once.
  const full = document.documentElement.getAttribute('data-motion') !== 'off';

  const tool = tools.find((item) => item.product === id) ?? tools[0];
  const kind = tool?.kind;
  const guide: AiToolGuide = tool?.guide ?? {};
  const preview = tool?.preview ?? '';
  const lines = isApp(kind) ? fileLines(preview, guide.servers_key ?? 'mcpServers') : [];
  const added = lines.filter((line) => line.mark === 'add').length;
  const marks = registerMarks(kind, preview, added);

  useEffect(() => {
    setElapsed(0);
    setCopy('idle');
    setManual('');
    if (!full) return;
    const started = Date.now();
    const timer = window.setInterval(() => {
      const value = Date.now() - started;
      setElapsed(value);
      if (value >= marks.end) window.clearInterval(timer);
    }, 60);
    return () => window.clearInterval(timer);
  }, [id, run, full, marks.end]);

  useEffect(() => {
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    copyRef.current?.focus();
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.stopPropagation();
        onClose();
        return;
      }
      if (event.key !== 'Tab' || !dialogRef.current) return;
      const focusable = Array.from(dialogRef.current.querySelectorAll<HTMLElement>('button:not([disabled]), textarea, [href]'));
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    }
    document.addEventListener('keydown', onKey, true);
    return () => {
      document.removeEventListener('keydown', onKey, true);
      if (opener?.isConnected) opener.focus();
    };
  }, [onClose]);

  const doCopy = useCallback(async () => {
    if (!tool) return;
    setCopy('busy');
    let text = '';
    try {
      text = await copyText(tool.product);
    } catch {
      setCopy('failed');
      return;
    }
    onChanged();
    try {
      await navigator.clipboard.writeText(text);
      setCopy('copied');
    } catch {
      setManual(text);
      setCopy('manual');
    }
  }, [tool, onChanged]);

  if (!tool) return null;
  const now = full ? elapsed : Number.POSITIVE_INFINITY;
  const caption = isApp(kind)
    ? t('connectPreview.captionApp', { menu: guide.menu ?? '', file: fileName(tool.path), name: tool.label })
    : t('connectPreview.captionCli', { name: tool.label });
  const canWrite = tool.mode === 'file';

  const sheet = (
    <div className="wb-sheet-scrim cp-scrim" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby="cp-title" className="wb-sheet cp-sheet" data-connect-preview>
        <div className="cp-head">
          <h2 id="cp-title" className="wb-sheet-title">{t('connectPreview.title')}</h2>
          <button type="button" className="cp-close" onClick={onClose} aria-label={t('connectPreview.close')}>×</button>
        </div>
        <div className="cp-chips" role="group" aria-label={t('connectPreview.clients')}>
          {tools.map((item) => (
            <button
              key={item.product}
              type="button"
              className="cp-chip"
              aria-pressed={item.product === tool.product}
              data-on={item.connected ? 'true' : 'false'}
              onClick={() => { setId(item.product); setRun((value) => value + 1); }}
            >
              <ProviderLogo id={item.product} size={14} />
              <span>{item.label}</span>
            </button>
          ))}
        </div>
        <div className="cp-stage" data-kind={kind} data-ui-moment="motion-detail" key={`${tool.product}-${run}`}>
          <div className="cp-beam" aria-hidden="true" data-linked={now >= marks.linked ? 'true' : 'false'}>
            <span className="cp-beam-node"><ProviderLogo id={tool.product} size={12} /> {tool.label}</span>
            <span className="cp-beam-track" />
            <span className="cp-beam-node">{ENTRY_NAME}</span>
          </div>
          {isApp(kind)
            ? <AppScene tool={tool} guide={guide} lines={lines} now={now} marks={marks} />
            : <CliScene tool={tool} guide={guide} command={preview} now={now} marks={marks} />}
        </div>
        <p className="cp-caption" aria-live="polite">{caption}</p>
        {tool.product === 'opencode' && <p className="cp-note" data-cp-opencode>{t('connectPreview.opencodeVersion')}</p>}
        <p className="cp-note">{t('connectPreview.secretNote')}</p>
        {copy === 'manual' && (
          <textarea
            className="cp-manual"
            readOnly
            rows={3}
            aria-label={t('connectPreview.manualLabel', { name: tool.label })}
            value={manual}
            onFocus={(event) => event.currentTarget.select()}
            autoFocus
          />
        )}
        <p className="cp-result" role="status">
          {copy === 'copied' ? t('connectPreview.copied', { name: tool.label })
            : copy === 'manual' ? t('connectPreview.copyManual')
              : copy === 'failed' ? t('connectPreview.copyFailed')
                : outcome?.kind === 'done' && tool.connected ? t('connectPreview.appAdded', { name: tool.label })
                  : outcome?.kind === 'error' ? t('aiTools.failed') : null}
        </p>
        <div className="cp-actions">
          <Button variant="quiet" onClick={() => setRun((value) => value + 1)} disabled={!full}>{t('connectPreview.replay')}</Button>
          {canWrite && (
            <Button variant="secondary" onClick={() => onConnect(tool.product)} busy={busy} busyLabel={t('connectPreview.working')}>
              {t('connectPreview.appAdds')}
            </Button>
          )}
          <Button ref={copyRef} variant="primary" onClick={() => void doCopy()} busy={copy === 'busy'} busyLabel={t('connectPreview.working')} data-cp-copy>
            {t(copyLabelKey(kind))}
          </Button>
        </div>
        <p className="cp-source">{t('connectPreview.drawing')}</p>
      </div>
    </div>
  );
  return createPortal(sheet, document.body);
}
