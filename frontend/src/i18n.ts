export type AppLanguage = 'en' | 'ta' | 'te' | 'hi';

const translations: Record<AppLanguage, Record<string, string>> = {
  en: {
    back: 'Back',
    explore: 'Explore',
    crowdMap: 'Crowd Map',
    coachXray: 'Coach X-Ray',
    etm: 'Conductor ETM',
    journeys: 'My Commute',
    alerts: 'Alerts',
    profile: 'Profile',
    recommended: 'Recommended',
    from: 'From',
    to: 'To',
    viewMap: 'View on Crowd Map',
    viewCoach: 'View Coach X-Ray',
    mostFree: 'Most Free',
    mostCrowded: 'Most Crowded',
    settings: 'Settings',
    alertPreferences: 'Alert Preferences',
    whatsappNotifications: 'WhatsApp Notifications',
    sendOtp: 'Send verification code',
    verifyOtp: 'Verify WhatsApp number',
    signOut: 'Sign Out',
    savePreferences: 'Save Preferences',
  },
  ta: {
    back: 'பின்',
    explore: 'ஆராயுங்கள்',
    crowdMap: 'கூட்ட நெரிசல் வரைபடம்',
    coachXray: 'கோச் எக்ஸ்-ரே',
    etm: 'கண்டக்டர் ETM',
    journeys: 'என் பயணம்',
    alerts: 'எச்சரிக்கைகள்',
    profile: 'சுயவிவரம்',
    recommended: 'பரிந்துரை',
    from: 'இருந்து',
    to: 'செல்லும் இடம்',
    viewMap: 'கூட்ட வரைபடத்தில் பார்க்க',
    viewCoach: 'கோச் எக்ஸ்-ரே பார்க்க',
    mostFree: 'மிகக் குறைவான கூட்டம்',
    mostCrowded: 'மிகக் கூடிய கூட்டம்',
    settings: 'அமைப்புகள்',
    alertPreferences: 'எச்சரிக்கை முன்னுரிமைகள்',
    whatsappNotifications: 'வாட்ஸ்அப் அறிவிப்புகள்',
    sendOtp: 'சரிபார்ப்பு குறியீடு அனுப்பு',
    verifyOtp: 'வாட்ஸ்அப் எண்ணை சரிபார்',
    signOut: 'வெளியேறு',
    savePreferences: 'முன்னுரிமைகளை சேமி',
  },
  te: {
    back: 'వెనుకకు',
    explore: 'అన్వేషించండి',
    crowdMap: 'Crowd Map',
    coachXray: 'Coach X-Ray',
    etm: 'కండక్టర్ ETM',
    journeys: 'నా ప్రయాణం',
    alerts: 'హెచ్చరికలు',
    profile: 'ప్రొఫైల్',
    recommended: 'సిఫార్సు',
    from: 'నుండి',
    to: 'వరకు',
    viewMap: 'Crowd Mapలో చూడండి',
    viewCoach: 'Coach X-Ray చూడండి',
    mostFree: 'అత్యల్ప రద్దీ',
    mostCrowded: 'అత్యధిక రద్దీ',
    settings: 'సెట్టింగ్‌లు',
    alertPreferences: 'అలర్ట్ ప్రాధాన్యతలు',
    whatsappNotifications: 'వాట్సాప్ నోటిఫికేషన్లు',
    sendOtp: 'ధృవీకరణ కోడ్ పంపండి',
    verifyOtp: 'వాట్సాప్ నంబర్ ధృవీకరించండి',
    signOut: 'సైన్ అవుట్',
    savePreferences: 'ప్రాధాన్యతలను సేవ్ చేయండి',
  },
  hi: {
    back: 'वापस',
    explore: 'खोजें',
    crowdMap: 'भीड़ नक्शा',
    coachXray: 'कोच एक्स-रे',
    etm: 'कंडक्टर ETM',
    journeys: 'मेरी यात्रा',
    alerts: 'अलर्ट',
    profile: 'प्रोफ़ाइल',
    recommended: 'अनुशंसित',
    from: 'से',
    to: 'तक',
    viewMap: 'भीड़ नक्शा देखें',
    viewCoach: 'कोच एक्स-रे देखें',
    mostFree: 'सबसे कम भीड़',
    mostCrowded: 'सबसे अधिक भीड़',
    settings: 'सेटिंग्स',
    alertPreferences: 'अलर्ट प्राथमिकताएँ',
    whatsappNotifications: 'WhatsApp सूचनाएँ',
    sendOtp: 'सत्यापन कोड भेजें',
    verifyOtp: 'WhatsApp नंबर सत्यापित करें',
    signOut: 'साइन आउट',
    savePreferences: 'प्राथमिकताएँ सहेजें',
  },
};

export function getAppLanguage(profileLanguage?: string): AppLanguage {
  const stored = typeof window !== 'undefined'
    ? window.localStorage.getItem('commutepulse_language')
    : null;
  const value = stored || profileLanguage || 'en';
  return value === 'ta' || value === 'te' || value === 'hi' ? value : 'en';
}

