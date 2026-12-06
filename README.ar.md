<div align="center">

# أنجل

**بوت ديسكورد عربي لسيرفرات المجتمع.**

[**الموقع**](https://angel.aetherisnode.cloud/) · [English](README.md)

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/) [![discord.py](https://img.shields.io/badge/discord.py-2.7.1-5865F2?logo=discord&logoColor=white)](https://discordpy.readthedocs.io/) [![SQLite](https://img.shields.io/badge/SQLite-FTS5-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/fts5.html) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) [![Release](https://img.shields.io/badge/release-v1.1.0-E9A9B6)](https://github.com/Certainty7/angelbot/releases/tag/v1.1.0) [![CI](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml/badge.svg?branch=master)](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml)

[نظرة عامة](#نظرة-عامة) · [المزايا](#المزايا) · [مقارنة سريعة](#مقارنة-سريعة) · [البنية](#البنية) · [البدء السريع](#البدء-السريع) · [الإعدادات](#الإعدادات) · [الأوامر](#الأوامر) · [النشر](#النشر) · [الاختبار](#الاختبار) · [الأمان](#الأمان) · [المساهمة](#المساهمة)

</div>

---

## نظرة عامة

أنجل بوت ديسكورد عربي لسيرفرات المجتمع، مصمَّم ليعمل بخفة واستقرار على خادم واحد: عملية بايثون واحدة، وقاعدة SQLite واحدة مع بحث نصي كامل FTS5، وذاكرة صريحة يكتبها العضو بنفسه دون بناء ملفات تعريفية خفية، وبوابة تأكيد أمام الإجراءات الإشرافية التي لا رجعة فيها.

تعتمد الردود الذكية على سلسلة نماذج Gemini من الطبقة المجانية (`gemini-3-flash-preview` ثم `gemini-3.1-flash-lite` ثم `gemini-3.5-flash-lite` ثم `gemini-4-hydrogen`) مع سقف إنفاق يومي وتبريد تلقائي حتى منتصف ليل Pacific عند حدوث `429` يومي، دون أي خادم تخزين مؤقت أو وسيط طوابير خارجي.

لا يُنفَّذ أي إجراء إشرافي غير قابل للتراجع (مثل مسح الرسائل أو الحظر أو مسح الإنذارات) بمجرد أمر أو اقتراح من النموذج؛ بل يُوضع في الانتظار لمدة 60 ثانية حتى يكتب الشخص نفسه `تأكيد` في القناة ذاتها، مع إعادة فحص الصلاحيات والتسلسل الرتبي لحظة التنفيذ. أما الأوامر القابلة للتراجع مثل الكتم المؤقت والطرد فتُنفَّذ مباشرة بعد التحقق من الصلاحيات.

<p align="center"><a href="https://angel.aetherisnode.cloud/en/"><img src="docs/screenshots/website-home.png" alt="الصفحة الرئيسية لموقع أنجل" width="880"></a></p>

## المزايا

- **محادثة عربية أولًا.** يرد أنجل بالعربية افتراضيًا مع دعم ضبط اللهجة أو الفصحى لكل سيرفر، وبشخصية قابلة للتخصيص.
- **استدعاء من الأرشيف بنطاق القنوات.** تُفهرس الرسائل التي يراها البوت عبر SQLite FTS5، وتُقتصر نتائج البحث على القنوات التي يملك السائل صلاحية قراءتها، مع إبقاء الرسائل الخاصة خارج أرشيف السيرفر.
- **ذاكرة صريحة فقط.** لا يستنتج البوت شيئًا من رسائل الأعضاء تلقائيًا ولا يبني ملفات عنهم؛ يثبّت العضو ملاحظاته بأمر `/memory pin`، ويحذفها بـ `/memory forget`، ويمسح بياناته كاملة بأمر `/data delete`.
- **إشراف محمي.** الطرد والحظر والكتم المؤقت ومسح الرسائل والإنذارات وقفل القنوات والوضع البطيء وإدارة الرتب والإعلانات مع سجل إشراف وحماية من الإغراق.
- **استخراج وسائط الروابط.** معالجة روابط TikTok وX عبر واجهاتهما العامة مع `yt-dlp` بديلًا، وإرجاع شرائح Instagram أو تضمينها، وتحويل روابط Reddit إلى تضمين نظيف، ضمن عمليات فرعية محدودة الوقت والحجم تحذف الملفات المؤقتة بعد الإرسال.
- **أدوات مجتمع متكاملة.** نقاط الخبرة والمستويات والسمعة والسحوبات والتذاكر والاستطلاعات وحالة الغياب وكشف الرسائل المحذوفة والمعدّلة والردود التلقائية والرسائل المثبتة والرتبة التلقائية.
- **موسيقى اختيارية.** أوامر `/play` و`/skip` و`/queue` و`/playlist` مع فحص تشفير الصوت DAVE، والبحث عبر SoundCloud أولًا مع دعم اختياري ليوتيوب.
- **استقلالية محكومة.** رسائل يبادر بها البوت ضمن ساعات هدوء مضبوطة وحدود ساعية ويومية وحد أدنى لعدد المتحدثين.
- **جاهزية تشغيلية.** وحدات systemd مقوّاة، وفحص صحة لقاعدة البيانات في Docker Compose، وأوامر `Makefile` موحّدة، وبوابة فحص محلية قبل الإقلاع، وأداة قياسات، وسكربت نسخ احتياطي مفحوص السلامة.

## مقارنة سريعة

الفروق الرئيسية بين AngelBot وأُطر البوتات المعيارية والخدمات السحابية العامة:

| المعيار | AngelBot | Red-DiscordBot | بوتات سحابية (ProBot / YAGPDB) |
|---|---|---|---|
| **التشغيل والتخزين** | عملية بايثون واحدة + SQLite WAL وFTS5 | وحدات cogs ذاتية الاستضافة (JSON أو قواعد متعددة) | خدمة سحابية متعددة المستأجرين |
| **العربية والاستدعاء** | توجيه لغوي عربي مدمج + بحث مقيّد بصلاحية القناة | إضافات مجتمعية خارجية | أوامر ولوحات تحكم تقليدية |
| **بوابة التأكيد** | تأكيد داخل القناة خلال 60 ثانية مع تجميد الهدف وإعادة فحص الرتب | تأكيد لكل وحدة أو تنفيذ مباشر | تنفيذ فوري أو عبر نوافذ/تفاعلات |
| **الذاكرة والخصوصية** | حقائق صريحة بأمر `/memory` ومحو إلزامي عبر SQL بأمر `/data delete` | تخزين محلي تتحكم به الإضافات | محفوظة لدى مزوّد الخدمة |
| **البصمة التشغيلية** | دون وسيط خارجي؛ `systemd` أو حاوِز قراءة فقط | بيئة بايثون ذاتية الصيانة | صيانة مدارة كليًا عن بُعد |

## البنية

```mermaid
flowchart LR
  subgraph inbound["Inbound"]
    bot["bot.py<br/>gateway events"]
    cogs["cogs/<br/>slash commands"]
  end
  subgraph decision["Decision"]
    router["angel/router/<br/>natural-language router"]
    client["angel/client.py<br/>conversation"]
    brain["angel/brain.py<br/>model chain"]
    authz["angel/authz.py<br/>permission + hierarchy"]
  end
  subgraph state["State"]
    queue["angel/work_queue.py<br/>bounded writes"]
    db[("angel/db/<br/>SQLite WAL + FTS5")]
    media["angel/media_pipeline/<br/>social link resolvers"]
  end
  subgraph outbound["Outbound"]
    confirm["angel/confirmations.py<br/>confirmation gate"]
    filter["angel/output_filter.py<br/>outgoing filter"]
    net["angel/net.py<br/>SSRF-safe HTTP"]
  end
  bot --> router
  bot --> client
  bot --> queue --> db
  bot --> media --> net
  cogs --> authz
  router --> authz
  router --> confirm --> authz
  client --> db
  client --> brain --> net
  client --> filter
```

تدخل أحداث ديسكورد عبر `bot.py` إلى `angel/client.py` وحزمة `angel/router/` خلف الواجهة `angel/nl_router.py`، وتشترك الأوامر النصية وأوامر السلاش في نفس طبقات التفويض والتسلسل الرتبي وبوابة التأكيد في `angel/authz.py` و`angel/confirmations.py`.

### مسار الرسالة

```mermaid
flowchart TD
  msg(["Discord message"]) --> silent{"Channel silenced<br/>by the owner?"}
  silent -- yes --> stop(["No reply"])
  silent -- no --> archive[("Archive write<br/>work_queue → angel/db/<br/>skipped after /data delete")]
  archive --> trig{"Custom phrase<br/>trigger?"}
  trig -- yes --> act["Run bound action<br/>angel/router/triggers.py"]
  trig -- no --> links{"Social link?"}
  links -- yes --> media["Resolve and attach media<br/>angel/media_pipeline/"]
  links -- no --> addressed{"Addressed to Angel?"}
  addressed -- no --> stop
  addressed -- yes --> nl{"Natural-language command?<br/>angel/router/commands.py"}
  nl -- "reversible, e.g. timeout" --> run["Execute after permission<br/>and hierarchy check"]
  nl -- "irreversible, e.g. ban, purge" --> gate{"Same member confirms<br/>in channel within 60 s?"}
  gate -- yes --> run
  gate -- no --> drop(["Expired, nothing runs"])
  nl -- no --> chat["Recall archive + pinned notes<br/>model chain angel/brain.py"]
  chat --> out["Outgoing filter<br/>angel/output_filter.py"] --> reply(["Reply"])
```

تُحفظ البيانات الدائمة كلها في ملف SQLite واحد بوضع WAL عبر حزمة `angel/db/` المقسّمة (`schema` و`archive` و`memory` و`community`) خلف `angel/database.py`، وتنتظم مستخرجات الوسائط في `angel/media_pipeline/` خلف `angel/media.py`. توثَّق المصطلحات الموحدة في [`GLOSSARY.md`](GLOSSARY.md)، وسجلات القرارات المعمارية تحت [`docs/adr/`](docs/adr/)، وتفاصيل الجداول والاحتفاظ بالبيانات في [`docs/DATA_MODEL.md`](docs/DATA_MODEL.md).

### خريطة المستودع

| المسار | المحتوى |
|---|---|
| `bot.py` | نقطة التشغيل وربط الأحداث وأدوات صيانة قاعدة البيانات (`--checkpoint-db` و`--verify-db` و`--cleanup`). |
| `angel/` | النواة البرمجية: `router/` و`db/` و`media_pipeline/` وعميل Gemini ومحرك الصوت والشبكة الآمنة والتأكيدات. |
| `cogs/` | أوامر السلاش وقوائم السياق مصنّفة حسب الوظيفة. |
| `tests/` | اختبارات الوحدة والتكامل بالإضافة إلى اختبارات المتصفح تحت `tests/website/`. |
| `tools/` | بوابة الفحص الذاتي (`selftest.py`)، ومجسات الأمان والاستدعاء، ومولّد بيانات الموقع. |
| `deploy/` | وحدات `systemd` ومؤقتات النسخ الاحتياطي وتحديث الشخصية. |
| `docs/` | مرجع الأوامر ونموذج البيانات وسجلات القرارات `docs/adr/` وأدلة التشغيل. |
| `GLOSSARY.md` | مسرد المصطلحات المشترك بين الشيفرة والقاعدة والوثائق. |
| `Makefile` | أوامر أتمتة موحدة للفحص والتدقيق والتوليد (`make check` و`lint` و`test` و`website-data`). |
| `website/` | موقع Astro الثابت المنشور على Cloudflare Pages. |

## البدء السريع

### المتطلبات

- Python 3.12
- `git` و`ffmpeg`
- تطبيق ديسكورد مع تفعيل نية Message Content
- مفتاح Gemini API
- اختياري: نية Server Members لأمر الرتبة التلقائية وسجل الانضمام؛ وDeno 2.9+ و`yt-dlp-ejs` ليوتيوب؛ وملف `cookies.txt` عند طلب يوتيوب تسجيل الدخول

### التثبيت

```bash
git clone https://github.com/Certainty7/angelbot.git
cd angelbot
python3.12 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

الإصدارات المثبّتة في `requirements.txt` مقصودة بدقة، لأن `discord.py[voice]` يطلب `PyNaCl<1.6` بينما يتطلب تشفير الصوت DAVE الإصدار `PyNaCl==1.6.2`.

### الإعداد

```bash
cp .env.example .env
$EDITOR .env
```

اضبط على الأقل `DISCORD_TOKEN` و`ANGEL_OWNER_ID` و`GEMINI_API_KEY`. يرفض البوت الإقلاع إذا غاب معرّف المالك أو لم يكن رقميًا لتجنّب تعطل صلاحيات المالك بصمت.

### التحقق

```bash
python tools/selftest.py
```

تتحقق البوابة محليًا من الاستيرادات وتهيئة قاعدة البيانات ومشغّلات FTS5 وعزل الذاكرة والأرشيف وإحصاء الأوامر ومرشّح المخرجات دون أي اتصال خارجي، وتنتهي بالسطر `50/50 checks passed`.

### التشغيل

```bash
python bot.py
```

ينشئ التشغيل الأول قاعدة البيانات `chat_history.db` ويهيئ جداولها. وللتشغيل الدائم على لينكس يُستخدم [`deploy/angelbot.service`](deploy/angelbot.service).

### الدعوة

من بوابة مطوّري ديسكورد تحت **OAuth2 -> URL Generator**:

- النطاقات: `bot`، `applications.commands`
- الصلاحيات: Manage Roles، Manage Channels، Kick Members، Ban Members، Moderate Members، Manage Messages، Read Message History، Send Messages، Embed Links، Attach Files، Add Reactions، Connect، Speak

في **Bot -> Privileged Gateway Intents** فعّل **Message Content**، وفعّل **Server Members** فقط عند الحاجة إلى الرتبة التلقائية وسجل الانضمام مع ضبط `ENABLE_MEMBERS_INTENT=1`.

### فحوص أولية

- `/ping` يرد بقياس الاستجابة.
- `/help` يعرض فهرس الأوامر.
- `/angel` يفتح مركز التحكم.
- `/set_modlog` يحدد قناة سجل الإشراف.
- `/diagnostics` يعرض حالة المزوّد وقاعدة البيانات.

## الإعدادات

تُقرأ الإعدادات من `.env`، ويحتوي [`.env.example`](.env.example) على القائمة الكاملة مع الشرح.

| المتغير | مطلوب | الوصف |
|---|---|---|
| `DISCORD_TOKEN` | نعم | رمز البوت من بوابة مطوّري ديسكورد. |
| `ANGEL_OWNER_ID` | نعم | معرّف ديسكورد الرقمي لمالك البوت. |
| `GEMINI_API_KEY` | نعم | مفتاح Google AI Studio. |
| `GEMINI_API_KEY_2` | لا | مفتاح ثانٍ اختياري يُجرَّب أولًا قبل العودة إلى `GEMINI_API_KEY`. |
| `GEMINI_MODEL` | لا | معرّف النموذج الأساسي؛ تركه فارغًا يستخدم سلسلة النماذج المجانية الافتراضية. |
| `ANGEL_TIMEZONE` | لا | المنطقة الزمنية IANA لساعات الهدوء والتحيات وإعادة ضبط الميزانية اليومية (الافتراضي `UTC`). |
| `MISTRESS_USER_ID` | لا | اسم بديل قديم لـ `ANGEL_OWNER_ID` يُقرأ عند غياب الأخير. |
| `ENABLE_MEMBERS_INTENT` | لا | ضبطه على `1` بعد تفعيل Server Members في البوابة. |
| `ANGEL_DB_PATH` | لا | مسار ملف SQLite (الافتراضي `chat_history.db` في جذر المشروع). |
| `FFMPEG_PATH` | لا | مسار صريح لبرنامج `ffmpeg`. |
| `YOUTUBE_COOKIES_FILE` | لا | مسار ملف `cookies.txt` لأداة `yt-dlp`. |
| `MUSIC_ENABLED` | لا | `0` لتعطيل وحدة الموسيقى. |
| `MUSIC_YOUTUBE` | لا | `0` لحصر البحث الموسيقي في SoundCloud فقط. |
| `ANGEL_DAILY_COST_LIMIT_USD` | لا | سقف الإنفاق اليومي على النماذج بالدولار. |

## الأوامر

يسجّل البوت 71 أمرًا: 68 أمر سلاش و3 قوائم سياق للرسائل (67 تُسجَّل عند البدء، و4 أوامر موسيقى تُحمَّل عند تفعيل `MUSIC_ENABLED`). راجع [docs/COMMANDS.md](docs/COMMANDS.md) لقائمة المعاملات والصلاحيات الكاملة.

| المجموعة | العدد | أمثلة |
|---|---|---|
| الإشراف | 17 | `/ban`, `/timeout`, `/purge`, `/warn` |
| المجتمع | 11 | `/snipe`, `/poll`, `/giveaway`, `/ticket_panel` |
| الذاكرة | 7 | `/memory`, `/rules`, `/budget`, `/mood` |
| المحادثة | 4 | `/chat`, `/translate`, `/imagine`, `/summarize_channel` |
| الوسائط | 2 | `/fix`, `/cleanup` |
| الترفيه وXP | 4 | `/gif`, `/lore`, `/rank`, `/leaderboard` |
| التحكم | 3 | `/silence`, `/autonomy`, `/help` |
| المالك | 6 | `/sovereign`, `/harem`, `/dm_send`, `/whisper`, `/dm_logs`, `/custom_action` |
| الأنظمة الرئيسية | 6 | `/angel`, `/knowledge`, `/pulse`, `/guard`, `/diagnostics`, `/rep` |
| الإنتاجية | 2 | `/sticky`, `/autorole` |
| الإعداد | 2 | `/setup`, `/catchup` |
| قوائم السياق | 3 | تلخيص الرسالة، ترجمة وتحليل، اقتراح رد ومهام |
| الموسيقى | 4 | `/play`, `/skip`, `/queue`, `/playlist` |

## النشر

### عبر systemd

تشغّل الوحدة `bot.py --checkpoint-db` و`tools/selftest.py` في `ExecStartPre` قبل بدء العملية، فتُلغي الإقلاع إذا فشلت البوابة دون إسقاط الخدمة العاملة.

```bash
sudo cp deploy/angelbot.service /etc/systemd/system/angelbot.service
# عدّل User وGroup وWorkingDirectory وEnvironmentFile حسب الخادم
sudo systemctl daemon-reload
sudo systemctl enable --now angelbot.service
journalctl -u angelbot -n 30 --no-pager
```

### عبر Docker

```bash
cp .env.example .env      # أضف DISCORD_TOKEN وANGEL_OWNER_ID وGEMINI_API_KEY
docker compose up -d --build
docker compose logs -f angelbot
```

يعمل الحاوِز بمستخدم غير جذري `angel` مع نظام ملفات جذري للقراءة فقط وحفظ SQLite داخل `/app/data`.

### على ويندوز

```powershell
powershell -ExecutionPolicy Bypass -File scripts/run_windows.ps1
```

ينشئ السكربت بيئة `.venv` ويثبّت الاعتماديات وينسخ `.env.example` عند التشغيل الأول ويفحص قاعدة البيانات ثم يشغّل البوت. ويُثبَّت FFmpeg بالأمر `winget install Gyan.FFmpeg`.

تجري بوابة الفحص 50 فحصًا محليًا قبل إقلاع الخدمة. مقتطف من مخرجات تشغيل فعلي:

```text
$ python tools/selftest.py
[PASS] imports          19 modules
[PASS] commands         67 commands
[PASS] memory           upsert/recall/prune ok
[PASS] romance-gate     romantic actions refused offline
[PASS] archive-scope    ticket/other-guild rows never reach a member's recall
[PASS] forget-memory    clear + forget remove profile facts and member file
[PASS] exec-confirm     BAN queued for تأكيد; confirmed path executes
…
50/50 checks passed
```

### المؤقتات والنسخ الاحتياطي

تضم [`deploy/`](deploy) أيضًا مؤقت النسخ الاحتياطي الليلي (`angelbot-backup.timer` مع احتفاظ محلي لـ 14 يومًا) ومؤقت تحديث أسلوب الشخصية (`angelbot-persona.timer`). يجب تهيئة مجلد النسخ قبل تفعيل المؤقتات:

```bash
sudo cp deploy/angelbot-backup.{service,timer} deploy/angelbot-persona.{service,timer} /etc/systemd/system/
sudo install -d -o angel -g angel -m 700 /opt/angelbot/backups
sudo systemctl daemon-reload
sudo systemctl enable --now angelbot-backup.timer angelbot-persona.timer
```

لأخذ نسخة يدوية أو فحص المقاييس:

```bash
ANGEL_DB_PATH=/opt/angelbot/data/angel.db ANGEL_BACKUP_DIR=/opt/angelbot/backups \
  scripts/backup_db.sh
python tools/metrics.py
```

وللاستعادة: أوقف الخدمة، وانسخ أحدث ملف `angel_*.db` إلى مسار قاعدة البيانات، وأعد التشغيل، وتحقق من نجاح `python bot.py --verify-db`.

### التحديث

```bash
git pull --ff-only
python tools/selftest.py
sudo systemctl restart angelbot
journalctl -u angelbot -n 30 --no-pager
```

## الاختبار

| الأداة | الغرض |
|---|---|
| `tools/selftest.py` | 50 فحصًا محليًا للاستيرادات والمخطط ومشغّلات FTS والذاكرة ونطاق الأرشيف وإحصاء الأوامر ومرشّح المخرجات. |
| `pytest -q` | حزمة اختبارات الوحدة والانحدار للأمان والكاش والوسائط وقاعدة البيانات والنشر والوثائق. |
| `tools/security_probe.py` | التحقق من صمود طبقات التفويض والتأكيد أمام محاولات الحقن. |
| `tools/recall_probe.py` | اختبار استرجاع 10 حقائق عربية بصياغات مختلفة على قاعدة بيانات مؤقتة. |
| `tools/gate_checks.py` | الفحوص الثابتة المستوردة في بوابة التشغيل، بما فيها منع `shell=True`. |
| `npx playwright test` (في `website/`) | اختبارات المتصفح الشاملة لصفحات الموقع والأوامر والتجاوب والثيمات والخصوصية. |

يخزّن فحص الاستدعاء عشر حقائق تجريبية في نسخة SQLite مؤقتة، ثم يسأل عن كل منها بصياغة مختلفة. مقتطف من مخرجات تشغيل فعلي:

```text
$ python tools/recall_probe.py
[HIT ] city    'مدينة الشمال'                 q='وين ساكن الحين؟'          n=8
[HIT ] job     'مهندس أنظمة'                  q='وش شغلك بالضبط؟'          n=8
[HIT ] pet     'قطة اسمها رملة'               q='عندك حيوان في البيت؟'     n=8
…
recall: 10/10 = 100%
```

## بوابات الجودة

تعمل `tools/selftest.py` عند كل بدء خدمة، ويمكن تشغيل الحزمة كاملةً عبر `make check`. وتعمل الفحوص كلها تلقائيًا في `.github/workflows/checks.yml` عند كل دفع أو طلب دمج:

| البوابة | الأمر | ما تمنعه |
|---|---|---|
| الفحص الذاتي | `python tools/selftest.py` | أي كسر في الاستيرادات أو المخطط أو FTS أو عدد الأوامر |
| حزمة الاختبارات | `python -m pytest -q` | أي تراجع في سلوك البوت أو قاعدة البيانات أو النشر |
| فحص الأسرار | `python scripts/scan_secrets.py` | تسريب أي مفاتيح أو رموز سرية في الملفات أو التاريخ |
| اتساق الإصدار | `pytest tests/test_release_consistency.py` | اختلاف رقم الإصدار بين الكود وسجل التغييرات والموقع |
| أصول الوثائق | `pytest tests/test_docs_assets.py` | أن تشير المخططات إلى وحدات موجودة فعلًا، وأن تكون كل لقطة مستخدمة |

## الأمان

- تعتمد صلاحيات المالك على معرّفات ديسكورد الرقمية الثابتة، لا على الأسماء أو الألقاب.
- الإجراءات غير القابلة للتراجع (`PURGE` و`BAN` و`CLEAR_WARNINGS`) تدخل طابور الانتظار من كل الواجهات ولا تُنفَّذ إلا بعد كتابة `تأكيد` في القناة نفسها خلال 60 ثانية مع إعادة فحص الصلاحية والهدف، بينما تُنفَّذ الإجراءات الفردية القابلة للتراجع (`KICK` و`TIMEOUT` و`LOCK` والرتب و`WARN` و`UNBAN`) فور التحقق من الصلاحية والتسلسل الرتبي.
- البحث في الأرشيف محصور بالقنوات التي يستطيع السائل قراءتها، والرسائل الخاصة مستبعدة من أرشيف السيرفر.
- جميع اتصالات HTTP الصادرة تمر عبر `SafeAsyncResolver` لمنع الوصول إلى عناوين الشبكات الداخلية أو loopback أو metadata.
- النصوص غير الموثوقة تُعزل وتُطهَّر قبل إدخالها في موجه النموذج، وتخضع الصور البديلة لفحص magic bytes.
- الرسائل الخاصة الموجّهة للبوت تُسجَّل في `dm_logs` لمدة 30 يومًا وتُحوَّل للمالك؛ يُنصح بإبلاغ الأعضاء بذلك مسبقًا.
- تمر الردود الصادرة عبر `angel/output_filter.py` لحجب `@everyone` والنصوص الشبيهة بالرموز السرية والوسوم الداخلية وأي ادعاء كاذب بتنفيذ إجراء معلّق.
- يمنع السكربت أي استدعاء `shell=True` أو `os.system` في شيفرة التشغيل.
- للإبلاغ الخاص عن الثغرات الأمنية راجع [SECURITY.md](SECURITY.md).

## قيود معروفة

التفاصيل الكاملة في [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md):

- التحقق الفعلي من تشفير الصوت DAVE يتطلب وجود مستمع ثانٍ داخل قناة صوتية حية على ديسكورد.
- استخراج الصوت من يوتيوب يحتاج Deno 2.9+ وقد يتطلب ملف `cookies.txt`، بينما يعمل SoundCloud بدونهما.
- النسخ الاحتياطية الليلية تُحفظ محليًا على نفس الخادم ضمن `ANGEL_BACKUP_DIR` لمدة 14 يومًا.
- الملاحظات المثبتة ترتبط بالعضو عبر السيرفرات، بينما يقتصر الأرشيف على كل سيرفر على حدة.
- سلسلة النماذج تستخدم حصص Google AI Studio المجانية؛ حدوث `429` يومي يبرّد النموذج حتى منتصف ليل Pacific.

## الوثائق

- فهرس الوثائق الكامل: [docs/README.md](docs/README.md).
- مسرد المصطلحات المشترك: [GLOSSARY.md](GLOSSARY.md).
- خريطة الحزم والبوابات: [ARCHITECTURE.md](ARCHITECTURE.md).
- مكونات النظام والموقع وحدود الثقة: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- مرجع الأوامر والصلاحيات: [docs/COMMANDS.md](docs/COMMANDS.md).
- نموذج البيانات والجداول: [docs/DATA_MODEL.md](docs/DATA_MODEL.md).
- إدارة الذاكرة والخصوصية: [docs/MEMORY.md](docs/MEMORY.md).
- القرارات التصميمية والمعمارية: [docs/DECISIONS.md](docs/DECISIONS.md) وسجلات [docs/adr/](docs/adr/).
- سلوك استخراج الوسائط حسب المنصة: [docs/GALLERY.md](docs/GALLERY.md).

## الحالة

يعمل AngelBot بالإصدار **v1.1.0** على Python 3.12 مع موقع توثيق مبني بـ Astro، والترحيب مفتوح بالبلاغات وطلبات التحسين.

## المساهمة

اقرأ [CONTRIBUTING.md](CONTRIBUTING.md) و[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) قبل فتح طلب دمج؛ فدليل المساهمة يوضّح الفحوص المطلوبة وصيغة رسائل الإيداع.

## الترخيص

MIT — راجع [LICENSE](LICENSE).

## الصيانة

يُدار المشروع ويُصان عبر [Certainty7](https://github.com/Certainty7).

## شكر وتقدير

بُني باستخدام [discord.py](https://github.com/Rapptz/discord.py) و[SQLite FTS5](https://www.sqlite.org/fts5.html) و[yt-dlp](https://github.com/yt-dlp/yt-dlp) و[FFmpeg](https://ffmpeg.org/) و[Gemini API](https://ai.google.dev/).
