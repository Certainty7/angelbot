<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/brand/mark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="docs/brand/mark-light.svg" />
  <img src="docs/brand/mark-light.svg" alt="شعار أنجل" width="56" height="56" />
</picture>

# أنجل

بوت ديسكورد عربي يعمل باستضافة ذاتية للإشراف والمحادثة والذاكرة والوسائط، مع حواجز واضحة قبل أي إجراء حساس.

[الموقع](https://angel.aetherisnode.cloud/ar/) · [English](README.md) · [الوثائق](docs/README.md) · [الأوامر](docs/COMMANDS.md) · [الأمان](SECURITY.md)

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/) [![discord.py](https://img.shields.io/badge/discord.py-2.x-5865F2?logo=discord&logoColor=white)](https://discordpy.readthedocs.io/) [![الإصدار](https://img.shields.io/github/v/release/Certainty7/angelbot?color=E58EA6&label=release)](https://github.com/Certainty7/angelbot/releases/latest) [![MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) [![CI](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml/badge.svg?branch=master)](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml)

</div>

<p align="center">
  <a href="https://angel.aetherisnode.cloud/ar/">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/website-home-ar-dark.png" />
      <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/website-home-ar-light.png" />
      <img src="docs/screenshots/website-home-ar-light.png" alt="الصفحة الرئيسية لموقع أنجل" width="840">
    </picture>
  </a>
</p>

يعمل أنجل كعملية Python 3.12 واحدة مع قاعدة SQLite محلية، لذلك يمكن تشغيله على سيرفر صغير دون خدمات إضافية. بني البوت حول صلاحيات ديسكورد الصريحة، والإجراءات القابلة للتراجع حين يكون ذلك ممكنًا، وفصل واضح بين ما يطلبه الأعضاء وما يُنفَّذ فعلًا. الموقع التعريفي متاح على [angel.aetherisnode.cloud](https://angel.aetherisnode.cloud/) و[angel.aetherisnode.cloud/ar/](https://angel.aetherisnode.cloud/ar/)، والبوت نفسه لا يعتمد على الموقع.

## أبرز القدرات

- **مسح ذكي حتى 500 رسالة** — الأمر `/purge` يقبل من 1 إلى 500 رسالة، ويحافظ على الرسائل المثبّتة افتراضيًا، ويدعم تحديد عضو معيّن، ويمسح على دفعات ضمن حدود ديسكورد.
- **إشراف بالعربية والإنجليزية** — الأوامر المفهومة باللغة الطبيعية تمر بنفس فحص الصلاحيات المستخدم في أوامر السلاش. الإجراءات الحساسة تنتظر 60 ثانية خلف زر **تأكيد** أو كلمة `تأكيد`، وإجراءات المهلة والقنوات القابلة للتراجع تعرض زر **تراجع** للمدة نفسها. مخرجات النموذج لا تشغّل أي أمر.
- **محادثات ذكاء اصطناعي بلا قيود يومية** — لا توجد حدود حصص يومية توقف المحادثة أو الملخصات أو توجيه أوامر الإشراف.
- **سلسلة نموذج Gemini 4 Helium** — `gemini-4-helium` افتراضيًا مع إمكانية ضبط مستوى التفكير وسلسلة نماذج احتياطية.
- **`/help` يناسب الجوال** — لوحة تفاعلية قابلة للنقر فيها اختيار للفئات وعرض للأوامر حسب صلاحيات العضو وقسم خاص بأوامر المحادثة.
- **47 أمرًا ضمن 8 فئات** — 40 أمر سلاش أساسيًا و3 قوائم سياق و4 أوامر موسيقى تُحمّل عند الحاجة.

ملاحظات كل إصدار تجدها في [CHANGELOG.ar.md](CHANGELOG.ar.md) و[إصدارات GitHub](https://github.com/Certainty7/angelbot/releases).

## المزايا

- **محادثة عربية أولًا** — ردود عربية طبيعية مع ضبط اللهجة والشخصية لكل سيرفر، عبر Gemini 4 Helium.
- **أوامر محادثة ثابتة النتائج** — عبارات عربية وإنجليزية للإشراف والملخصات والمهلات والأقفال والمسح، مع زر تأكيد وزر تراجع حيث يلزم.
- **إدارة محمية** — طرد وحظر وكتم مؤقت ومسح وإنذارات وأقفال ورتب وسجل إدارة، مع فحص صريح لصلاحيات ديسكورد وترتيب الرتب. الإجراءات الحساسة تتطلب تأكيدًا خلال 60 ثانية.
- **أرشيف وذاكرة على SQLite** — 12 جدولًا أساسيًا وفهرسان FTS5 في ملف واحد بوضع WAL. البحث في الأرشيف يشمل الرسائل التي يراها العضو فقط، والأعضاء يثبّتون ملاحظاتهم وينسونها عبر `/memory` ويمسحون بياناتهم عبر `/data delete`؛ لا يبني أنجل ملفات شخصية خفية.
- **وسائط من أربع منصات** — روابط TikTok وX وInstagram وReddit تُحل عبر فحوص HTTP آمنة وحدود حجم وتنظيف للملفات المؤقتة، دون استدعاء شل.
- **موسيقى اختيارية** — وحدة الصوت تُحمّل عند الحاجة وتضيف `/play` و`/skip` و`/queue` و`/playlist` عبر واجهات عامة، مع فحص جاهزية DAVE E2EE ومفتاح إيقاف `MUSIC_ENABLED=0`.
- **دعوة بلا Administrator** — يطلب أنجل 16 صلاحية ديسكورد محددة (منها `manage_roles` للإشراف) ولا يطلب صلاحية Administrator إطلاقًا.
- **أدوات السيرفر** — معلومات السيرفر والعضو والصورة وping وأوضاع الحماية ومعرفة السيرفر والتشخيص ولوحة `/help`.

## التشغيل السريع

المتطلبات: Python 3.12 و`git` و`ffmpeg` وتطبيق ديسكورد مع تفعيل صلاحية محتوى الرسائل (**Message Content**) ومفتاح Gemini API.

### عبر Docker Compose

```bash
cp .env.example .env      # اضبط DISCORD_TOKEN وANGEL_OWNER_ID وGEMINI_API_KEY
docker compose up -d --build
docker compose logs -f angelbot
```

### محليًا عبر Python

```bash
git clone https://github.com/Certainty7/angelbot.git && cd angelbot
python3.12 -m venv venv && source venv/bin/activate && pip install -r requirements.txt
cp .env.example .env      # اضبط القيم الثلاث المطلوبة أدناه
python -m pytest -q && python bot.py
```

| المتغير | مطلوب | الوصف |
|---|---|---|
| `DISCORD_TOKEN` | نعم | رمز البوت من بوابة مطوّري ديسكورد. |
| `ANGEL_OWNER_ID` | نعم | معرّف ديسكورد الرقمي للمالك؛ يرفض البوت الإقلاع بدونه. |
| `GEMINI_API_KEY` | نعم | مفتاح Google AI Studio. |
| `ANGEL_DB_PATH` | لا | مسار أرشيف SQLite؛ الافتراضي `chat_history.db`. |
| `ANGEL_TIMEZONE` | لا | المنطقة الزمنية بصيغة IANA مثل `Asia/Riyadh`؛ الافتراضي `UTC`. |
| `GEMINI_MODEL` | لا | تجاوز النموذج الأساسي؛ الافتراضي `gemini-4-helium`. |
| `GEMINI_THINKING_LEVEL` | لا | مستوى التفكير لنماذج Helium؛ الافتراضي `MINIMAL`. |

بقية الخيارات، ومنها سلسلة النماذج الاحتياطية وميزانية التفكير وإعدادات الموسيقى والأرشيف، في [`.env.example`](.env.example). وحدات systemd وملاحظات الإنتاج في [`deploy/`](deploy/).

<details>
<summary>التشغيل كخدمة systemd على لينكس</summary>

```bash
sudo cp deploy/angelbot.service /etc/systemd/system/angelbot.service
sudo cp deploy/angelbot-backup.{service,timer} /etc/systemd/system/
sudo install -d -o angel -g angel -m 700 /opt/angelbot/backups
sudo systemctl daemon-reload
sudo systemctl enable --now angelbot.service angelbot-backup.timer
```

</details>

## البنية

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/architecture-dark.svg">
  <img src="docs/architecture.svg" alt="مخطط بنية أنجل: تفاعلات ديسكورد تمر عبر البوت والموجّه والبوابات إلى الوحدات وقاعدة البيانات والخدمات الخارجية" width="100%">
</picture>

نظرة عامة على مسار الطلبات من ديسكورد عبر البوت والموجّه والبوابات إلى الوحدات وقاعدة البيانات والخدمات الخارجية. راجع [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) للمكوّنات وحدود الثقة، و[docs/DATA_MODEL.md](docs/DATA_MODEL.md) لمخطط قاعدة البيانات.

## الأوامر والوثائق

<p align="center">
  <a href="https://angel.aetherisnode.cloud/ar/commands/">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/website-commands-dark.png" />
      <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/website-commands-light.png" />
      <img src="docs/screenshots/website-commands-light.png" alt="فهرس أوامر أنجل" width="840">
    </picture>
  </a>
</p>

- [docs/COMMANDS.md](docs/COMMANDS.md) — الأوامر السبعة والأربعون وصلاحياتها ومسار التأكيد في أوامر المحادثة.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — المكوّنات ومسار الطلب ونموذج البيانات وحدود الثقة.
- [docs/MEMORY.md](docs/MEMORY.md) — ما يحفظه أنجل وما يرفض استنتاجه وكيف يمحو العضو بياناته.
- [SECURITY.md](SECURITY.md) — سياسة الأمان ونموذج التعامل مع البيانات.
- [docs/README.md](docs/README.md) — فهرس الوثائق الكامل.

<details>
<summary>البنية ومسار الطلبات (Mermaid)</summary>

```mermaid
flowchart LR
  subgraph inbound["Inbound"]
    direction TB
    bot["bot.py<br/>gateway events"]
    cogs["cogs/<br/>slash commands"]
  end
  subgraph decision["Decision"]
    direction TB
    router["angel/nl_router.py<br/>safe member intents"]
    client["angel/client.py<br/>conversation"]
    brain["angel/brain.py<br/>model chain"]
  end
  subgraph guards["Guards"]
    direction TB
    authz["angel/config.py<br/>permission + hierarchy"]
    confirm["angel/slash_confirm.py<br/>60 s confirmation gate"]
    filter["angel/output_filter.py<br/>outgoing filter"]
  end
  subgraph state["State and I/O"]
    direction TB
    queue["angel/work_queue.py<br/>bounded writes"]
    db[("angel/db/<br/>SQLite WAL + FTS5")]
    media["angel/media_pipeline/<br/>social link resolvers"]
    net["angel/net.py<br/>SSRF-safe HTTP"]
  end
  inbound --> decision
  decision --> guards
  inbound -- "archive writes" --> state
  decision -- "recall, media, model calls" --> state
```

```mermaid
flowchart LR
  msg(["Discord message"]) --> archive[("Archive<br/>angel/db/")]
  archive --> route{"Route"}
  route -- "social link" --> media["Fetch media<br/>angel/media_pipeline/"]
  route -- "addressed to Angel" --> nl{"Safe intent?<br/>angel/nl_router.py"}
  nl -- "reversible" --> run["Execute after<br/>permission check"]
  nl -- "irreversible" --> gate{"Confirmed in<br/>channel within 60 s?"}
  gate -- "yes" --> run
  gate -- "no" --> drop(["Expires, nothing runs"])
  nl -- "conversation" --> chat["Recall + model chain<br/>angel/brain.py"]
  chat --> out["Outgoing filter<br/>angel/output_filter.py"] --> reply(["Reply"])
```

</details>

## الاختبار

```bash
ruff check .
python -m compileall -q bot.py angel cogs scripts tests
python scripts/scan_secrets.py
pytest -q
```

يشغّل `make check` البوابات نفسها محليًا. تتضمن `pytest -q` بوابات الجودة وفحوصات الأمان وفحوصات الوثائق؛ شغّل المجموعة كاملة قبل فتح طلب دمج.

## الترخيص

MIT — راجع [LICENSE](LICENSE).
