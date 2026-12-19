import { useLocale } from './i18n/index.ts';
import type { ValueChange } from './valueChanges.mjs';

/** Every value that will differ in the saved file, linked ones too, in the file's own units. */
export default function ValueChangeList({ changes }: { readonly changes: readonly ValueChange[] }) {
  const { t } = useLocale();
  if (changes.length === 0) return null;
  return (
    <section className="value-changes" aria-label={t('changes.title', { count: changes.length })}>
      <p className="value-changes-title">
        <strong>{t('changes.title', { count: changes.length })}</strong>
        <span>{t('changes.note')}</span>
      </p>
      <ul tabIndex={0} aria-label={t('changes.title', { count: changes.length })}>
        {changes.map((change, index) => (
          <li key={`${index}:${change.target}/${change.key}`}>
            <span className="value-changes-name">{change.key ? `${change.target} ${change.key}` : change.target}</span>
            {change.key ? (
              <span className="value-changes-values">
                <span className="value-changes-from">{change.before ?? t('changes.absent')}</span>
                <span aria-hidden="true"> → </span>
                <span className="sr-only">{t('caseEdit.to')}</span>
                <span className="value-changes-to">{change.after ?? t('changes.absent')}</span>
              </span>
            ) : (
              <span className="value-changes-values">{t(change.before === null ? 'changes.lineAdded' : 'changes.lineRemoved')}</span>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
