# راهنمای استقرار تولیدی کتابخانهٔ بروکا (Broca Library) روی Altare Sandbox

این راهنما مراحل کامل آماده‌سازی، نصب، پیکربندی، اجرا، پشتیبان‌گیری، بازیابی، به‌روزرسانی و راستی‌آزمایی ربات **کتابخانهٔ بروکا (Broca Library)** را روی **Altare Sandbox** با سیستم‌عامل **Ubuntu 24.04** شرح می‌دهد.

> **نکتهٔ بسیار مهم دربارهٔ بستر استقرار:**
> این ربات برای **Altare Sandbox** (فایل‌سیستم لینوکس پایدار / Persistent) طراحی شده است، **نه** Altare App Hosting یا کانتینرهای موقت (Ephemeral). در Altare Sandbox موارد زیر باید در مسیر پایدار و خارج از مخزن Git نگهداری شوند:
> - پایگاه دادهٔ SQLite (`database/`)
> - فایل‌های آموزشی آپلودشده (`documents/`)
> - فایل نشست تلگرام Telethon (`sessions/`)
> - نسخه‌های پشتیبان (`backups/`)
> - لاگ‌های برنامه (`logs/`)
>
> همچنین این ربات از طریق اتصال خروجی **Telethon (MTProto)** به تلگرام متصل می‌شود و **هیچ وابستگی به پورت HTTP ورودی ندارد**.

---

## ۱. ساخت و آماده‌سازی Altare Sandbox

1. وارد کنسول Altare شوید: `https://console.altare.gg/apps/new`
2. از منو بخش **Apps** را باز کنید.
3. گزینهٔ **New app** را انتخاب کنید.
4. بخش **Software** را برگزینید.
5. گزینهٔ **Sandboxes** را انتخاب کنید.
6. سیستم‌عامل **Ubuntu 24.04** را انتخاب کنید.
7. منابع سخت‌افزاری متناسب (CPU، RAM و فضای دیسک پایدار کافی برای جزوات و بکاپ‌ها) را تنظیم کنید.
8. دسترسی **SSH** را فعال کنید.
9. پس از آماده شدن سندباکس، از طریق SSH به آن متصل شوید:

```bash
ssh <USER>@<SANDBOX_HOST>
```

---

## ۲. توسعهٔ محلی (Local Development) در برابر سرور تولیدی

برای آزمایش و توسعه روی سیستم شخصی خود، از محیط ایزوله و مسیر دادهٔ محلی استفاده کنید و هرگز فایل `.env` واقعی را در Git ثبت نکنید:

```bash
git clone https://github.com/AmiraliGhamkhar/Broca-lib.git
cd Broca-lib
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
# مقادیر BOT_TOKEN, API_ID, API_HASH, ADMIN_IDS را در .env وارد کنید (BROCA_DATA_DIR=~/broca-data)
python -m broca_bot --check
python -m pytest -q
python -m broca_bot
```

در سرور تولیدی (**Altare Sandbox**) به جای `requirements-dev.txt` فقط **`requirements.txt`** نصب می‌شود، داده‌ها به جای `~/broca-data` در **`/var/lib/broca`** نگهداری می‌شوند، فایل تنظیمات در **`/etc/broca/broca.env`** قرار می‌گیرد و ربات با کاربر غیرروت **`broca`** و ناظر فرایند اجرا می‌شود.

---

## ۳. راه‌اندازی اولیهٔ سرور (Initial Server Setup)

تمام دستورهای زیر را روی Altare Sandbox (با دسترسی `sudo`) اجرا کنید.

### ۳.۱ به‌روزرسانی بسته‌های Ubuntu و نصب پیش‌نیازها

```bash
sudo apt-get update && sudo apt-get upgrade -y
sudo apt-get install -y python3 python3-pip python3-venv git sqlite3 ca-certificates
```

بررسی نسخهٔ پایتون و SQLite (باید Python 3.11+ باشد؛ Ubuntu 24.04 به‌صورت پیش‌فرض Python 3.12 دارد):

```bash
python3 --version
sqlite3 --version
```

### ۳.۲ ساخت کاربر غیرروت برنامه (`broca`)

```bash
sudo useradd --system --home-dir /var/lib/broca --shell /usr/sbin/nologin --user-group broca
```

### ۳.۳ کلون مخزن و نصب وابستگی‌های تولیدی

