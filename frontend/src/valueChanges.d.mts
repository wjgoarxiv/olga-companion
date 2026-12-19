/** One value as the file writes it, before and after. A whole line that is new or gone has an empty key and null on one side. */
export type ValueChange = {
  readonly target: string;
  readonly key: string;
  readonly before: string | null;
  readonly after: string | null;
};

export function readChanges(raw: unknown): ValueChange[];
export function saveIsShown(changes: unknown, hasInputs: boolean): boolean;
