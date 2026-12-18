<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="website/src/assets/brand/mark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="website/src/assets/brand/mark-light.svg" />
  <img src="website/src/assets/brand/mark-light.svg" alt="شعار أنجل" width="56" height="56" />
</picture>

# أنجل

بوت ديسكورد عربي يعمل باستضافة ذاتية مع تأكيد مكتوب قبل الإجراءات الحساسة.

[الموقع](https://angel.aetherisnode.cloud/ar/) · [English](README.md) · [الوثائق](docs/README.md)

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/) [![discord.py](https://img.shields.io/badge/discord.py-2.7.1-5865F2?logo=discord&logoColor=white)](https://discordpy.readthedocs.io/) [![الإصدار](https://img.shields.io/badge/release-v2.0.0-E58EA6)](https://github.com/Certainty7/angelbot/releases/tag/v2.0.0) [![MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) [![CI](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml/badge.svg?branch=master)](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml)

</div>

<p align="center"><a href="https://angel.aetherisnode.cloud/ar/"><img src="docs/screenshots/website-home-ar.png" alt="الصفحة الرئيسية لموقع أنجل" width="840"></a></p>

## المزايا

- **محادثة عربية أولًا** — ردود عربية طبيعية مع ضبط اللهجة والشخصية لكل سيرفر.
- **أرشيف SQLite FTS5** — بحث نصي كامل في رسائل السيرفر، مقتصر على القنوات التي يقرأها العضو.
- **ذاكرة صريحة عبر `/memory`** — العضو يثبّت ملاحظاته وينساها بنفسه، دون جمع خفي.
- **إدارة محمية** — طرد وحظر وكتم مؤقت ومسح وإنذارات وأقفال ورتب وسجل إدارة، مع تأكيد مكتوب لمدة 60 ثانية قبل الإجراءات الحساسة.
- **روابط الوسائط** — استخراج من TikTok وX وInstagram وReddit بتنزيلات آمنة وحذف للملفات المؤقتة.
- **أدوات السيرفر والموسيقى** — serverinfo وuserinfo وavatar وping وأوضاع الحماية ومعرفة السيرفر والتشخيص، وموسيقى اختيارية (`/play` و`/skip` و`/queue` و`/playlist`).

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

كل الخيارات في [`.env.example`](.env.example)، ووحدات systemd وملاحظات الإنتاج في [`deploy/`](deploy/).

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
  <img src="docs/architecture.svg" alt="مخطط بنية أنجل: تفاعلات ديسكورد تمر عبر البوت والبوابات إلى الوحدات وقاعدة البيانات والخدمات الخارجية، ومعه مسار الموقع الثابت والتكامل المستمر" width="100%">
</picture>

نظرة عامة على مسار الطلبات من ديسكورد عبر البوت والبوابات إلى الوحدات وقاعدة البيانات والخدمات الخارجية، إضافة إلى الموقع الثابت ومسار البناء والتكامل المستمر.

## الأوامر والوثائق

<p align="center"><a href="https://angel.aetherisnode.cloud/ar/commands/"><img src="docs/screenshots/website-commands-ar.png" alt="فهرس الأوامر على موقع أنجل" width="840"></a></p>

- [docs/COMMANDS.md](docs/COMMANDS.md) — مرجع الأوامر وخياراتها وصلاحياتها.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — المكوّنات ومسار الطلب وحدود الثقة.
- [SECURITY.md](SECURITY.md) — سياسة الأمان ونموذج التعامل مع البيانات.
- [website/README.md](website/README.md) — بنية موقع Astro الثابت وأوامر البناء.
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
python scripts/scan_secrets.py
python tools/website-data-generator/generate.py --check
pytest -q
```

تشمل `pytest -q` بوابات الجودة الفعلية وفحوصات الأمان؛ شغّل المجموعة كاملة قبل فتح طلب دمج.

## الترخيص

MIT — راجع [LICENSE](LICENSE).
