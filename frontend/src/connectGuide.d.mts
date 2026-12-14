export type FileLine = { readonly text: string; readonly mark: 'add' | 'ctx' | 'fold' };

export type RegisterMarks = {
  readonly typedAt: number;
  readonly outAt: number;
  readonly menuAt: number;
  readonly pressAt: number;
  readonly fileAt: number;
  readonly linesAt: number;
  /** When the tool counts as registered (the beam turns solid). */
  readonly linked: number;
  readonly end: number;
};

export const ENTRY_NAME: string;
export const CHAR_MS: number;
export const PASTE_MS: number;
export const LINE_MS: number;
export function isApp(kind: string | undefined): boolean;
export function fileLines(entry: string, serversKey: string): FileLine[];
export function registerMarks(kind: string | undefined, command: string, addedLines: number): RegisterMarks;
export function typed(text: string, elapsed: number, from?: number, rate?: number): string;
export function copyLabelKey(kind: string | undefined): 'connectPreview.copyCommand' | 'connectPreview.copyEntry';
export function fileName(path: string | null | undefined): string;
