import type { Loc } from './ui';

export type Block =
  | { kind: 'heading'; text: Loc; id: string }
  | { kind: 'text'; text: Loc }
  | { kind: 'bullets'; items: Loc[] }
  | { kind: 'entries'; items: { title: Loc; body: Loc; meta?: Loc }[] }
  | { kind: 'steps'; items: { title: Loc; body: Loc }[] }
  | { kind: 'note'; text: Loc }
  | { kind: 'link'; label: Loc; href: string }
  | { kind: 'diagram'; label: Loc }
  | { kind: 'commands' }
  | { kind: 'permissions' }
  | { kind: 'changelog' }
  | { kind: 'faq'; items: { q: Loc; a: Loc }[] }
  | { kind: 'cta' };

export type PageDef = {
  slug: string;
  eyebrow: Loc;
  h1: Loc;
  title: Loc;
  description: Loc;
  blocks: Block[];
};

/** Terms of Service. Rendered by the dedicated /terms/ and /ar/terms/ routes. */
export const termsPage: PageDef = {
  slug: 'terms',
  eyebrow: { ar: 'الشروط', en: 'Terms' },
  h1: {
    ar: 'شروط استخدام أنجل، بكلام واضح.',
    en: 'The rules for using Angel, in plain words.',
  },
  title: { ar: 'الشروط · أنجل', en: 'Terms of Service · Angel' },
  description: {
    ar: 'شروط استخدام بوت أنجل وهذا الموقع: السن الأدنى، وسياسة مطوّري ديسكورد، والتعامل مع الرسائل، والاستخدام الممنوع، والاستضافة الذاتية ورخصة MIT.',
    en: 'Terms for the Angel Discord bot and this website: age limits, Discord Developer Policy §21, message handling, prohibited use, self-hosting and the MIT license.',
  },
  blocks: [
    {
      kind: 'text',
      text: {
        ar: 'أنجل بوت ديسكورد مفتوح المصدر برخصة `MIT`، وهذا الموقع صفحة ثابتة. بإضافة البوت إلى سيرفرك أو استخدام أوامره أو تصفّح الموقع، فإنك توافق على هذه الشروط، وعلى شروط خدمة ديسكورد وإرشادات المجتمع وسياسة مطوّري ديسكورد. إن لم توافق، أزل البوت من سيرفرك وتوقّف عن استخدام الموقع.',
        en: 'Angel is an open-source Discord bot under the MIT license, and this website is a static site. By inviting the bot, using its commands or browsing this site, you agree to these terms, Discord’s Terms of Service, Discord’s Community Guidelines and the Discord Developer Policy. If you do not agree, remove the bot from your server and stop using the site.',
      },
    },
    {
      kind: 'heading',
      id: 'age',
      text: { ar: 'من يستطيع استخدام أنجل', en: 'Who can use Angel' },
    },
    {
      kind: 'text',
      text: {
        ar: 'يجب أن يكون عمرك 13 سنة على الأقل لاستخدام ديسكورد وأنجل، أو أكبر إن كان بلدك يشترط سنًا أعلى للموافقة الرقمية. شروط خدمة ديسكورد هي المرجع في السن الأدنى لحسابك. على إدارة السيرفر عدم إضافة أنجل إلى سيرفر يضم أعضاء أصغر من السن المطلوبة لهم.',
        en: 'You must be at least 13 years old to use Discord and Angel, or older if the country where you live sets a higher age for digital consent. Discord’s Terms of Service set the minimum age for your account. Server managers should not add Angel to a server whose members are below the age required for them.',
      },
    },
    {
      kind: 'heading',
      id: 'message-content',
      text: { ar: 'سياسة مطوّري ديسكورد ومحتوى الرسائل', en: 'Discord Developer Policy and message content' },
    },
    {
      kind: 'text',
      text: {
        ar: 'المادة 21 من سياسة مطوّري ديسكورد تنظّم طريقة استخدام التطبيقات لمحتوى الرسائل. محتوى رسائل ديسكورد لا يُستخدم أبدًا في أنجل لتدريب نماذج الذكاء الاصطناعي أو التعلّم الآلي. تُعالَج الرسائل فقط لتقديم الميزات الموضحة في هذا الموقع: الردود في المحادثة، والبحث في الأرشيف، ومعاينة الوسائط، والإجراءات الإدارية التي تُطلب في السيرفر. لا نبيع بيانات ديسكورد ولا نؤجّرها ولا نتاجر بها، ولا نبني منها ملفات للإعلانات.',
        en: 'Discord Developer Policy §21 governs how apps may use message content. Discord message content is NEVER used to train AI or machine-learning models by Angel. Messages are processed only to provide the features described on this site: replies in chat, archive search, media previews and moderation requested in the server. We do not sell, rent or trade Discord data, and we do not build advertising profiles from it.',
      },
    },
    {
      kind: 'text',
      text: {
        ar: 'إذا ظهر أنجل في دليل تطبيقات ديسكورد (App Discovery)، فذلك يخضع لمراجعة ديسكورد وقواعدها، ويمكن لديسكورد تغيير الظهور أو إزالته في أي وقت. يتطلب الدليل وصفًا دقيقًا للتطبيق، وصفحة شروط هذه، وسياسة خصوصية، وطريقة واضحة لحذف البيانات، والتزامًا بسياسة مطوّري ديسكورد وإرشادات المجتمع. الوجود في الدليل لا يعني أن ديسكورد تتبنّى كل رسالة أو سيرفر يستخدم البوت.',
        en: 'If Angel appears in Discord App Discovery, that listing is subject to Discord’s review and rules, and Discord can change or remove it at any time. The directory requires an accurate app description, this terms page, a privacy policy, a clear data deletion method and compliance with the Discord Developer Policy and Community Guidelines. Being listed does not mean Discord endorses every message or server that uses the bot.',
      },
    },
    {
      kind: 'heading',
      id: 'data',
      text: { ar: 'ما يحفظه أنجل وكيف تحذفه', en: 'What Angel stores and how to delete it' },
    },
    {
      kind: 'entries',
      items: [
        {
          title: { ar: 'قنوات السيرفر', en: 'Server channels' },
          body: {
            ar: 'يفهرس أنجل الرسائل التي يستطيع قراءتها في قنوات السيرفر ليبحث فيها الأعضاء. الأرشيف محدود بالسيرفر، ويحترم صلاحيات القنوات، ويُحفظ 365 يومًا ثم يُحذف تلقائيًا. لا يشمل أبدًا رسائلك الخاصة مع البوت.',
            en: 'Angel indexes messages it can read in server channels so members can search them. The archive is limited to the server, respects channel permissions and is kept for 365 days before automatic deletion. It never includes your direct messages with the bot.',
          },
        },
        {
          title: { ar: 'الرسائل الخاصة', en: 'Direct messages' },
          body: {
            ar: 'تبقى الرسائل الخاصة التي ترسلها إلى أنجل في نافذة محادثتك الدوارة وحدها. لا تُحوَّل أبدًا إلى مالك البوت ولا تُكتب في سجل للرسائل الخاصة.',
            en: 'Direct messages you send to Angel stay in your own rolling conversation window only. They are never forwarded to the bot owner and never written to a DM log.',
          },
        },
        {
          title: { ar: 'نافذة المحادثة والذاكرة', en: 'Chat window and memory' },
          body: {
            ar: 'يحتفظ البوت بآخر 60 تبادلًا في محادثتك معه، مع ملخص قصير للنافذة، ليبقى السياق مترابطًا. الذاكرة الشخصية الدائمة هي فقط ما تثبّته بنفسك بأمر `/memory pin`؛ و `/memory forget` يحذف عنصرًا، و `/memory clear` يمسح نافذة المحادثة، و `/data` يعرض بياناتك المحفوظة أو يمسحها.',
            en: 'The bot keeps the last 60 exchanges of your conversation with it, plus a short summary of that window, to keep replies coherent. The only durable personal memory is what you pin yourself with `/memory pin`; `/memory forget` removes an item, `/memory clear` clears the chat window, and `/data` shows or erases your stored data.',
          },
        },
        {
          title: { ar: 'الحذف وإيقاف الحفظ', en: 'Deletion and opt-out' },
          body: {
            ar: 'الأمر `/data delete confirm:true` يمسح رسائلك المؤرشفة ونافذة محادثتك وملخصها وملاحظاتك المثبتة من قاعدة البيانات الحية، ويسجّل انسحابك من الحفظ. وإذا فشل قراءة حالة الانسحاب، يُعامل العضو كأنه منسحب، فلا يُحفظ عنه شيء جديد. النسخ الاحتياطية الليلية تبقى 14 يومًا ثم تدور، لذلك قد تظل الصفوف المحذوفة في لقطة حتى نهاية تلك المدة.',
            en: '`/data delete confirm:true` erases your archived messages, chat window, summary and pinned notes from the live database and records your opt-out. If reading the opt-out state fails, the member is treated as opted out (fail closed), so nothing new is stored. Nightly backups rotate within 14 days, so deleted rows can remain in a snapshot until that window ends.',
          },
        },
        {
          title: { ar: 'لا بيع للبيانات', en: 'No sale of data' },
          body: {
            ar: 'لا يبيع أنجل بياناتك ولا يؤجّرها ولا يتاجر بها. الموقع بلا تحليلات ولا إعلانات ولا كوكيز ولا طلبات إلى نطاقات خارجية.',
            en: 'Angel does not sell, rent or trade your data. The website has no analytics, no ads, no cookies and no requests to third-party domains.',
          },
        },
      ],
    },
    {
      kind: 'heading',
      id: 'prohibited',
      text: { ar: 'الاستخدام الممنوع', en: 'Prohibited use' },
    },
    {
      kind: 'bullets',
      items: [
        {
          ar: 'لا تستخدم أنجل لمخالفة القانون أو شروط خدمة ديسكورد أو إرشادات المجتمع أو سياسة مطوّري ديسكورد.',
          en: 'Do not use Angel to break the law or Discord’s Terms of Service, Community Guidelines or Developer Policy.',
        },
        {
          ar: 'لا تستخدم البوت للتحرش أو خطاب الكراهية أو التهديد أو نشر بيانات الآخرين الخاصة أو الاستغلال الجنسي للأطفال أو البرمجيات الخبيثة أو التصيّد أو السبام.',
          en: 'Do not use the bot for harassment, hate speech, threats, doxxing, sexual exploitation of minors, malware, phishing or spam.',
        },
        {
          ar: 'لا تستخدم محتوى رسائل ديسكورد أو أرشيف السيرفر لتدريب نماذج ذكاء اصطناعي أو تعلّم آلي، ولا لبناء ملفات تعريفية عن الأشخاص، ولا لبيع البيانات.',
          en: 'Do not use Discord message content or the server archive to train AI or machine-learning models, to build profiles of people, or to sell data.',
        },
        {
          ar: 'لا تحاول تجاوز التأكيدات أو فحوص الصلاحيات أو حدود الطلبات أو حمايات الشبكة الخارجية، ولا تختبر البوت بحثًا عن ثغرات خارج عملية الإبلاغ الأمني الخاص.',
          en: 'Do not try to bypass confirmation prompts, permission checks, rate limits or outbound network guards, or probe the bot for vulnerabilities outside the private security reporting process.',
        },
        {
          ar: 'لا ترسل طلبات آلية تثقل البوت أو خادم الاستضافة، ولا تبيع الوصول إلى نسخة لا تديرها.',
          en: 'Do not send automated requests that overload the bot or its host, or sell access to an instance you do not operate.',
        },
        {
          ar: 'على إدارة السيرفر استخدام أدوات الإدارة (الطرد، الحظر، الكتم المؤقت، المسح، تغيير الرتب) فقط ضمن قواعد السيرفر وقواعد ديسكورد.',
          en: 'Server managers may use moderation tools (kick, ban, timeout, purge, role changes) only when server rules and Discord rules allow it.',
        },
      ],
    },
    {
      kind: 'heading',
      id: 'moderation',
      text: { ar: 'الإجراءات الحساسة والاستضافة الذاتية', en: 'Risky actions and self-hosting' },
    },
    {
      kind: 'text',
      text: {
        ar: 'الإجراءات الإدارية التي لا رجعة فيها تنتظر تأكيدًا صريحًا من العضو نفسه خلال 60 ثانية، وتُعاد مراجعة الصلاحيات عند التأكيد. رابط الدعوة يطلب الصلاحيات التي يستخدمها الكود فقط ولا يطلب صلاحية المسؤول. مالكو السيرفرات ومشرفوها يبقون مسؤولين عما يفعلونه بأنجل.',
        en: 'Destructive moderation actions wait for explicit confirmation from the same member within 60 seconds, and permissions are checked again at confirmation. The invite asks for the permissions the code uses and never asks for Administrator. Server owners and moderators remain responsible for what they do with Angel.',
      },
    },
    {
      kind: 'text',
      text: {
        ar: 'أنجل متاح برخصة `MIT` «كما هو»، بلا أي ضمان، صريح أو ضمني. لا يقدّم المشرفون وعدًا بأن البوت أو الموقع سيبقى متاحًا أو خاليًا من الأخطاء أو محتفظًا بالبيانات. وإلى أقصى ما يسمح به القانون، لا يتحمّل المشرفون مسؤولية فقدان البيانات أو الإجراءات الإدارية أو انقطاع الخدمة أو أي أضرار أخرى تنتج عن استخدام أنجل أو نسخه المستضافة ذاتيًا. رخصة الكود كاملة في ملف LICENSE داخل المستودع.',
        en: 'Angel is released under the MIT license and provided “as is”, without warranty of any kind, express or implied. The maintainers do not promise that the bot or website will be available, error-free or preserve data. To the fullest extent permitted by law, the maintainers are not liable for lost data, moderation actions, service interruptions or other damages arising from use of Angel or its self-hosted copies. The full license is in the repository’s LICENSE file.',
      },
    },
    {
      kind: 'text',
      text: {
        ar: 'يمكن لأي شخص تشغيل نسخة مستضافة ذاتيًا من أنجل. إن كنت تدير نسخة، فأنت المشغّل: تتحمّل مسؤولية إعدادها وصلاحياتها ومدة حفظ بياناتها ونسخها الاحتياطية وأمانها والتزامها بقواعد ديسكورد والقانون في بلدك. لا يتحكّم المشرفون في النسخ المستضافة ذاتيًا ولا يستطيعون الإجابة عن طريقة تعاملها مع البيانات.',
        en: 'Anyone can run a self-hosted copy of Angel. If you operate a copy, you are the operator: you are responsible for its configuration, permissions, retention, backups, security and compliance with Discord’s rules and the law in your country. The maintainers do not control self-hosted instances and cannot answer for their data handling.',
      },
    },
    {
      kind: 'heading',
      id: 'changes',
      text: { ar: 'التغييرات والتواصل', en: 'Changes and contact' },
    },
    {
      kind: 'text',
      text: {
        ar: 'قد تتغير هذه الشروط مع تغيّر البوت والموقع، ويظهر تاريخ آخر تعديل في سجل المستودع. استمرارك في استخدام البوت أو الموقع بعد التعديل يعني موافقتك على الشروط المحدّثة. للأسئلة استخدم المستودع، وللثغرات الأمنية استخدم الإبلاغ الخاص في `GitHub` بدل فتح بلاغ عام.',
        en: 'These terms may change as the bot and site change; the date of the latest change is visible in the repository history. Continuing to use the bot or site after a change means you accept the revised terms. Questions can go through the repository; security issues should use GitHub’s private vulnerability reporting rather than a public issue.',
      },
    },
    {
      kind: 'link',
      label: { ar: 'سياسة الخصوصية', en: 'Privacy policy' },
      href: '/privacy/',
    },
    {
      kind: 'link',
      label: { ar: 'سياسة الأمان', en: 'Security policy' },
      href: '/security/',
    },
  ],
};