کد برنامه در `/opt/broca-lib` قرار می‌گیرد (کاملاً جدا از `/var/lib/broca`):

```bash
sudo git clone https://github.com/AmiraliGhamkhar/Broca-lib.git /opt/broca-lib
sudo chown -R root:broca /opt/broca-lib
sudo chmod -R o-w /opt/broca-lib

sudo python3 -m venv /opt/broca-lib/.venv
sudo /opt/broca-lib/.venv/bin/pip install --upgrade pip
sudo /opt/broca-lib/.venv/bin/pip install -r /opt/broca-lib/requirements.txt
sudo /opt/broca-lib/.venv/bin/pip check
```

> برای اجرای ایمن `git pull` در به‌روزرسانی‌های بعدی با دسترسی `root` یا یک کاربر استقرار مشخص، کلون تحت مالکیت `root:broca` نگه داشته شده تا کاربر `broca` فقط مجوز خواندن/اجرا روی کد داشته باشد و نتواند کد مخزن را تغییر دهد.

### ۳.۴ ساخت ساختار پوشه‌های پایدار و تنظیم مجوزها

ساختار استاندارد خارج از مخزن Git:

```text
/var/lib/broca/
├── database/    # پایگاه دادهٔ SQLite (WAL)
├── documents/   # فایل‌های آموزشی آپلودشده
├── temporary/   # فضای موقت هنگام آپلود
├── sessions/    # فایل نشست Telethon
├── backups/     # نسخه‌های پشتیبان SQLite
└── logs/        # لاگ‌های JSON چرخشی
```

ساخت پوشه‌ها و تنظیم مالکیت و سطح دسترسی سخت‌گیرانه (`0700`):

```bash
sudo mkdir -p /var/lib/broca/{database,documents,temporary,sessions,backups,logs}
sudo chown -R broca:broca /var/lib/broca
sudo chmod 700 /var/lib/broca /var/lib/broca/{database,documents,temporary,sessions,backups,logs}
```

---

## ۴. پیکربندی متغیرهای محیطی (Environment Configuration)

فایل محیطی تولیدی در `/etc/broca/broca.env` ذخیره می‌شود تا اسرار هرگز وارد مخزن Git نشوند:

```bash
sudo mkdir -p /etc/broca
sudo cp /opt/broca-lib/deploy/broca.env.example /etc/broca/broca.env
sudo chown root:broca /etc/broca /etc/broca/broca.env
sudo chmod 750 /etc/broca
sudo chmod 640 /etc/broca/broca.env
sudo nano /etc/broca/broca.env
```

### جدول متغیرهای محیطی

