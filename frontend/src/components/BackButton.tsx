import { ArrowLeft } from 'lucide-react';
import { getAppLanguage, t } from '../i18n';

export function BackButton({ onClick }: { onClick: () => void }) {
  const language = getAppLanguage();
  return (
    <button
      type="button"
      onClick={onClick}
      className="inline-flex h-10 items-center gap-2 rounded-2xl border border-line bg-card px-3.5 text-sm font-bold text-ink hover:border-moss/40"
    >
      <ArrowLeft className="h-4 w-4" />
      {t(language, 'back')}
    </button>
  );
}
