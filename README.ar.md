<div align="center">

# أنجل

**بوت ديسكورد عربي لسيرفرات المجتمع.**

[**الموقع**](https://angel.aetherisnode.cloud/ar/) · [English](README.md)

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/) [![discord.py](https://img.shields.io/badge/discord.py-2.7.1-5865F2?logo=discord&logoColor=white)](https://discordpy.readthedocs.io/) [![SQLite](https://img.shields.io/badge/SQLite-FTS5-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/fts5.html) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) [![Release](https://img.shields.io/badge/release-v1.1.3-E9A9B6)](https://github.com/Certainty7/angelbot/releases/tag/v1.1.3) [![CI](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml/badge.svg?branch=master)](https://github.com/Certainty7/angelbot/actions/workflows/checks.yml)

[المزايا](#المزايا) · [البدء السريع](#البدء-السريع) · [الإعدادات](#الإعدادات) · [التحديث](#التحديث) · [الوثائق](#الوثائق)

</div>

---

## نظرة عامة

أنجل بوت ديسكورد خفيف يعمل باستضافة ذاتية ويتحدث العربية أولًا. يعمل كعملية بايثون واحدة مع قاعدة SQLite واحدة، ولا يحفظ من ذاكرة الأعضاء إلا ما يثبتونه بأنفسهم، ويطلب تأكيدًا مكتوبًا داخل القناة قبل أي إجراء إشرافي لا رجعة فيه.

<p align="center"><a href="https://angel.aetherisnode.cloud/ar/"><img src="docs/screenshots/website-home.png" alt="الصفحة الرئيسية لموقع أنجل" width="880"></a></p>

## المزايا

- **محادثة عربية أولًا** — ردود بالعربية مع ضبط اللهجة والشخصية لكل سيرفر.
- **بحث في الأرشيف بنطاق القنوات** — فهرس SQLite FTS5 لرسائل السيرفر، محصور بالقنوات التي يقرأها السائل.
- **ذاكرة صريحة فقط** — يثبّت العضو ملاحظاته وينساها عبر `/memory`، دون ملفات تعريفية خفية.
- **إشراف محمي** — الطرد والحظر والكتم المؤقت والمسح والإنذارات والأقفال والرتب وسجل الإشراف، مع تأكيد مكتوب خلال 60 ثانية للإجراءات التي لا رجعة فيها.
- **أدوات وسائط** — استخراج من TikTok وX وInstagram وReddit بتنزيلات آمنة وحذف للملفات المؤقتة.
- **أدوات المجتمع** — الخبرة وبطاقات المستوى والسمعة والسحوبات والتذاكر والاستطلاعات والغياب والردود التلقائية والرسائل المثبتة والرتبة التلقائية.
- **موسيقى اختيارية** — `/play` و`/skip` و`/queue` و`/playlist` عبر الصوت في ديسكورد.
- **جاهزية تشغيلية** — وحدات systemd مقوّاة، وصورة Docker للقراءة فقط، وبوابة فحص محلية قبل الإقلاع، ونسخ احتياطي مفحوص السلامة.

## البدء السريع

**المتطلبات:** Python 3.12 و`git` و`ffmpeg` وتطبيق ديسكورد مع تفعيل نية **Message Content**، ومفتاح Gemini API.

### عبر Docker Compose (3 خطوات)

```bash
cp .env.example .env      # اضبط DISCORD_TOKEN وANGEL_OWNER_ID وGEMINI_API_KEY
docker compose up -d --build
docker compose logs -f angelbot
```

### محليًا عبر Python (4 خطوات)

```bash
git clone https://github.com/Certainty7/angelbot.git && cd angelbot
python3.12 -m venv venv && source venv/bin/activate && pip install -r requirements.txt
cp .env.example .env      # اضبط القيم الثلاث المطلوبة أعلاه
python tools/selftest.py && python bot.py
```

تنتهي بوابة الفحص المحلية بالسطر `49/49 checks passed`. ينشئ التشغيل الأول قاعدة `chat_history.db`؛ وفّع **Server Members** فقط عند استخدام الرتبة التلقائية أو سجل الانضمام (`ENABLE_MEMBERS_INTENT=1`). للاستضافة الدائمة على لينكس استخدم [`deploy/angelbot.service`](deploy/angelbot.service).

## الإعدادات

تُقرأ الإعدادات من `.env`، و[`.env.example`](.env.example) يحتوي القائمة الكاملة.

| المتغير | مطلوب | الوصف |
|---|---|---|
| `DISCORD_TOKEN` | نعم | رمز البوت من بوابة مطوّري ديسكورد. |
| `ANGEL_OWNER_ID` | نعم | معرّف ديسكورد الرقمي للمالك؛ يرفض البوت الإقلاع بدونه. |
| `GEMINI_API_KEY` | نعم | مفتاح Google AI Studio. |
| `ANGEL_DB_PATH` | لا | مسار ملف SQLite (الافتراضي `chat_history.db`). |
| `ANGEL_TIMEZONE` | لا | المنطقة الزمنية IANA لساعات الهدوء وإعادة الضبط اليومي (الافتراضي `UTC`). |
| `ENABLE_MEMBERS_INTENT` | لا | اضبطه على `1` بعد تفعيل Server Members في البوابة. |
| `MUSIC_ENABLED` | لا | اضبطه على `0` لتعطيل وحدة الموسيقى. |
| `ANGEL_DAILY_COST_LIMIT_USD` | لا | سقف الإنفاق اليومي على النماذج بالدولار. |

## التحديث

```bash
git pull --ff-only
source venv/bin/activate
pip install -r requirements.txt
python tools/selftest.py
sudo systemctl restart angelbot
journalctl -u angelbot -n 30 --no-pager
```

شغّل `pip install -r requirements.txt` دائمًا قبل `tools/selftest.py` وقبل إعادة تشغيل الخدمة حتى لا تسبب تحديثات الاعتماديات انقطاعًا.

## النشر

ثبّت وحدة systemd ومؤقتات الصيانة الاختيارية:

```bash
sudo cp deploy/angelbot.service /etc/systemd/system/angelbot.service
sudo cp deploy/angelbot-backup.{service,timer} deploy/angelbot-persona.{service,timer} /etc/systemd/system/
sudo install -d -o angel -g angel -m 700 /opt/angelbot/backups
sudo systemctl daemon-reload
sudo systemctl enable --now angelbot.service angelbot-backup.timer angelbot-persona.timer
```

لأخذ نسخة احتياطية مفحوصة يدويًا استخدم [`scripts/backup_db.sh`](scripts/backup_db.sh). على ويندوز شغّل `powershell -ExecutionPolicy Bypass -File scripts/run_windows.ps1`. راجع [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md) للقيود الحالية.

## البنية

```mermaid
flowchart LR
  subgraph inbound["Inbound"]
    direction TB
    bot["bot.py<br/>gateway events"]
    cogs["cogs/<br/>slash commands"]
  end
  subgraph decision["Decision"]
    direction TB
    router["angel/router/<br/>natural-language router"]
    client["angel/client.py<br/>conversation"]
    brain["angel/brain.py<br/>model chain"]
  end
  subgraph guards["Guards"]
    direction TB
    authz["angel/authz.py<br/>permission + hierarchy"]
    confirm["angel/confirmations.py<br/>60 s confirmation gate"]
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
  route -- "phrase trigger" --> act["Bound action<br/>angel/router/triggers.py"]
  route -- "social link" --> media["Fetch media<br/>angel/media_pipeline/"]
  route -- "addressed to Angel" --> nl{"Command?<br/>angel/router/commands.py"}
  nl -- "reversible" --> run["Execute after<br/>permission check"]
  nl -- "irreversible" --> gate{"Confirmed in<br/>channel within 60 s?"}
  gate -- "yes" --> run
  gate -- "no" --> drop(["Expires, nothing runs"])
  nl -- "conversation" --> chat["Recall + model chain<br/>angel/brain.py"]
  chat --> out["Outgoing filter<br/>angel/output_filter.py"] --> reply(["Reply"])
```

## الوثائق

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — مكونات النظام ومسار الطلب وحدود الثقة.
- [docs/COMMANDS.md](docs/COMMANDS.md) — معاملات الأوامر وصلاحياتها (وأيضًا في [فهرس الموقع](https://angel.aetherisnode.cloud/ar/commands/)).
- [SECURITY.md](SECURITY.md) — سياسة الأمان ونموذج التعامل مع البيانات.
- [KNOWN_ISSUES.md](KNOWN_ISSUES.md) — القيود المعروفة وملاحظات المنصات.
- [CONTRIBUTING.md](CONTRIBUTING.md) — الفحوص المحلية والأسلوب وصيغة الإيداع.
- [docs/README.md](docs/README.md) — فهرس الوثائق الكامل، بما فيه نموذج البيانات والذاكرة والوسائط وسجلات القرارات.

<p align="center"><a href="https://angel.aetherisnode.cloud/ar/commands/"><img src="docs/screenshots/website-commands.png" alt="فهرس الأوامر على موقع أنجل" width="880"></a></p>

## الاختبار

```bash
python tools/selftest.py
python tools/security_probe.py
python tools/website-data-generator/generate.py --check
pytest -q
```

تجري بوابة الإقلاع المحلية `49/49 checks passed` وتحمي الاستيرادات والمخطط ومشغّلات FTS وعزل الذاكرة وإحصاء الأوامر والمرشّحات.

## الترخيص

MIT — راجع [LICENSE](LICENSE). صيانة [Certainty7](https://github.com/Certainty7).