| متغیر | الزامی | مقدار اولیه / پیشنهادی | توضیح |
|---|---|---|---|
| `BOT_TOKEN` | بله | *(دریافت از `@BotFather`)* | توکن ربات تلگرام |
| `API_ID` | بله | *(دریافت از `my.telegram.org`)* | شناسهٔ عددی API تلگرام |
| `API_HASH` | بله | *(دریافت از `my.telegram.org`)* | هش محرمانهٔ API تلگرام |
| `ADMIN_IDS` | بله | `6094930586,163670493` | شناسه‌های عددی مدیران مجاز (جداشده با کاما) |
| `BROCA_CHANNEL_USERNAME` | خیر | `@BrocaMed` | نام کاربری کانال الزامی برای بررسی عضویت |
| `BROCA_DATA_DIR` | خیر | `/var/lib/broca` | مسیر ریشهٔ داده‌های پایدار (باید خارج از Git باشد) |
| `APP_TIMEZONE` | خیر | `Asia/Tehran` | منطقهٔ زمانی استاندارد IANA برای زمان لاگ‌ها |
| `LOG_LEVEL` | خیر | `INFO` | سطح لاگ (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`) |
| `BROCA_MAX_UPLOAD_MB` | خیر | `50` | حداکثر حجم مجاز فایل آپلودی به مگابایت (`1` تا `2000`) |

> **پیش‌نیاز تلگرام:** پیش از شروع ربات، حتماً ربات را با دسترسی **Admin** به کانال **`@BrocaMed`** اضافه کنید تا Telethon بتواند وضعیت عضویت کاربران را بررسی کند.

---

## ۵. مقداردهی اولیهٔ پایگاه داده (Database Initialization)

پس از پر کردن `/etc/broca/broca.env`، دستور `--check` را با کاربر `broca` اجرا کنید. این دستور تنظیمات را اعتبارسنجی می‌کند، پوشه‌های پایدار را با مجوز `0700` آماده می‌سازد و پایگاه دادهٔ SQLite را بدون اتصال به تلگرام ایجاد/ارتقا می‌دهد:

```bash
sudo -u broca /opt/broca-lib/.venv/bin/python -m broca_bot --env-file /etc/broca/broca.env --check
```

سپس سلامت ساختار و کلیدهای خارجی پایگاه داده را بررسی کنید:

```bash
sudo -u broca /opt/broca-lib/.venv/bin/python -m broca_bot --env-file /etc/broca/broca.env --verify-db
```

خروجی مورد انتظار:
- `Configuration OK`
- `Database OK (schema v4, integrity=ok, foreign_keys=0): /var/lib/broca/database/broca.sqlite3`

---

## ۶. اجرای ربات و مدیریت فرایند (Running & Process Management)

**ابتدا بررسی کنید که آیا `systemd` در Altare Sandbox فعال و در حال اجرا است یا خیر** (هرگز بدون بررسی فرض نکنید `systemd` وجود دارد):

```bash
ps -p 1 -o pid,comm=
[ -d /run/systemd/system ] && echo "systemd is running" || echo "systemd is NOT running"
```

### حالت الف: اگر `systemd` فعال و در حال اجرا بود

فایل سرویس آماده در `deploy/broca-bot.service` شامل اجرای غیرروت (`User=broca`)، مسیر کاری (`/opt/broca-lib`)، فایل محیطی (`/etc/broca/broca.env`)، راه‌اندازی خودکار (`Restart=always`, `RestartSec=5`)، خاموشی امن با `SIGTERM` (`TimeoutStopSec=30`) و لاگ پایدار در `journald` است.

```bash
sudo cp /opt/broca-lib/deploy/broca-bot.service /etc/systemd/system/broca-bot.service
sudo systemctl daemon-reload
sudo systemctl enable --now broca-bot
sudo systemctl status broca-bot
```

برای اطمینان از ماندگاری لاگ‌های `journald` در ریبوت‌ها (اختیاری):

```bash
sudo mkdir -p /var/log/journal
sudo systemd-tmpfiles --create --prefix /var/log/journal
sudo systemctl restart systemd-journald
```

فعال‌سازی بکاپ خودکار روزانه با تایمر `systemd` (اختیاری اما توصیه‌شده):

```bash
sudo cp /opt/broca-lib/deploy/broca-backup.service /etc/systemd/system/broca-backup.service
sudo cp /opt/broca-lib/deploy/broca-backup.timer /etc/systemd/system/broca-backup.timer
sudo systemctl daemon-reload
sudo systemctl enable --now broca-backup.timer
sudo systemctl list-timers broca-backup.timer
```

مدیریت سرویس با `systemd`:

```bash
sudo systemctl status broca-bot        # وضعیت سرویس
sudo systemctl restart broca-bot       # راه‌اندازی مجدد
sudo systemctl stop broca-bot          # توقف امن (graceful shutdown)
sudo journalctl -u broca-bot -n 100 -f # مشاهدهٔ زندهٔ لاگ‌ها
```

### حالت ب: اگر `systemd` در سندباکس فعال نبود

اگر PID 1 `systemd` نیست (مثلاً محیط مبتنی بر کانتینر)، از **`supervisor`** استفاده کنید:

```bash
sudo apt-get update
sudo apt-get install -y supervisor
sudo cp /opt/broca-lib/deploy/supervisor-broca-bot.conf /etc/supervisor/conf.d/broca-bot.conf
```

راه‌اندازی سرویس `supervisor` و بارگذاری برنامه:

```bash
sudo service supervisor start || sudo supervisord -c /etc/supervisor/supervisord.conf
sudo supervisorctl reread
sudo supervisorctl update
sudo supervisorctl status broca-bot
```

مدیریت فرایند با `supervisorctl`:

```bash
sudo supervisorctl status broca-bot
sudo supervisorctl restart broca-bot
sudo supervisorctl stop broca-bot
sudo tail -n 100 -f /var/lib/broca/logs/broca.log
```

---

## ۷. به‌روزرسانی ربات از GitHub (Updating the Bot)

برای به‌روزرسانی ایمن در Altare Sandbox **از دستورهای Altare App Hosting استفاده نکنید**. مراحل زیر را به ترتیب اجرا کنید:

```bash
# ۱) گرفتن بکاپ آنلاین از دیتابیس پیش از هر تغییر
sudo -u broca /opt/broca-lib/.venv/bin/python -m broca_bot --env-file /etc/broca/broca.env --backup --backup-retain 14

# ۲) دریافت آخرین تغییرات مخزن
cd /opt/broca-lib
sudo git fetch origin
sudo git pull --ff-only origin main

# ۳) نصب وابستگی‌های به‌روزشده
sudo /opt/broca-lib/.venv/bin/pip install -r /opt/broca-lib/requirements.txt

# ۴) بررسی پیکربندی و اجرای امن مهاجرت‌های احتمالی دیتابیس
sudo -u broca /opt/broca-lib/.venv/bin/python -m broca_bot --env-file /etc/broca/broca.env --check
sudo -u broca /opt/broca-lib/.venv/bin/python -m broca_bot --env-file /etc/broca/broca.env --verify-db

# ۵) ری‌استارت ربات و بررسی لاگ‌ها (مطابق ناظر فعال)
# اگر systemd دارید:
sudo systemctl restart broca-bot && sudo journalctl -u broca-bot -n 50 --no-pager
# یا اگر supervisor دارید:
sudo supervisorctl restart broca-bot && sudo tail -n 50 /var/lib/broca/logs/broca.log
```

---

## ۸. پشتیبان‌گیری و بازیابی (Backup & Restore)

### ۸.۱ پشتیبان‌گیری آنلاین از SQLite

از کپی مستقیم فایل `broca.sqlite3` در حال اجرا خودداری کنید؛ در حالت WAL ممکن است داده‌های ثبت‌شده هنوز در فایل `-wal` باشند. برای تهیهٔ اسنپ‌شات سازگار و بررسی‌شده از `--backup` استفاده کنید:

```bash
sudo -u broca /opt/broca-lib/.venv/bin/python -m broca_bot --env-file /etc/broca/broca.env --backup --backup-retain 14
```

خروجی در `/var/lib/broca/backups/broca-<TIMESTAMP>-<HASH>.sqlite3` با مجوز `0600` ذخیره می‌شود و به‌طور خودکار `PRAGMA integrity_check` و `PRAGMA foreign_key_check` را بررسی می‌کند.

اگر `systemd` ندارید، می‌توانید با `cron` برای کاربر `broca` بکاپ روزانه بگذارید:

```bash
sudo crontab -u broca -e
```

خط زیر را اضافه کنید (هر شب ساعت ۰۳:۳۰ به وقت سرور):

```cron
30 3 * * * /opt/broca-lib/.venv/bin/python -m broca_bot --env-file /etc/broca/broca.env --backup --backup-retain 14 >> /var/lib/broca/logs/cron-backup.log 2>&1
```

### ۸.۲ پشتیبان‌گیری هماهنگ از پایگاه داده + جزوات (Full Backup)

اسنپ‌شات SQLite شامل فایل‌های آپلودشده در `documents/`، نشست `sessions/` و تنظیمات `/etc/broca/broca.env` نیست. برای یک بکاپ کامل و قابل بازیابی (برای انتقال به فضای ذخیره‌سازی خارج از سرور):

```bash
# ۱) توقف امن ربات تا فایل‌های documents و دیتابیس کاملاً همگام باشند
sudo systemctl stop broca-bot   # یا: sudo supervisorctl stop broca-bot

# ۲) ساخت اسنپ‌شات تاییدشدهٔ دیتابیس
sudo -u broca /opt/broca-lib/.venv/bin/python -m broca_bot --env-file /etc/broca/broca.env --backup

# ۳) بسته‌بندی آخرین اسنپ‌شات + پوشهٔ documents
LATEST_DB=$(sudo ls -1t /var/lib/broca/backups/broca-*.sqlite3 | head -n 1)
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
sudo mkdir -p /root/broca-offsite-staging
sudo tar -czf "/root/broca-offsite-staging/broca-full-${STAMP}.tar.gz" \
    --transform="s|^var/lib/broca/backups/.*|database/broca.sqlite3|" \
    "${LATEST_DB}" /var/lib/broca/documents

# ۴) شروع مجدد ربات
sudo systemctl start broca-bot  # یا: sudo supervisorctl start broca-bot
```

> فایل `/root/broca-offsite-staging/broca-full-*.tar.gz` را همراه با یک کپی رمزگذاری‌شده از `/etc/broca/broca.env` به خارج از سرور (Off-host) منتقل کنید.

### ۸.۳ راستی‌آزمایی فایل پشتیبان (Backup Verification)

پیش از اعتماد به هر اسنپ‌شات SQLite، سلامت آن را مستقیماً بررسی کنید:

```bash
LATEST_DB=$(sudo ls -1t /var/lib/broca/backups/broca-*.sqlite3 | head -n 1)
sudo sqlite3 "${LATEST_DB}" "PRAGMA integrity_check;" "PRAGMA foreign_key_check;" "PRAGMA user_version;"
```

خروجی سالم باید دقیقاً `ok`، خروجی خالی برای کلید خارجی و شمارهٔ نسخهٔ اسکیما (مثلاً `4`) را نشان دهد.

### ۸.۴ بازیابی (Restore Procedure)

```bash
# ۱) توقف کامل ربات و ناظر فرایند
sudo systemctl stop broca-bot   # یا: sudo supervisorctl stop broca-bot

# ۲) تهیهٔ کپی بازگشت (Rollback) از وضعیت فعلی
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
sudo cp -a /var/lib/broca "/var/lib/broca.rollback-${STAMP}"

# ۳) کنار گذاشتن دیتابیس فعلی و فایل‌های جانبی WAL/SHM (هرگز WAL قدیمی را کنار بکاپ جدید نگذارید!)
sudo rm -f /var/lib/broca/database/broca.sqlite3-wal /var/lib/broca/database/broca.sqlite3-shm /var/lib/broca/database/broca.sqlite3-journal

# ۴) جایگذاری فایل اسنپ‌شات انتخاب‌شده و فایل‌های متناظر documents/
sudo cp /path/to/backup/broca.sqlite3 /var/lib/broca/database/broca.sqlite3
sudo rm -rf /var/lib/broca/documents/*
sudo cp -a /path/to/backup/documents/. /var/lib/broca/documents/

# ۵) بازگردانی مالکیت و مجوزها
sudo chown -R broca:broca /var/lib/broca
sudo chmod 700 /var/lib/broca /var/lib/broca/{database,documents,temporary,sessions,backups,logs}
sudo chmod 600 /var/lib/broca/database/broca.sqlite3

# ۶) بررسی پیکربندی، مهاجرت احتمالی و راستی‌آزمایی سلامت SQLite
sudo -u broca /opt/broca-lib/.venv/bin/python -m broca_bot --env-file /etc/broca/broca.env --check
sudo -u broca /opt/broca-lib/.venv/bin/python -m broca_bot --env-file /etc/broca/broca.env --verify-db

# ۷) شروع مجدد ربات و بررسی لاگ
sudo systemctl start broca-bot  # یا: sudo supervisorctl start broca-bot
```

### ۸.۵ اسنپ‌شات‌های Altare (Altare Snapshots)

در صورت پشتیبانی از قابلیت Snapshot دیسک در پنل Altare Sandbox:
1. پیش از گرفتن Snapshot در کنسول Altare، ربات را به‌صورت امن متوقف کنید تا فایل نشست و WAL دیتابیس در حالت پایدار (`checkpoint`) روی دیسک ذخیره شوند (`sudo systemctl stop broca-bot` یا `sudo supervisorctl stop broca-bot`).
2. Snapshot سندباکس را در پنل Altare ایجاد کنید.
3. ربات را دوباره راه‌اندازی کنید (`start`).

---

## ۹. چک‌لیست راستی‌آزمایی پس از استقرار (Deployment Verification)

پس از نصب و اجرای واقعی روی Altare Sandbox، تک‌تک موارد زیر را بررسی و تیک بزنید:

1. **محیط پایتون کار می‌کند:**
   `/opt/broca-lib/.venv/bin/python --version` و `/opt/broca-lib/.venv/bin/pip check` بدون خطا اجرا شوند.
2. **Telethon احراز هویت می‌شود:**
   در لاگ‌ها پیام `"bot started"` همراه با `bot_id` و `bot_username` ثبت شود.
3. **ربات شروع می‌شود:**
   `systemctl status broca-bot` یا `supervisorctl status broca-bot` وضعیت `active (running)` / `RUNNING` نشان دهد.
4. **نشست تلگرام ذخیره و پایدار می‌ماند:**
   فایل `/var/lib/broca/sessions/broca.session` با مجوز `0600` و مالکیت `broca:broca` ایجاد شده باشد و پس از ری‌استارت دوباره استفاده شود.
5. **SQLite مقداردهی اولیه می‌شود:**
   فایل `/var/lib/broca/database/broca.sqlite3` وجود داشته باشد و `--verify-db` خروجی `Database OK` بدهد.
6. **پوشه‌های پایدار قابل نوشتن هستند:**
   کاربر `broca` بتواند در `/var/lib/broca/{database,documents,temporary,sessions,backups,logs}` فایل بسازد (اجرای موفق `--check` و `--backup`).
7. **پنل مدیریت کار می‌کند:**
   با یکی از شناسه‌های `ADMIN_IDS` در چت خصوصی دستور `/admin` را ارسال کنید و منوی مدیریت نمایش داده شود.
8. **بررسی عضویت کانال کار می‌کند:**
   با یک کاربر عادی (عضو و غیرعضو در `@BrocaMed`) دستور `/start` را آزمایش کنید.
9. **آپلود فایل کار می‌کند:**
   از طریق `/admin` یک دسته بسازید و یک فایل آزمایشی PDF آپلود کنید؛ فایل باید در `/var/lib/broca/documents/` ذخیره شود.
10. **دانلود فایل کار می‌کند:**
    با کاربر عادی فایل آپلودشده را از کتابخانه دریافت کنید و ثبت شمارندهٔ دانلود را بررسی کنید.
11. **دیتابیس پس از ری‌استارت حفظ می‌شود:**
    ربات را ری‌استارت کنید و مطمئن شوید کاربران، دسته‌ها و رکورد جزوات پابرجا هستند.
12. **فایل‌های آپلودشده پس از ری‌استارت حفظ می‌شوند:**
    پس از ری‌استارت ربات (و در صورت امکان ریبوت سندباکس)، دریافت همان فایل دوباره بدون خطا انجام شود.
13. **ربات پس از خطا یا کرش خودکار ری‌استارت می‌شود:**
    شناسهٔ فرایند را با `pgrep -f "broca_bot"` پیدا کنید، با `sudo kill -9 <PID>` آن را متوقف کنید و بعد از حدود ۵ تا ۱۰ ثانیه بررسی کنید که ناظر فرایند یک فرایند جدید با PID تازه راه‌اندازی کرده باشد.

---

## ۱۰. عیب‌یابی (Troubleshooting)

- **`System has not been booted with systemd as init system (PID 1)`:**
  در این سندباکس `systemd` به عنوان PID 1 اجرا نشده است؛ از بخش **حالت ب (`supervisor`)** استفاده کنید.
- **`BROCA_DATA_DIR must be outside the Git checkout`:**
  مقدار `BROCA_DATA_DIR` نباید داخل `/opt/broca-lib` باشد. آن را روی `/var/lib/broca` تنظیم کنید.
- **`Another Broca Library instance is already running (bot.lock)`:**
  یک نمونهٔ دیگر از ربات در حال اجرا است. پیش از اجرای دستی، سرویس `systemd` یا `supervisor` را متوقف کنید.
- **`226/NAMESPACE` در لاگ `systemd`:**
  اگر گزینه‌های ایزوله‌سازی اختیاری (`PrivateTmp`, `ProtectSystem`) را در محیط کانتینری فعال کرده‌اید، آن‌ها را در `/etc/systemd/system/broca-bot.service` کامنت بگذارید و `systemctl daemon-reload` را اجرا کنید.
- **خطای دسترسی عضویت کانال برای همهٔ کاربران:**
  مطمئن شوید ربات در کانال `@BrocaMed` به عنوان **ادمین** اضافه شده است.
- **خطای نشست متعلق به ربات دیگر (`stored Telegram session belongs to a different account`):**
  اگر `BOT_TOKEN` را عوض کرده‌اید، فایل قدیمی `/var/lib/broca/sessions/broca.session*` را جابه‌جا یا حذف کنید تا نشست جدید ساخته شود.
