import { describe, expect, it } from 'vitest';
import { localizePlace, speechLocale, t } from './i18n';

describe('four-language and place localization', () => {
  it('uses complete supported language set', () => {
    expect(t('ta', 'recommended')).toBe('பரிந்துரை');
    expect(t('te', 'recommended')).toBe('సిఫార్సు');
    expect(t('hi', 'recommended')).toBe('अनुशंसित');
    expect(t('en', 'recommended')).toBe('Recommended');
  });

  it('localizes place names without changing IDs', () => {
    expect(localizePlace('Tambaram', 'ta')).toBe('தாம்பரம்');
    expect(localizePlace('Chennai Beach', 'te')).toBe('చెన్నై బీచ్');
    expect(localizePlace('Guindy', 'hi')).toBe('गिंडी');
  });

  it('uses language-specific speech locales', () => {
    expect(speechLocale('en')).toBe('en-IN');
    expect(speechLocale('ta')).toBe('ta-IN');
    expect(speechLocale('te')).toBe('te-IN');
    expect(speechLocale('hi')).toBe('hi-IN');
  });
});
