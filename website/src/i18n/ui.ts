export type Lang = 'ar' | 'en';
export type Loc = { ar: string; en: string };

export const LANGS: Lang[] = ['en', 'ar'];

/** English lives at the root; Arabic mirrors every page under /ar/. Old /en/ URLs 301 to the root
 *  (see public/_redirects). */
export function href(lang: Lang, slug = ''): string {
  const prefix = lang === 'ar' ? '/ar/' : '/';
  return slug ? `${prefix}${slug}/` : prefix;
}

export const site = {
  origin: 'https://angel.aetherisnode.cloud',
  name: { ar: 'أنجل', en: 'Angel' },
  tagline: {
    ar: 'بوت ديسكورد عربي لسيرفرات المجتمع.',
    en: 'An Arabic Discord bot for community servers.',
  },
  repository: 'https://github.com/Certainty7/angelbot',
};

type NavItem = { slug: string; label: Loc };

/** Primary navigation. Privacy and the changelog live in the footer to keep the bar editorial. */
export const nav: NavItem[] = [
  { slug: 'features', label: { ar: 'المزايا', en: 'Features' } },
  { slug: 'commands', label: { ar: 'الأوامر', en: 'Commands' } },
  { slug: 'permissions', label: { ar: 'الصلاحيات', en: 'Permissions' } },
  { slug: 'how-it-works', label: { ar: 'كيف يعمل', en: 'How it works' } },
  { slug: 'security', label: { ar: 'الأمان', en: 'Security' } },
  { slug: 'faq', label: { ar: 'الأسئلة', en: 'FAQ' } },
];

export const ui = {
  skip: { ar: 'تخطَّ إلى المحتوى', en: 'Skip to content' },
  home: { ar: 'الصفحة الرئيسية', en: 'Home' },
  primaryNav: { ar: 'التنقّل الرئيسي', en: 'Primary' },
  openMenu: { ar: 'فتح القائمة', en: 'Open menu' },
  closeMenu: { ar: 'إغلاق القائمة', en: 'Close menu' },
  theme: { ar: 'المظهر', en: 'Theme' },
  themeToDark: { ar: 'التبديل إلى المظهر الداكن', en: 'Switch to dark theme' },
  themeToLight: { ar: 'التبديل إلى المظهر الفاتح', en: 'Switch to light theme' },
  language: { ar: 'English', en: 'العربية' },
  languageHint: { ar: 'عرض الصفحة بالإنجليزية', en: 'View this page in Arabic' },
  invite: { ar: 'أضف أنجل إلى سيرفرك', en: 'Add Angel to your server' },
  inviteShort: { ar: 'أضف أنجل', en: 'Add Angel' },
  footerProduct: { ar: 'المنتج', en: 'Product' },
  footerTrust: { ar: 'الثقة', en: 'Trust' },
  footerRepo: { ar: 'المستودع', en: 'Repository' },
  footerPrivacy: { ar: 'الخصوصية', en: 'Privacy' },
  footerChangelog: { ar: 'سجل التغييرات', en: 'Changelog' },
  footerNote: {
    ar: 'موقع ثابت بلا تتبّع ولا إعلانات ولا كوكيز. الخطوط مستضافة هنا.',
    en: 'A static site. No tracking, no ads, no cookies. Fonts are served from here.',
  },
  footerTagline: {
    ar: 'بوت ديسكورد عربي يدير السيرفر معك، ويسألك قبل أي إجراء لا رجعة فيه.',
    en: 'An Arabic Discord bot that helps run your server and asks before anything it cannot undo.',
  },
  copyright: {
    ar: 'أنجل. مفتوح المصدر برخصة `MIT`.',
    en: 'Angel. Open source under the MIT license.',
  },
  browse: { ar: 'تصفّح الأوامر', en: 'Browse the commands' },
  ctaTitle: { ar: 'جرّب أنجل في سيرفرك، أو تصفّح الأوامر أولًا.', en: 'Try Angel on your server, or read the commands first.' },
  ctaBody: {
    ar: 'رابط الدعوة لا يطلب صلاحية المسؤول، وكل صلاحية يطلبها مشروحة قبل أن تضيفه.',
    en: 'The invite link does not ask for `administrator`, and every permission it does ask for is explained before you add it.',
  },
  readPermissions: { ar: 'اقرأ الصلاحيات', en: 'Read the permissions' },
  whatsNew: { ar: 'ما الجديد في هذا الإصدار', en: "What's new in this release" },
  search: { ar: 'ابحث في الأوامر', en: 'Search commands' },
  searchPlaceholder: { ar: 'اسم الأمر أو وصفه أو صلاحية', en: 'Command name, description or permission' },
  filterLabel: { ar: 'تصفية حسب الفئة', en: 'Filter by category' },
  all: { ar: 'الكل', en: 'All' },
  noResults: { ar: 'لا توجد أوامر مطابقة لبحثك.', en: 'No command matches this search.' },
  ownerOnly: { ar: 'للمالك فقط', en: 'Owner only' },
  ownerSection: { ar: 'أوامر المالك فقط', en: 'Owner-only commands' },
  ownerSectionNote: {
    ar: 'أوامر مسجّلة كغيرها، لكن معالجها يرفض كل من ليس المالك قبل أن ينفّذ أي شيء. لا تُعرض لها شرائح صلاحيات: القيمة الظاهرة في الكود تحقّق من رتبة المستدعي، لا صلاحية يطلبها البوت.',
    en: 'Registered like every other command, but the handler refuses anyone who is not the owner before it does any work. No permission chips are shown: the value in the source gates the invoking member, it is not something the bot requests.',
  },
  contextMenu: { ar: 'قائمة سياق', en: 'Context menu' },
  optionsLabel: { ar: 'الخيارات', en: 'Options' },
  noOptions: { ar: 'لا يحتاج هذا الأمر إلى خيارات إضافية.', en: 'This command takes no options.' },
  required: { ar: 'مطلوب', en: 'required' },
  optional: { ar: 'اختياري', en: 'optional' },
  copy: { ar: 'نسخ', en: 'Copy' },
  copied: { ar: 'تم النسخ', en: 'Copied' },
  permissionCol: { ar: 'الصلاحية', en: 'Permission' },
  whyCol: { ar: 'السبب في الكود', en: 'Why the code needs it' },
  permissionTableCaption: { ar: 'الصلاحيات التي يطلبها رابط الدعوة', en: 'Permissions requested by the invite link' },
};