export function setAppLanguage(language: AppLanguage) {
  if (typeof window !== 'undefined') {
    window.localStorage.setItem('commutepulse_language', language);
    window.dispatchEvent(new CustomEvent('commutepulse-language', { detail: language }));
  }
}

export function t(language: AppLanguage, key: string): string {
  return translations[language][key] || translations.en[key] || key;
}

const PLACE_NAMES: Record<string, Record<AppLanguage, string>> = {
  chennai: { en: 'Chennai', ta: 'சென்னை', te: 'చెన్నై', hi: 'चेन्नई' },
  'tamil nadu': { en: 'Tamil Nadu', ta: 'தமிழ்நாடு', te: 'తమిళనాడు', hi: 'तमिलनाडु' },
  tambaram: { en: 'Tambaram', ta: 'தாம்பரம்', te: 'తాంబరం', hi: 'ताम्बरम' },
  guindy: { en: 'Guindy', ta: 'கிண்டி', te: 'గిండీ', hi: 'गिंडी' },
  'chennai beach': { en: 'Chennai Beach', ta: 'சென்னை கடற்கரை', te: 'చెన్నై బీచ్', hi: 'चेन्नई बीच' },
  'chennai central': { en: 'Chennai Central', ta: 'சென்னை மத்திய நிலையம்', te: 'చెన్నై సెంట్రల్', hi: 'चेन्नई सेंट्रल' },
  egmore: { en: 'Egmore', ta: 'எழும்பூர்', te: 'ఎగ్మోర్', hi: 'एग्मोर' },
  airport: { en: 'Airport', ta: 'விமான நிலையம்', te: 'ఎయిర్‌పోర్ట్', hi: 'हवाई अड्डा' },
  velachery: { en: 'Velachery', ta: 'வேளச்சேரி', te: 'వేలాచరీ', hi: 'वेळाचेरि' },
  koyambedu: { en: 'Koyambedu', ta: 'கோயம்பேடு', te: 'కోయంబేడు', hi: 'कोयंबेडु' },
  alandur: { en: 'Alandur', ta: 'ஆலந்தூர்', te: 'ఆలందూర్', hi: 'आलंदूर' },
  sholinganallur: { en: 'Sholinganallur', ta: 'சோழிங்கநல்லூர்', te: 'షోలింగనల్లూర్', hi: 'शोलिंगानल्लूर' },
  kilambakkam: { en: 'Kilambakkam', ta: 'கிளம்பாக்கம்', te: 'కిలంబాకం', hi: 'किलम्बक्कम' },
};

export function localizePlace(place: string, language: AppLanguage): string {
  const normalized = place.trim().toLowerCase();
  const exact = PLACE_NAMES[normalized];
  if (exact) return exact[language];
  for (const [key, names] of Object.entries(PLACE_NAMES)) {
    if (normalized.includes(key)) {
      return names[language];
    }
  }
  return place;
}

export function speechLocale(language: AppLanguage): string {
  return { en: 'en-IN', ta: 'ta-IN', te: 'te-IN', hi: 'hi-IN' }[language];
}

let speechMuted = false;

export function isSpeechMuted(): boolean {
  return speechMuted;
}

export function stopSpeaking(): void {
  if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
    window.speechSynthesis.cancel();
  }
}

export function setSpeechMuted(muted: boolean): void {
  speechMuted = muted;
  if (muted) {
    stopSpeaking();
  }
}

export function speakText(text: string, language: AppLanguage) {
  if (speechMuted) return;
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
    globalThis.dispatchEvent(new CustomEvent('commutepulse-speech-status', {
      detail: 'Speech synthesis is unavailable in this browser.',
    }));
    return;
  }
  window.speechSynthesis.cancel();
  let started = false;
  const start = () => {
    if (started) return;
    started = true;
    const locale = speechLocale(language);
    const voices = window.speechSynthesis.getVoices();
    const preferred = voices.find((voice) => voice.lang.toLowerCase().replace('_', '-') === locale)
      || voices.find((voice) => voice.lang.toLowerCase().startsWith(locale.slice(0, 2)));
    if (!preferred) {
      window.dispatchEvent(new CustomEvent('commutepulse-speech-status', {
        detail: `No installed ${language === 'ta' ? 'Tamil' : language === 'te' ? 'Telugu' : language === 'hi' ? 'Hindi' : 'English'} voice is available. Install a matching system voice.`,
      }));
      return;
    }
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = preferred.lang;
    utterance.voice = preferred;
    utterance.rate = 0.88;
    utterance.pitch = 1.0;
    utterance.volume = 1.0;
    window.speechSynthesis.speak(utterance);
  };
  if (window.speechSynthesis.getVoices().length === 0) {
    window.speechSynthesis.onvoiceschanged = start;
    window.setTimeout(() => {
      if (!started) start();
    }, 1200);
  } else {
    start();
  }
}