/** Inner pages. The home page is built from components (src/components/HomePage.astro). */
export const pages: PageDef[] = [
  {
    slug: 'features',
    eyebrow: { ar: 'المزايا', en: 'Features' },
    h1: { ar: 'ما يفعله أنجل، وحدوده أيضًا.', en: 'What Angel does, and where it stops.' },
    title: { ar: 'المزايا · أنجل', en: 'Features · Angel' },
    description: {
      ar: 'أرشيف قابل للبحث، وذاكرة يكتبها العضو بنفسه، وإدارة محمية، ووسائط من الروابط، وأدوات مجتمع، مع حدود مكتوبة بوضوح.',
      en: 'A searchable archive, memory the member writes, guarded moderation, media from links and community tools, with the limits written down.',
    },
    blocks: [
      {
        kind: 'text',
        text: {
          ar: 'كل ميزة هنا مذكورة في المستودع، وكل رقم في الموقع مولّد من الكود. وما لا يفعله أنجل مكتوب في آخر الصفحة، لا مخفيًا.',
          en: 'Every feature here exists in the repository, and every number on the site is generated from the code. What Angel does not do is written at the end of the page, not hidden.',
        },
      },
      {
        kind: 'entries',
        items: [
          {
            title: { ar: 'محادثة عربية أولًا', en: 'Arabic-first conversation' },
            body: {
              ar: 'يرد أنجل بالعربية افتراضيًا، بشخصية قابلة للضبط، وذاكرة يثبّتها العضو بنفسه بأمر `/memory pin`، وطبقة ذاكرة للتفضيلات الثابتة.',
              en: 'Angel replies in Arabic by default, with a configurable persona, memory the member pins with `/memory pin`, and a memory layer for stable preferences.',
            },
          },
          {
            title: { ar: 'بحث ذكي داخل أرشيف السيرفر', en: 'Archive recall, scoped' },
            body: {
              ar: 'تُفهرس الرسائل التي يراها البوت بـ `SQLite FTS5`، وتُقصر النتائج على القنوات التي يستطيع السائل قراءتها، وتبقى الرسائل الخاصة خارج أرشيف السيرفر.',
              en: 'Messages the bot sees are indexed with `SQLite FTS5`; results are restricted to channels the asker can read, and direct messages stay out of the server archive.',
              },
          },
          {
            title: { ar: 'إدارة محمية', en: 'Guarded moderation' },
            body: {
              ar: 'الطرد والحظر والكتم المؤقت والمسح والتحذيرات والقفل والوضع البطيء والرتب والإعلانات، مع سجل الإدارة وحماية ضد السبام. الإجراءات الحساسة قيد الانتظار بتأكيد صريح.',
              en: 'Kick, ban, timeout, purge, warnings, lock, slowmode, roles and announcements, with a moderation log and a flood barrier. Destructive actions queue behind an explicit confirmation.',
            },
          },
          {
            title: { ar: 'استخراج وسائط', en: 'Media extraction' },
            body: {
              ar: 'روابط `TikTok` و `X` تُحلّ عبر الواجهات العامة، و `Instagram` يعود بالبطاقة المضمّنة أو بشرائح المصدر، و `Reddit` يُعاد كتابته ليعرض بطاقته المضمّنة. التنزيلات محكومة بالوقت والحجم، والملفات المؤقتة تُحذف بعد الإرسال.',
              en: '`TikTok` and `X` links resolve through public interfaces; `Instagram` returns its embed or the source slides, and `Reddit` is rewritten to the embed. Downloads are bounded by time and size, and temporary files are deleted after sending.',
            },
          },
          {
            title: { ar: 'أدوات مجتمع', en: 'Community tools' },
            body: {
              ar: 'أدوات السيرفر الخفيفة: `/serverinfo` و `/userinfo` و `/avatar` و `/ping`، مع أوضاع الحماية ومعرفة السيرفر والتشخيص.',
              en: 'Light server utilities: `/serverinfo`, `/userinfo`, `/avatar` and `/ping`, alongside guard modes, server knowledge and diagnostics.',
            },
          },
          {
            title: { ar: 'موسيقى', en: 'Music' },
            body: {
              ar: '`/play` و `/skip` و `/queue` و `/playlist` عبر واجهة الصوت العامة. البحث يبدأ من `SoundCloud`، ويوتيوب اختياري؛ ويمكن تعطيل الوحدة كاملة أو إزالة يوتيوب وحده.',
              en: '`/play`, `/skip`, `/queue` and `/playlist` through the public voice interface. Search starts at `SoundCloud`; YouTube is optional, and the cog or just YouTube can be turned off.',
            },
          },
          {
            title: { ar: 'إعداد لكل سيرفر وحصة يومية', en: 'Per-server setup and a daily quota' },
            body: {
              ar: '`/setup` يحفظ لهجة السيرفر ومستوى الحماية وحالة مصلّح الروابط، ويتيح `/catchup` تلخيص ما فات العضو من الرسائل مع استبعاد المنسحبين قبل صرف الحصة. حصة الذكاء الاصطناعي اليومية لكل سيرفر تُحسب بدقة وأمان داخل `SQLite`.',
              en: '`/setup` stores the server dialect, guard level and social-fixer state; `/catchup` summarises what a member missed while dropping opted-out authors before spending quota. Each server’s daily AI quota is accounted atomically in `SQLite`.',
            },
          },
          {
            title: { ar: 'حماية الاتصالات الخارجية', en: 'A guarded outbound network' },
            body: {
              ar: 'كل طلب خارجي يمر عبر طبقة واحدة ترفض العناوين الخاصة و `loopback` وبيانات `metadata`، وتعيد التحقق من كل عملية إعادة توجيه وعند الاتصال نفسه؛ و `yt-dlp` و `FFmpeg` مقيّدان بقائمة بروتوكولات.',
              en: 'Every outbound request goes through one layer that rejects private addresses, loopback and cloud metadata, re-checks every redirect hop and the connection itself; `yt-dlp` and FFmpeg are constrained by a protocol allowlist.',
            },
          },
          {
            title: { ar: 'مفتوح المصدر', en: 'Open source' },
            body: {
              ar: 'الرخصة `MIT`، والنشر عبر `Docker` أو `Windows` أو `systemd` موثّق في المستودع؛ ويمكنك قراءة الكود كاملاً قبل إضافة البوت.',
              en: 'The license is `MIT`, and Docker, Windows and systemd deployment are documented in the repository; you can read the whole source before adding the bot.',
            },
          },
          {
            title: { ar: 'ضوابط تشغيل', en: 'Operational controls' },
            body: {
              ar: 'وحدة `systemd`، وبوابة فحص محلية تعمل قبل كل بدء، ولقطة مقاييس، وسكربت نسخ احتياطي موثّق يمكن جدولته من خادم الاستضافة.',
              en: 'A `systemd` unit, a local check gate that runs before every start, a metrics snapshot and a verified backup script that can be scheduled on the host.',
            },
          },
        ],
      },
      {
        kind: 'heading',
        id: 'limits',
        text: { ar: 'قيود معروفة', en: 'Known limits' },
      },
      {
        kind: 'bullets',
        items: [
          {
            ar: 'لا نسخة احتياطية خارج خادم الاستضافة بعد.',
            en: 'There is no off-server backup yet.',
          },
          {
            ar: 'فلتر المخرجات طبقة فلترة ذكية: يلتقط الحالات الواضحة، ولا يضمن كل صياغة.',
            en: 'The output filter is a heuristic layer: it catches the clear cases, not every phrasing.',
          },
          {
            ar: 'قد يحتاج تشغيل يوتيوب إلى ملف كوكيز (`cookies`) و `Deno`، ويمكن تعطيل يوتيوب أو الوحدة كاملة من البيئة.',
            en: 'YouTube playback may need a cookies file and `Deno`; YouTube or the whole cog can be disabled from the environment.',
          },
          {
            ar: 'الذاكرة مرتبطة بالمستخدم لا بالسيرفر: حقيقة عُرفت في سيرفر تظهر في سيرفر آخر. أما الأرشيف فمحدود بالسيرفر.',
            en: 'Memory follows the user, not the server: a fact learned in one server appears in another. The archive, by contrast, is server-scoped.',
          },
          {
            ar: 'الصوت مشفّر من الطرف إلى الطرف (`DAVE`)؛ اختبار الموسيقى يحتاج عضوًا ثانيًا في القناة.',
            en: 'Voice is end-to-end encrypted (`DAVE`); testing music requires a second member in the channel.',
          },
        ],
      },
      { kind: 'cta' },
    ],
  },
  {
    slug: 'commands',
    eyebrow: { ar: 'الأوامر', en: 'Commands' },
    h1: { ar: 'كل أمر مسجَّل، مع صلاحيته.', en: 'Every registered command, with its permission.' },
    title: { ar: 'الأوامر · أنجل', en: 'Commands · Angel' },
    description: {
      ar: 'قائمة أوامر أنجل كما تُسجَّل في كوده: الاسم والوصف والصلاحية والخيارات، مع بحث وتصفية ونسخ.',
      en: 'Every Angel command as the source registers it: name, description, permission and options, with search, filters and copy.',
    },
    blocks: [
      {
        kind: 'text',
        text: {
          ar: 'هذه القائمة ليست مكتوبة يدوياً. يقرأ مولّد البيانات الكود المصدري للبوت ويستخرج ما يُسجَّل فعلًا، ثم يُقارن بعدد سجّله العميل الحقيقي؛ والاختلاف يفشل البناء.',
          en: 'This list is not hand-written. The data generator reads the bot source and extracts what actually registers, then compares it with the count the real client reports; a disagreement fails the build.',
        },
      },
      { kind: 'commands' },
      {
        kind: 'text',
        text: {
          ar: 'الصلاحية بجانب كل أمر هي ما يشترطه الأمر على العضو الذي ينفّذه، لا ما يحتاجه البوت عند الإضافة. ومالك البوت يتجاوز هذه الفحوص.',
          en: 'The permission beside each command is what the command requires from the member who runs it, not what the bot needs at invite time. The bot owner bypasses these checks.',
        },
      },
      {
        kind: 'note',
        text: {
          ar: 'أوامر الموسيقى تُسجَّل عند تفعيل وحدتها، وقوائم السياق الثلاث تعمل من قائمة النقر بزر الفأرة الأيمن على الرسائل.',
          en: 'Music commands register when their cog is enabled, and the three context menus run from the right-click menu on a message.',
        },
      },
      { kind: 'link', label: { ar: 'الصلاحيات التي يطلبها رابط الدعوة', en: 'The permissions the invite link asks for' }, href: '/permissions/' },
    ],
  },
  {
    slug: 'permissions',
    eyebrow: { ar: 'الصلاحيات', en: 'Permissions' },
    h1: { ar: 'ما يطلبه رابط الدعوة، ولماذا.', en: 'What the invite link asks for, and why.' },
    title: { ar: 'الصلاحيات · أنجل', en: 'Permissions · Angel' },
    description: {
      ar: 'الصلاحيات التي يطلبها رابط دعوة أنجل، كل واحدة مع سببها في الكود. بلا صلاحية المسؤول.',
      en: 'The permissions requested by the Angel invite link, each with the code path that needs it. No administrator.',
    },
    blocks: [
      {
        kind: 'text',
        text: {
          ar: 'رابط الدعوة يطلب الصلاحيات التي تحتاجها مسارات الكود فقط، لا كل ما تستطيع `Discord` منحه. وقناع الصلاحيات محسوب من قائمة الصلاحيات المطلوبة، لا منسوخ من رابط قديم.',
          en: 'The invite link requests only the permissions code paths actually use, not everything `Discord` can grant. The mask is computed from the list of required permissions, not copied from an old link.',
        },
      },
      { kind: 'permissions' },
      {
        kind: 'note',
        text: {
          ar: 'صلاحية المسؤول غير مطلوبة عند الإضافة. تظهر في الكود كبوابة على من ينفّذ الأمر، و `Discord` يفحصها على العضو لا على البوت.',
          en: '`administrator` is not requested at invite time. It appears in the source as a gate on who may run a command, and `Discord` checks it against the member, not the bot.',
        },
      },
      {
        kind: 'text',
        text: {
          ar: 'النطاقان المطلوبان هما `bot` و `applications.commands`؛ الثاني يُتيح تسجيل الأوامر في السيرفر.',
          en: 'The two requested scopes are `bot` and `applications.commands`; the second is what allows commands to be registered in the server.',
        },
      },
      { kind: 'cta' },
    ],
  },
  {
    slug: 'how-it-works',
    eyebrow: { ar: 'كيف يعمل', en: 'How it works' },
    h1: { ar: 'مسار واحد واضح، من الحدث إلى الرد.', en: 'One clear path, from event to reply.' },
    title: { ar: 'كيف يعمل · أنجل', en: 'How it works · Angel' },
    description: {
      ar: 'من حدث ديسكورد إلى الموجّه، ثم بوابة الإجراءات أو سلسلة النماذج، ثم فلتر المخرجات، فوق أرشيف محلي واحد.',
      en: 'From a Discord event to the router, then the action gate or the model chain, then the output filter, all on one SQLite archive.',
    },
    blocks: [
      {
        kind: 'steps',
        items: [
          {
            title: { ar: 'الحدث يصل', en: 'The event arrives' },
            body: {
              ar: 'تدخل أحداث ديسكورد إلى البوت، ثم يوجّهها موجّه الطلبات إلى الأرشيف أو النموذج بحسب الطلب.',
              en: 'Discord events enter the bot, and an intent stage routes each one to the archive or to the model as the request requires.',
            },
          },
          {
            title: { ar: 'السياق يُقرأ', en: 'Context is read' },
            body: {
              ar: 'يقرأ الموجّه الشخصية وذاكرة العضو المثبّتة، ثم يقرر: رد مباشر، أو سلسلة نماذج عند الحاجة إلى نص مولّد، أو إجراء يحتاج بوابة.',
              en: 'The router reads the persona and the memory the member pinned, then decides: a direct reply, the model chain when generated text is needed, or an action that needs the gate.',
            },
          },
          {
            title: { ar: 'بوابة الإجراءات', en: 'The action gate' },
            body: {
              ar: 'تتحقق البوابة من معرّف ديسكورد الثابت للفاعل، ومن الصلاحية المطلوبة، ومن كلمة تدل على النية، قبل أن يصل أي شيء إلى `Discord API`.',
              en: 'The gate checks the actor’s immutable Discord id, the required permission, and a word that signals intent, before anything reaches the `Discord API`.',
            },
          },
          {
            title: { ar: 'فلتر المخرجات', en: 'The output filter' },
            body: {
              ar: 'يزيل `@everyone` والنصوص الشبيهة بالرموز والوسوم المتبقية، ويصحّح ردًّا يدّعي تنفيذ إجراء ما زال قيد الانتظار.',
              en: 'It strips `@everyone`, token-like strings and leftover tags, and corrects a reply that claims an action still sitting in the queue was executed.',
            },
          },
          {
            title: { ar: 'الأرشيف', en: 'The archive' },
            body: {
              ar: 'ملف `SQLite` واحد: `server_messages` للرسائل الخام، وفهرس `FTS5` للبحث. لا طابور خارجي ولا ذاكرة مؤقتة ولا عامل خارجي.',
              en: 'One `SQLite` file: `server_messages` for raw messages and an `FTS5` index for search. No external queue, cache or worker.',
            },
          },
        ],
      },
      {
        kind: 'diagram',
        label: {
          ar: 'مخطط المسار: خمس مراحل، وبوابة تأكيد واحدة بين القرار والتنفيذ.',
          en: 'The pipeline: five stages, and one confirmation gate between the decision and execution.',
        },
      },
      {
        kind: 'heading',
        id: 'operations',
        text: { ar: 'التشغيل', en: 'Operations' },
      },
      {
        kind: 'entries',
        items: [
          {
            title: { ar: 'بوابة قبل كل بدء', en: 'A gate before every start' },
            body: {
              ar: 'تشغّل الوحدة بوابة الفحص قبل بدء الخدمة؛ وإذا فشلت أُلغي البدء بدل أن يُسقِط التحديثُ البوت.',
              en: 'The unit runs the check gate before the service starts; if it fails, startup is cancelled rather than letting a bad deploy take the bot down.',
            },
          },
          {
            title: { ar: 'مهام صيانة قابلة للجدولة', en: 'Schedulable maintenance' },
            body: {
              ar: 'التعلّم من محادثات اليوم، وتحديث ملاحظات الثقافة، والنسخ الاحتياطي، ولقطة المقاييس: سكربتات في المستودع تُشغَّل من مؤقّت على خادم الاستضافة، لا مهام مخفية داخل العملية.',
              en: 'Learning from the day’s conversations, refreshing culture notes, backups and the metrics snapshot are scripts in the repository, run from a timer on the host, not hidden tasks inside the process.',
            },
          },
          {
            title: { ar: 'نسخ احتياطي موثّق', en: 'Verified backups' },
            body: {
              ar: '`scripts/backup_db.sh` ينشئ نسخة متسقة بـ `sqlite3 .backup`، يتحقق منها بـ `PRAGMA integrity_check`، يحفظها بصلاحية `600` ويحتفظ بها `14` يومًا. لا نسخة خارج خادم الاستضافة بعد.',
              en: '`scripts/backup_db.sh` writes a consistent copy with `sqlite3 .backup`, verifies it with `PRAGMA integrity_check`, stores it `600` and keeps it for `14` days. There is no off-host copy yet.',
            },
          },
        ],
      },
      { kind: 'cta' },
    ],
  },
  {
    slug: 'security',
    eyebrow: { ar: 'الأمان', en: 'Security' },
    h1: { ar: 'الحذر الذي لا تراه: فحوص وبوابات.', en: 'The care you don’t see: checks and gates.' },
    title: { ar: 'الأمان · أنجل', en: 'Security · Angel' },
    description: {
      ar: 'فحوص المالك بمعرّفات ثابتة، وتأكيد صريح للإجراءات الحساسة، ونطاق أرشيف محدود، وفلتر مخرجات، ومنع أوامر النظام المباشرة (Shell).',
      en: 'Owner checks on immutable ids, explicit confirmation for destructive actions, a scoped archive, an output filter and no shell.',
    },
    blocks: [
      {
        kind: 'entries',
        items: [
          {
            title: { ar: 'هوية المالك بالمعرّف', en: 'The owner is an id, not a name' },
            body: {
              ar: 'تعتمد فحوص المالك على معرّفات ديسكورد الثابتة، لا على الأسماء أو الألقاب التي يمكن انتحالها.',
              en: 'Owner checks rely on immutable Discord ids, never on display names or nicknames that can be imitated.',
            },
          },
          {
            title: { ar: 'تأكيد صريح للإجراءات الحساسة', en: 'Explicit confirmation for destructive actions' },
            body: {
              ar: 'الإجراءات التي يقترحها النموذج (`BAN` و `KICK` و `PURGE` و `DELETE_CHANNEL`) تُوضع قيد الانتظار، ويتطلب كل منها أن يكتب الشخص نفسه الذي طلبه «تأكيد» خلال 60 ثانية. كلمة الإلغاء تمسح الطلب، والصلاحية تُراجَع عند التأكيد.',
              en: 'Actions the model proposes (`BAN`, `KICK`, `PURGE`, `DELETE_CHANNEL`) are queued, and each requires the person who requested it to type “confirm” within 60 seconds. A cancel word clears it, and permission is re-checked on confirmation.',
            },
          },
          {
            title: { ar: 'نطاق الأرشيف', en: 'Archive scope' },
            body: {
              ar: 'استدعاء الأرشيف محدود بالقنوات التي يستطيع السائل قراءتها، والرسائل الخاصة مستبعدة من أرشيف السيرفر.',
              en: 'Archive recall is limited to channels the asker can read, and direct messages are excluded from the server archive.',
            },
          },
          {
            title: { ar: 'الرسائل الخاصة تبقى خاصة', en: 'Direct messages stay private' },
            body: {
              ar: 'الرسائل الخاصة المرسلة لأنجل تُستخدم فقط في نافذة المحادثة الدوارة للعضو، ولا تُحوَّل إلى خاص المالك ولا تُكتَب في سجل خاص.',
              en: 'Direct messages sent to Angel are used only for the member’s rolling conversation window; they are not forwarded to the owner or written to a DM log.',
            },
          },
          {
            title: { ar: 'حماية الاتصالات الخارجية', en: 'A guarded outbound network' },
            body: {
              ar: 'طلبات الوسائط تمر عبر طبقة واحدة: صيغة رابط صارمة، رفض العناوين الخاصة و `loopback` و `169.254.169.254` و `IPv6` المحمّلة، تحقق `DNS` من كل عنوان، وإعادة تحقق عند الاتصال وعند كل عملية إعادة توجيه. و `yt-dlp` لا يستقبل هدفًا يبدأ بـ `-`، و `FFmpeg` مقيّد بقائمة بروتوكولات.',
              en: 'Media requests go through one layer: strict URL syntax, rejection of private addresses, loopback, `169.254.169.254` and wrapped IPv6, DNS validation of every address, and re-checks at connect time and on every redirect hop. `yt-dlp` never receives a target beginning with `-`, and FFmpeg is constrained by a protocol allowlist.',
            },
          },
          {
            title: { ar: 'حماية تلقائية عند حذف البيانات', en: 'Opt-out fails closed' },
            body: {
              ar: 'من يستخدم `/data delete` يبقى منسحبًا. أي خطأ في قراءة التفضيل يُعامل كانسحاب، فلا تُسجَّل رسالته ولا تظهر في سجل الإدارة أو سياق المحادثة.',
              en: 'Anyone who runs `/data delete` stays opted out. Any failure while reading the preference is treated as opted out, so their message is not logged and does not reach the modlog or ambient context.',
            },
          },
          {
            title: { ar: 'تنقيح الأسرار', en: 'Secret redaction' },
            body: {
              ar: 'فلتر المخرجات يحجب رموز `Discord` و `GitHub` و `Bearer` ومفاتيح `AIza` و `sk-` وصيغ `TOKEN=...` قبل الإرسال، ويبطل الإشارات إلى الرتب و `@everyone`.',
              en: 'The output filter redacts Discord, GitHub and Bearer tokens, `AIza`/`sk-` keys and `TOKEN=...` lines before sending, and neutralises role mentions and `@everyone`.',
            },
          },
          {
            title: { ar: 'فلتر المخرجات', en: 'Output filter' },
            body: {
              ar: 'يزيل `@everyone` والنصوص الشبيهة بالرموز والوسوم المتبقية، ويصحّح ردًّا يدّعي تنفيذ إجراء ما زال قيد الانتظار.',
              en: 'It removes `@everyone`, token-like strings and leftover tags, and corrects a reply that claims an action still in the queue was executed.',
            },
          },
          {
            title: { ar: 'منع أوامر النظام المباشرة (Shell) أثناء التشغيل', en: 'No shell on the runtime paths' },
            body: {
              ar: 'ترفض بوابة الفحص الثابتة استخدام `create_subprocess_shell` و `os.system` و `os.popen` و `shell=True` في مسارات التشغيل.',
              en: 'The static gate rejects `create_subprocess_shell`, `os.system`, `os.popen` and `shell=True` on runtime paths.',
            },
          },
        ],
      },
      {
        kind: 'heading',
        id: 'report',
        text: { ar: 'الإبلاغ عن ثغرة', en: 'Reporting a vulnerability' },
      },
      {
        kind: 'text',
        text: {
          ar: 'لا تفتح بلاغًا عامًا. استخدم تقرير الثغرات الخاص في `GitHub` من تبويب الأمان. وإن لم يكن الزر متاحًا، افتح بلاغًا يقول فقط إن لديك تقريرًا أمنيًا، دون تفاصيل.',
          en: 'Do not open a public issue. Use GitHub’s private vulnerability reporting from the Security tab. If the button is unavailable, open an issue that says only that you have a security report, with no details.',
        },
      },
      {
        kind: 'link',
        label: { ar: 'سياسة الأمان في المستودع', en: 'The security policy in the repository' },
        href: 'https://github.com/Certainty7/angelbot/blob/master/SECURITY.md',
      },
      {
        kind: 'note',
        text: {
          ar: 'هذا مشروع بمشرف واحد: تُقرأ البلاغات عند الوصول، ويصل الإصلاح إلى `master` عندما يكون جاهزًا. أمهل المشرف وقتًا قبل الكتابة عن المشكلة علنًا.',
          en: 'This is a single-maintainer project: reports are read when they arrive, and a fix lands on `master` when it is ready. Give the maintainer time before writing about the issue publicly.',
        },
      },
    ],
  },
  {
    slug: 'privacy',
    eyebrow: { ar: 'الخصوصية', en: 'Privacy' },
    h1: { ar: 'ما يُخزَّن، وأين، ولماذا.', en: 'What is stored, where, and why.' },
    title: { ar: 'الخصوصية · أنجل', en: 'Privacy · Angel' },
    description: {
      ar: 'أرشيف محلي على خادم البوت لسنة واحدة، وذاكرة يكتبها العضو بنفسه، ورسائل خاصة تبقى في نافذة محادثة العضو، وموقع لا يتتبّع.',
      en: 'A local archive on the bot host kept for one year, memory the member writes themselves, direct messages that stay in the member’s conversation window, and a website that does not track.',
    },
    blocks: [
      {
        kind: 'entries',
        items: [
          {
            title: { ar: 'ما يُؤرشف', en: 'What is archived' },
            body: {
              ar: 'الرسائل التي يراها البوت في القنوات التي يستطيع قراءتها، مقتطعة عند 1500 حرف مع بياناتها الوصفية. تُحفظ في `server_messages` وتُفهرس في `FTS5` للبحث، وتبقى سنة واحدة ثم تُحذف تلقائياً. الأرشيف محدود بالسيرفر.',
              en: 'The messages the bot sees in channels it can read, truncated at 1500 characters with their metadata. They are stored in `server_messages` and indexed in `FTS5` for search, kept for one year and then deleted automatically. The archive is server-scoped.',
            },
          },
          {
            title: { ar: 'الذاكرة الشخصية', en: 'Personal memory' },
            body: {
              ar: 'لا يبني أنجل ملفاً تعريفياً عن أحد، ولا يستنتج صفاتك من رسائلك. ما يُحفظ عنك هو ما تكتبه بنفسك بأمر `/memory pin` فقط، ويمكنك مسحه بـ `/memory forget` أو حذفه كله بـ `/data`.',
              en: 'Angel builds no profile of anyone and infers nothing about you from your messages. The only memory stored is what you write yourself with `/memory pin`; `/memory forget` removes one item and `/data` erases everything.',
            },
          },
          {
            title: { ar: 'محادثتك مع البوت', en: 'Your chat with the bot' },
            body: {
              ar: 'يحتفظ أنجل بآخر 60 تبادلًا لكل عضو في محادثته المباشرة مع البوت، مع ملخص قصير لها، ليبقى الحوار مترابطًا. يمسحها `/memory clear` أو `/data`.',
              en: 'Angel keeps the last 60 exchanges of each member’s direct chat with the bot, with a short summary, to keep the conversation coherent. `/memory clear` or `/data` removes them.',
            },
          },
          {
            title: { ar: 'الرسائل الخاصة', en: 'Direct messages' },
            body: {
              ar: 'تبقى الرسائل الخاصة المرسلة إلى البوت في نافذة المحادثة الدوارة للعضو وحدها. لا تُحوَّل إلى مالك البوت ولا تُكتب في سجل للرسائل الخاصة.',
              en: 'Direct messages sent to the bot stay in the member’s rolling conversation window only. They are not forwarded to the bot owner and are not written to a DM log.',
            },
          },
          {
            title: { ar: 'النسخ الاحتياطية', en: 'Backups' },
            body: {
              ar: 'لقطات دورية من قاعدة البيانات تُنشأ بـ `scripts/backup_db.sh` وتُحفظ بصلاحية `600`، ويُحتفظ بها `14` يوماً ثم تُحذف. تحتوي الرسائل والذاكرة، ولا تُنسخ خارج خادم الاستضافة. الحذف يصل إلى هذه اللقطات خلال دورة الاحتفاظ نفسها.',
              en: 'Periodic database snapshots made with `scripts/backup_db.sh`, stored with `600` permissions and kept for `14` days before deletion. They contain messages and memory, and are never copied off the host. Deletions reach these snapshots within that retention window.',
            },
          },
          {
            title: { ar: 'هذا الموقع', en: 'This website' },
            body: {
              ar: 'موقع ثابت: لا تحليلات، ولا إعلانات، ولا أدوات تتبّع، ولا طلبات إلى نطاقات خارجية. لا يضع الموقع أي كوكيز؛ وتفضيل المظهر يُحفظ في `localStorage` داخل متصفحك فقط. الخطوط والأصول مستضافة ذاتيًا.',
              en: 'A static site: no analytics, no ads, no tracking tools, no requests to third-party domains. It sets no cookies; your theme preference is stored in `localStorage` in your browser only. Fonts and assets are self-hosted.',
            },
          },
          {
            title: { ar: 'روابط خارجية', en: 'External links' },
            body: {
              ar: 'الروابط إلى `GitHub` أو `Discord` تفتح مواقع أخرى، وتخضع لسياساتها لا لهذه الصفحة.',
              en: 'Links to `GitHub` or `Discord` open other sites and are governed by their policies, not this page.',
            },
          },
        ],
      },
      {
        kind: 'entries',
        items: [
          {
            title: { ar: 'بياناتك، بأمر واحد', en: 'Your data, in one command' },
            body: {
              ar: '`/data` يعرض لك ما يُخزَّن عنك: عدد رسائلك المؤرشفة، ورسائل محادثتك مع البوت، والملاحظات المثبتة. و `/data delete confirm:true` يمسحها كلها ويسجّل انسحابك من الحفظ؛ وإذا فشل قراءة حالة الانسحاب، يُعامل العضو كأنه منسحب (إغلاق آمن)، فلا يُحفظ عنه شيء جديد. لا نموذج ولا بريد ولا انتظار.',
              en: '`/data` shows what is stored about you: archived messages, your chat with the bot and pinned notes. `/data delete confirm:true` erases all of it and records your opt-out; if reading the opt-out state fails, the member is treated as opted out (fail closed), so nothing new is stored. No form, no email, no waiting.',
            },
          },
        ],
      },
      {
        kind: 'text',
        text: {
          ar: 'هذا الموقع لا يحتوي نموذج تواصل ولا يجمع أي إدخال من الزائر. لإدارة بياناتك داخل البوت استخدم أمر `/data` في السيرفر أو في الخاص؛ وإن تعذّر ذلك، تواصل مع مالك البوت الذي أضافه إلى سيرفرك.',
          en: 'This site has no contact form and collects no visitor input. Use the `/data` command in the server or in DMs to manage your data; if that is unavailable, contact the owner of the bot in your server.',
        },
      },
    ],
  },
  {
    slug: 'faq',
    eyebrow: { ar: 'الأسئلة', en: 'FAQ' },
    h1: { ar: 'أسئلة تُسأل فعلًا.', en: 'Questions people actually ask.' },
    title: { ar: 'الأسئلة الشائعة · أنجل', en: 'FAQ · Angel' },
    description: {
      ar: 'الدعوة، والقراءة، والرسائل الخاصة، والإدارة، والموسيقى، والتتبّع، والإبلاغ عن الثغرات.',
      en: 'Inviting, reading, direct messages, moderation, music, tracking and vulnerability reports.',
    },
    blocks: [
      {
        kind: 'faq',
        items: [
          {
            q: { ar: 'هل أحتاج حسابًا لإضافة أنجل؟', en: 'Do I need an account to add Angel?' },
            a: {
              ar: 'لا. رابط الدعوة مفتوح، ولا يطلب هذا الموقع أي حساب أو تسجيل.',
              en: 'No. The invite link is open, and this website asks for no account or sign-up.',
            },
          },
          {
            q: { ar: 'هل يقرأ أنجل كل الرسائل؟', en: 'Does Angel read every message?' },
            a: {
              ar: 'يقرأ ما تسمح به صلاحياته في القنوات التي أُضيف إليها، والرسائل الخاصة المرسلة إليه. يحتاج البوت إلى صلاحية قراءة محتوى الرسائل (`Message Content`) ليعمل.',
              en: 'It reads what its permissions allow in the channels it was added to, plus direct messages sent to it. The bot needs the `Message Content` intent to work.',
            },
          },
          {
            q: { ar: 'هل تُسجَّل رسائلي الخاصة؟', en: 'Are my direct messages logged?' },
            a: {
              ar: 'لا. الرسائل الخاصة المرسلة إلى البوت تبقى في نافذة المحادثة الدوارة للعضو وحدها؛ لا تُحوَّل إلى مالك البوت ولا تُكتب في سجل للرسائل الخاصة.',
              en: 'No. Direct messages sent to the bot stay in the member’s rolling conversation window only; they are never forwarded to the bot owner or written to a DM log.',
            },
          },
          {
            q: { ar: 'من يستطيع تنفيذ إجراء إداري؟', en: 'Who can run a moderation action?' },
            a: {
              ar: 'من يملك الصلاحية المطلوبة في السيرفر، أو مالك البوت. والإجراءات الحساسة تحتاج تأكيدًا صريحًا خلال 60 ثانية.',
              en: 'Anyone holding the required permission in the server, or the bot owner. Destructive actions need an explicit confirmation within 60 seconds.',
            },
          },
          {
            q: { ar: 'هل تعمل الموسيقى دائمًا؟', en: 'Does music always work?' },
            a: {
              ar: 'البحث يبدأ من `SoundCloud`. تشغيل يوتيوب يحتاج ملف كوكيز (`cookies`) و `Deno`، ويمكن لمالك البوت تعطيل يوتيوب أو الوحدة كاملة.',
              en: 'Search starts at `SoundCloud`. YouTube playback needs a cookies file and `Deno`, and the bot owner can disable YouTube or the whole cog.',
            },
          },
          {
            q: { ar: 'هل يتتبّع هذا الموقع زيارتي؟', en: 'Does this website track me?' },
            a: {
              ar: 'لا. لا تحليلات ولا إعلانات ولا خطوط من شبكة توصيل محتوى خارجية؛ وتفضيل المظهر يُحفظ في متصفحك عبر `localStorage` فقط.',
              en: 'No. There are no analytics, no ads and no external CDN fonts; your theme preference is stored in your browser’s `localStorage` only.',
            },
          },
          {
            q: { ar: 'كيف أحذف بياناتي؟', en: 'How do I delete my data?' },
            a: {
              ar: 'أمر `/data delete confirm:true` يحذف بياناتك بنفسك: رسائلك المؤرشفة ومحادثتك وملاحظاتك المثبتة، ويسجّل انسحابك من الحفظ. وإذا فشل قراءة حالة الانسحاب، يُعامل العضو كأنه منسحب، فلا يُحفظ عنه شيء جديد. لا حاجة لمراسلة أحد؛ وتبقى النسخ الاحتياطية المحلية حتى دورة الاحتفاظ البالغة 14 يومًا.',
              en: 'The `/data delete confirm:true` command deletes your data yourself: archived messages, conversation and pinned notes, and it records your opt-out. If reading the opt-out state fails, you are treated as opted out, so nothing new is stored. No need to contact anyone; local backups keep the rows until their 14-day retention cycle ends.',
            },
          },
          {
            q: { ar: 'كيف أبلّغ عن ثغرة؟', en: 'How do I report a vulnerability?' },
            a: {
              ar: 'عبر تقرير الثغرات الخاص في `GitHub` من تبويب الأمان، لا في بلاغ عام. التفاصيل في سياسة الأمان.',
              en: 'Through GitHub’s private vulnerability reporting on the Security tab, never a public issue. Details are in the security policy.',
            },
          },
        ],
      },
      { kind: 'link', label: { ar: 'سياسة الأمان', en: 'Security policy' }, href: 'https://github.com/Certainty7/angelbot/blob/master/SECURITY.md' },
      { kind: 'cta' },
    ],
  },
  {
    slug: 'changelog',
    eyebrow: { ar: 'سجل التغييرات', en: 'Changelog' },
    h1: { ar: 'ما تغيّر، إصدارًا بعد إصدار.', en: 'What changed, release by release.' },
    title: { ar: 'سجل التغييرات · أنجل', en: 'Changelog · Angel' },
    description: {
      ar: 'الإصدارات المنشورة، مولّدة من ملف سجل التغييرات في المستودع بالعربية والإنجليزية.',
      en: 'Published releases, generated from the repository changelog in Arabic and English.',
    },
    blocks: [
      {
        kind: 'text',
        text: {
          ar: 'كل إصدار هنا مأخوذ من `CHANGELOG.md` و `CHANGELOG.ar.md` في المستودع نفسه؛ لا تُكتب الإصدارات يدوياً في هذه الصفحة. وأي تغيير في الملفين يُحدّث الصفحة عند البناء.',
          en: 'Every release here comes from `CHANGELOG.md` and `CHANGELOG.ar.md` in the repository itself; the page does not invent releases. A change to either file updates the page at build time.',
        },
      },
      { kind: 'changelog' },
      {
        kind: 'link',
        label: { ar: 'كل الإصدارات المنشورة', en: 'All releases on GitHub' },
        href: 'https://github.com/Certainty7/angelbot/releases',
      },
      {
        kind: 'link',
        label: { ar: 'سجل التعديلات الكامل (Commits)', en: 'The full commit history' },
        href: 'https://github.com/Certainty7/angelbot/commits/master',
      },
    ],
  },
];

