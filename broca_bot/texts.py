"""All Persian user-facing strings, centralized (no literals in handlers)."""

import re

PRIVATE_CHAT_ONLY = "لطفاً از ربات در گفت‌وگوی خصوصی استفاده کنید."
REPLY_KEYBOARD_HINT = "برای دسترسی سریع به کتابخانه از دکمهٔ زیر استفاده کنید."
TELEGRAM_FLOOD_WAIT = "تلگرام موقتاً محدود کرده است؛ پس از {seconds} ثانیه دوباره تلاش کنید."

_BARE_AMP_RE = re.compile(r"&(?!amp;|lt;|gt;|quot;)")

# --- Onboarding screens -----------------------------------------------------

JOIN_SCREEN = (
    "📚 به کتابخانه بروکا خوش آمدید.\n\n"
    "برای استفاده از کتابخانه، عضویت در کانال بروکا الزامی است:\n"
    "{channel_url}\n\n"
    "پس از عضویت، دکمهٔ «✅ بررسی دسترسی» را بزنید."
)

MEMBERSHIP_UNVERIFIABLE = (
    "⚠️ در حال حاضر امکان بررسی عضویت شما در کانال وجود ندارد.\n"
    "برای دسترسی، باید عضویت شما تأیید شود؛ لطفاً کمی بعد دوباره تلاش کنید.\n\n"
    "اگر عضو کانال نیستید، ابتدا عضو شوید:\n"
    "{channel_url}"
)
MEMBERSHIP_RETRY_HINT = "\n⏳ لطفاً پس از {seconds} ثانیه دوباره تلاش کنید."

STUDENT_QUESTION = (
    "آیا دانشجوی دانشگاه علوم پزشکی اصفهان هستید؟\n\nپاسخ شما به‌صورت خوداظهاری ثبت می‌شود."
)
STUDENT_YES_BUTTON = "بله، دانشجوی علوم پزشکی اصفهان هستم"
STUDENT_NO_BUTTON = "خیر، دانشجوی علوم پزشکی اصفهان نیستم"

READY_FULL = (
    "✅ بر اساس اعلام شما، دانشجوی دانشگاه علوم پزشکی اصفهان هستید.\n"
    "شما به کل کتابخانه دسترسی دارید.\n\n"
    "برای شروع، دکمهٔ «📚 ورود به کتابخانه» را بزنید."
)
READY_PUBLIC = (
    "✅ ثبت شد. شما به بخش عمومی کتابخانه (خلاصه‌ها و مرورها) دسترسی دارید.\n\n"
    "برای شروع، دکمهٔ «📚 ورود به کتابخانه» را بزنید."
)

BANNED = "⛔ دسترسی شما به کتابخانه بروکا مسدود شده است.\nدر صورت نیاز با مدیران تماس بگیرید."
BANNED_REASON = "\nدلیل: {reason}"
BANNED_AT = "\nتاریخ مسدودی: {date}"
BANNED_ALERT = "⛔ دسترسی شما مسدود شده است."

# --- Library browsing (Phase 4) ---------------------------------------------

LIBRARY_HOME = "📚 کتابخانه بروکا\n\nدسته‌بندی مورد نظر را انتخاب کنید."
LIBRARY_ACCESS_LINE = "\nسطح دسترسی شما: {access}"
LIBRARY_ACCESS_FULL = "کامل (دانشجویی)"
LIBRARY_ACCESS_PUBLIC = "عمومی"
LIBRARY_CATEGORY_HEADER = "📚 {name}"
LIBRARY_CATEGORY_COUNTS = "\n\n📄 {total} فایل — صفحهٔ {page}/{total_pages}"
LIBRARY_SUBCATEGORY_COUNTS = "\n\n🗂 زیردسته‌ها: {total} — صفحهٔ {page}/{total_pages}"
LIBRARY_PAGE_LINE = "\n\n📄 صفحهٔ {page}/{total_pages}"
LIBRARY_EMPTY_CATEGORY = "\n\nاین دسته‌بندی هنوز فایل یا زیردسته‌ای ندارد."
LIBRARY_EMPTY_HOME = "\n\nکتابخانه هنوز دسته‌بندی‌ای ندارد."
LIBRARY_CATEGORY_NOT_FOUND = "این دسته‌بندی یافت نشد یا غیرفعال است."
LIBRARY_DOC_NOT_AVAILABLE = "این فایل در حال حاضر در دسترس نیست."
LIBRARY_ACCESS_DENIED = "شما به این فایل دسترسی ندارید."
LIBRARY_DELIVERY_ERROR = "در ارسال فایل خطایی رخ داد. لطفاً دوباره تلاش کنید."
LIBRARY_DOWNLOAD_CAPTION = "📄 {title}"
LIBRARY_REPEATED_ALERT = "⏳ این فایل همین لحظه ارسال شد. لطفاً کمی بعد دوباره تلاش کنید."

# --- Help / admin -----------------------------------------------------------

# One short guide: the replies below are buttons, so the text stays a pointer
# instead of repeating the whole command list (and never duplicates a menu).
HELP = (
    "📚 راهنمای کتابخانه بروکا\n\n"
    "برای ورود به کتابخانه دکمهٔ «📚 ورود به کتابخانه» را بزنید یا /library را "
    "بفرستید.\n"
    "برای بررسی دوبارهٔ دسترسی، دکمهٔ «✅ بررسی دسترسی» را در پیام‌های کتابخانه "
    "بزنید.\n\n"
    "مدیران: /admin"
)
CHECK_ACCESS_BUTTON = "✅ بررسی دسترسی"
WELCOME_BACK = "📚 کتابخانه بروکا\n\nاز دکمه‌های زیر استفاده کنید."

ADMIN_ONLY = "⛔ این دستور ویژهٔ مدیران کتابخانه است."

# --- Admin panel main menu (Phase 6) ---------------------------------------

ADMIN_PROMPT_ABORTED = "❌ عملیات جاری لغو شد."

ADMIN_PANEL = (
    "🛠 پنل مدیریت کتابخانه بروکا\n"
    "نسخه: {version}\n"
    "کانال: @{channel}\n"
    "تعداد مدیران: {admin_count}\n"
    "داده‌ها: {data_dir}\n"
    "منطقهٔ زمانی: {timezone}\n\n"
    "یکی از بخش‌ها را انتخاب کنید:"
)
ADMIN_USERS_BUTTON = "👤 مدیریت کاربران"
ADMIN_CATEGORIES_BUTTON = "🗂 مدیریت دسته‌بندی‌ها"
ADMIN_DOCUMENTS_BUTTON = "📄 مدیریت جزوات و فایل‌ها"
ADMIN_STATS_BUTTON = "📊 آمار"
ADMIN_AUDIT_BUTTON = "🧾 گزارش اقدامات"
ADMIN_EXIT = "شما از پنل مدیریت خارج شدید. برای بازگشت /admin را بفرستید."
ADMIN_ERROR = "⚠️ خطایی رخ داد. لطفاً دوباره تلاش کنید."
ADMIN_PENDING_EXPIRED = "این مرحله منقضی شده است؛ لطفاً صفحه را باز کنید و دوباره تلاش کنید."
ADMIN_CANCEL_BUTTON = "❌ لغو"
ADMIN_YES_BUTTON = "✅ بله"
ADMIN_NO_BUTTON = "🚫 خیر"
ADMIN_BACK_TO_PANEL = "🔙 بازگشت به پنل مدیریت"

# --- Admin category management ---------------------------------------------

CATEGORY_MENU = "🗂 مدیریت دسته‌بندی‌ها\n\nیکی از گزینه‌ها را انتخاب کنید."
CATEGORY_MENU_SHORT = "🗂 منوی دسته‌بندی‌ها"
CATEGORY_CREATE_BUTTON = "➕ دسته‌بندی جدید"
CATEGORY_BROWSE_BUTTON = "📋 فهرست دسته‌بندی‌ها"
CATEGORY_ADD_ROOT_BUTTON = "➕ ریشهٔ جدید"
CATEGORY_ADD_CHILD_BUTTON = "➕ زیردسته در این دسته"
CATEGORY_LIST_HEADER = "📋 دسته‌بندی‌ها ({total} مورد — {active} فعال، {inactive} غیرفعال)\n"
CATEGORY_LIST_EMPTY = "هنوز هیچ دسته‌بندی‌ای ساخته نشده است."
CATEGORY_LIST_HINT = "\nبرای مشاهده و ویرایش، یک دسته‌بندی را انتخاب کنید:"
CATEGORY_CREATE_NAME_PROMPT = "➕ نام دسته‌بندی جدید را وارد کنید ({max} حرف)."
CATEGORY_CREATE_PARENT_PROMPT = (
    "📍 دسته‌بندی والد را انتخاب کنید یا «ریشه» را برای ساخت دستهٔ اصلی بزنید."
)
CATEGORY_CREATED = "✅ دسته‌بندی «{name}» ساخته شد."
CATEGORY_DETAIL = (
    "🗂 {label}\n"
    "وضعیت: {status}\n"
    "مسیر: {path}\n"
    "والد: {parent}\n"
    "ترتیب نمایش: {sort_order}\n"
    "توضیحات: {description}\n"
    "فایل‌های این دسته: {doc_total} (فعال: {doc_active})\n"
    "زیردسته‌ها: {children}"
)
CATEGORY_ROOT_LABEL = "— (ریشه)"
CATEGORY_NONE_DESCRIPTION = "—"
CATEGORY_STATUS_ACTIVE = "فعال ✅"
CATEGORY_STATUS_INACTIVE = "غیرفعال 🚫"
CATEGORY_RENAME_BUTTON = "✏️ تغییر نام"
CATEGORY_DESCRIPTION_BUTTON = "📝 توضیحات"
CATEGORY_MOVE_BUTTON = "↔️ تغییر والد"
CATEGORY_ORDER_BUTTON = "🔢 ترتیب"
CATEGORY_DELETE_BUTTON = "🗑 حذف دسته"
CATEGORY_RENAME_PROMPT = "✏️ نام جدید دسته‌بندی را وارد کنید."
CATEGORY_DESCRIPTION_PROMPT = "📝 توضیحات جدید را وارد کنید (برای حذف توضیحات، «-» بفرستید)."
CATEGORY_ORDER_PROMPT = "🔢 عدد ترتیب جدید را وارد کنید (۰ تا {max})."
CATEGORY_MOVE_PROMPT = (
    "↔️ والد جدید را انتخاب کنید. جابه‌جایی داخل خودِ این دسته یا زیردسته‌هایش مجاز نیست."
)
CATEGORY_MOVE_ROOT_BUTTON = "🌳 تبدیل به ریشه"
CATEGORY_ACTIVATED = "✅ دسته‌بندی «{name}» فعال شد."
CATEGORY_DEACTIVATED = "🚫 دسته‌بندی «{name}» غیرفعال شد. فایل‌های آن حفظ می‌شوند."
CATEGORY_DEACTIVATE_CONFIRM = (
    "⚠️ غیرفعال‌سازی دسته‌بندی\n\n"
    "«{label}» و زیردسته‌های آن از کتابخانه پنهان می‌شوند.\n"
    "این دسته شامل {doc_total} فایل است؛ هیچ فایلی حذف نمی‌شود.\n\n"
    "غیرفعال‌سازی انجام شود؟"
)
CATEGORY_DELETE_CONFIRM = (
    "⚠️ حذف دائمی دسته‌بندی\n\nدستهٔ «{label}» بدون فایل و زیردسته است. حذف دائمی انجام شود؟"
)
CATEGORY_DELETED = "🗑 دسته‌بندی «{name}» حذف شد."
CATEGORY_DELETE_BLOCKED = (
    "⛔ حذف این دسته‌بندی ممکن نیست.\n"
    "تعداد فایل‌های زیرمجموعه: {doc_total}\n"
    "تعداد زیردسته‌ها: {children}\n\n"
    "برای حفظ اطلاعات، از «غیرفعال‌سازی» استفاده کنید.\n"
    "ابتدا فایل‌ها را جابه‌جا یا حذف کنید و سپس دوباره تلاش کنید."
)

# --- Admin document management ---------------------------------------------

DOCUMENT_MENU = "📄 مدیریت جزوات و فایل‌ها\n\nیکی از گزینه‌ها را انتخاب کنید."
DOCUMENT_ADD_BUTTON = "➕ افزودن فایل"
DOCUMENT_BROWSE_BUTTON = "📋 فهرست فایل‌ها"
DOCUMENT_SEARCH_BUTTON = "🔍 جستجوی عنوان"
DOCUMENT_REVIEW_BUTTON = "♻️ بازگرداندن فایل‌های غیرفعال"
DOCUMENT_SEARCH_PROMPT = "🔍 بخشی از عنوان فایل را بنویسید."
DOCUMENT_SEARCH_EMPTY = "فایلی با این عنوان یافت نشد."
DOCUMENT_SEARCH_HEADER = "🔍 نتایج جستجو برای «{query}» ({total} فایل)"
DOCUMENT_LIST_HEADER = (
    "📄 فایل‌ها — {filter}\n"
    "صفحهٔ {page}/{total_pages} ({total} فایل)\n"
    "🟢 فعال  🚫 غیرفعال  ⚠️ فایل ذخیره‌شده موجود نیست"
)
DOCUMENT_FILTER_BUTTONS = {
    "all": "🗂 همه",
    "active": "🟢 فعال",
    "inactive": "🚫 غیرفعال",
    "missing": "⚠️ بدون فایل",
}
DOCUMENT_REVIEW_HEADER = (
    "♻️ فایل‌های غیرفعال — صفحهٔ {page}/{total_pages} ({total} فایل)\n"
    "برای بازیابی، فایل مورد نظر را انتخاب کنید."
)
DOCUMENT_REVIEW_EMPTY = "✅ هیچ فایل غیرفعالی وجود ندارد؛ همهٔ فایل‌ها در دسترس‌اند."

# --- Buttons / callback data ------------------------------------------------

JOIN_CHANNEL_BUTTON = "📢 عضویت در کانال بروکا"
LIBRARY_BUTTON = "📚 ورود به کتابخانه"
BACK_BUTTON = "🔙 بازگشت"
HOME_BUTTON = "🏠 خانه"
PREV_BUTTON = "◀️ قبلی"
NEXT_BUTTON = "بعدی ▶️"

MEMBERSHIP_CALLBACK_DATA = b"broca:check_membership"
STUDENT_YES_CALLBACK_DATA = b"broca:student_yes"
STUDENT_NO_CALLBACK_DATA = b"broca:student_no"
LIBRARY_CALLBACK_DATA = b"broca:lib:home"
LIBRARY_CALLBACK_PREFIX = b"broca:lib:"
ADMIN_CALLBACK_PREFIX = b"broca:adm:"

# --- Admin file management (Phase 5) ----------------------------------------


UPLOAD_SELECT_CATEGORY = "➕ افزودن فایل\n\nدسته‌بندی فایل را انتخاب کنید."
UPLOAD_NO_CATEGORIES = "هیچ دسته‌بندی فعالی وجود ندارد. ابتدا یک دسته‌بندی بسازید."
UPLOAD_SEND_FILE = (
    "📎 فایل را ارسال کنید.\n\n"
    "فرمت‌های مجاز: PDF، DOC، DOCX، PPT، PPTX، TXT\n"
    "حداکثر حجم: {max_mb} مگابایت"
)
UPLOAD_ENTER_TITLE = "✏️ عنوان فایل را وارد کنید."
UPLOAD_ENTER_DESCRIPTION = (
    "📝 توضیحات فایل را وارد کنید (اختیاری).\nبرای رد کردن، دکمهٔ «رد کردن» را بزنید."
)
UPLOAD_SKIP_BUTTON = "⏭ رد کردن"
UPLOAD_SELECT_MATERIAL = "🗂 نوع محتوا را انتخاب کنید."
UPLOAD_SELECT_ACCESS = "🔒 سطح دسترسی را انتخاب کنید."
UPLOAD_CONFIRM = "✅ تأیید نهایی\n\n{summary}\n\nفایل ذخیره شود؟"
UPLOAD_CONFIRM_BUTTON = "✅ تأیید و ذخیره"
UPLOAD_SUCCESS = "✅ فایل «{title}» با موفقیت ذخیره شد."
UPLOAD_SUMMARY = (
    "عنوان: {title}\n"
    "دسته‌بندی: {category}\n"
    "نوع محتوا: {material}\n"
    "سطح دسترسی: {access}\n"
    "نام فایل: {file_name}\n"
    "حجم: {size}"
)

MATERIAL_TYPE_LABELS = {
    "lecture_notes": "جزوه اصلی",
    "book": "کتاب",
    "summary": "خلاصه",
    "review": "مرورنامه",
    "other": "سایر",
}
ACCESS_LEVEL_LABELS = {
    "public": "عمومی",
    "isfahan_students": "ویژه دانشجویان علوم پزشکی اصفهان",
}

DOC_LIST_EMPTY = "هنوز فایلی ثبت نشده است."
DOC_STATUS_ACTIVE = "فعال ✅"
DOC_STATUS_INACTIVE = "غیرفعال 🚫"

EDIT_TITLE_BUTTON = "✏️ ویرایش عنوان"
EDIT_DESC_BUTTON = "📝 ویرایش توضیحات"
EDIT_CATEGORY_BUTTON = "📁 تغییر دسته‌بندی"
EDIT_TYPE_BUTTON = "🗂 تغییر نوع"
EDIT_ACCESS_BUTTON = "🔒 تغییر دسترسی"
DEACTIVATE_BUTTON = "🚫 غیرفعال‌سازی"
ACTIVATE_BUTTON = "✅ فعال‌سازی"
DELETE_BUTTON = "🗑 حذف دائمی"
DOC_EDIT_CATEGORY_PROMPT = "📁 دسته‌بندی جدید را انتخاب کنید."
DOC_EDIT_TYPE_PROMPT = "🗂 نوع محتوای جدید را انتخاب کنید."
DOC_EDIT_ACCESS_PROMPT = "🔒 سطح دسترسی جدید را انتخاب کنید."

UPLOAD_ERROR_MESSAGES = {
    "missing_name": "نام فایل مشخص نیست.",
    "unsupported_format": (
        "فرمت فایل پشتیبانی نمی‌شود. فرمت‌های مجاز: PDF، DOC، DOCX، PPT، PPTX، TXT."
    ),
    "too_large": "حجم فایل بیش از حد مجاز است (حداکثر {max_mb} مگابایت).",
    "empty_file": "فایل خالی است.",
    "mime_mismatch": "نوع فایل با پسوند آن همخوانی ندارد.",
    "content_mismatch": "محتوای فایل با فرمت اعلام‌شده همخوانی ندارد.",
    "duplicate": "این فایل قبلاً در کتابخانه ذخیره شده است.",
    "invalid_category": "دسته‌بندی نامعتبر است.",
    "invalid_title": "عنوان نمی‌تواند خالی باشد.",
    "title_too_long": "عنوان بیش از حد مجاز طولانی است (حداکثر ۲۰۰ حرف).",
    "description_too_long": "توضیحات بیش از حد مجاز طولانی است (حداکثر ۱۰۰۰ حرف).",
    "invalid_material_type": "نوع محتوای نامعتبر است.",
    "invalid_access_level": "سطح دسترسی نامعتبر است.",
    "no_session": "نشست افزودن فایل معتبر نیست. لطفاً دوباره از «افزودن فایل» شروع کنید.",
    "wrong_step": "این گزینه در مرحلهٔ فعلی معتبر نیست.",
    "not_ready": "اطلاعات فایل کامل نیست.",
    "disk_full": "فضای کافی روی سرور وجود ندارد.",
    "permission_denied": "خطا در ذخیره‌سازی فایل (دسترسی).",
    "io_error": "خطا در ذخیره‌سازی فایل.",
    "no_staging_area": "خطای پیکربندی ذخیره‌سازی.",
    "download_failed": "دریافت فایل از تلگرام ناموفق بود. لطفاً دوباره تلاش کنید.",
    "not_found": "فایل یافت نشد.",
    "no_edit_session": "نشست ویرایش معتبر نیست.",
}

# --- Admin document detail / actions (Phase 6) ------------------------------

ADMIN_DOC_DETAIL = (
    "📄 {title}\n\n"
    "دسته‌بندی: {category}\n"
    "نوع محتوا: {material}\n"
    "سطح دسترسی: {access}\n"
    "وضعیت: {status}\n"
    "تعداد دانلود: {downloads}\n"
    "نام فایل: {file_name}\n"
    "حجم: {size}\n"
    "شناسه: {id}"
)
ADMIN_DOC_FILE_MISSING_WARNING = "\n\n⚠️ فایل ذخیره‌شده روی سرور موجود نیست یا خالی است."
ADMIN_DOC_DELETE_CONFIRM = (
    "⚠️ حذف دائمی فایل\n\n"
    "فایل «{title}» و همهٔ سوابق دانلود آن برای همیشه حذف شوند؟\n"
    "این عملیات قابل بازگشت نیست. اگر فقط می‌خواهید پنهان شود، از غیرفعال‌سازی استفاده کنید."
)
ADMIN_DOC_DELETE_YES = "🗑 بله، حذف دائمی"
ADMIN_DOC_DELETED = "🗑 فایل «{title}» برای همیشه حذف شد."
ADMIN_DOC_DEACTIVATED = "🚫 فایل «{title}» غیرفعال شد و از کتابخانه پنهان می‌شود."
ADMIN_DOC_RESTORED = "✅ فایل «{title}» دوباره فعال شد."
ADMIN_DOC_EDIT_PROMPT = {
    "title": "✏️ عنوان جدید را وارد کنید (حداکثر ۲۰۰ حرف).",
    "description": "📝 توضیحات جدید را وارد کنید (حداکثر ۱۰۰۰ حرف).",
}

# --- Admin user management --------------------------------------------------

USER_MENU = "👤 مدیریت کاربران\n\nیکی از گزینه‌ها را انتخاب کنید."
USER_SEARCH_BUTTON = "🔎 جستجوی کاربر"
USER_RECENT_BUTTON = "🕒 کاربران اخیر"
USER_BANNED_BUTTON = "🚫 کاربران مسدود"
USER_STUDENTS_BUTTON = "🎓 دانشجویان"
USER_SEARCH_PROMPT = "🔎 شناسهٔ عددی تلگرام یا نام کاربری را بفرستید.\nنمونه: 6094930586 یا @ali"
USER_NOT_FOUND = "کاربری با این شناسه یا نام کاربری یافت نشد."
USER_PAGE_HEADER = "👥 کاربران — {filter}\nصفحهٔ {page}/{total_pages} ({total} کاربر)"
USER_PAGE_EMPTY = "کاربری در این بخش وجود ندارد."
USER_DETAIL = (
    "👤 پروفایل کاربر\n\n"
    "شناسهٔ تلگرام: {telegram_id}\n"
    "نام کاربری: {username}\n"
    "نام: {name}\n"
    "وضعیت دانشجویی (خوداظهاری): {student}\n"
    "وضعیت مسدودی: {banned}\n"
    "تاریخ ثبت‌نام: {created_at}\n"
    "آخرین فعالیت: {last_seen}\n"
    "تعداد دانلود: {downloads}\n"
    "یادداشت مدیر: {note}"
)
USER_BANNED_SINCE = " — از {date}"
USER_STUDENT_YES = "دانشجوی علوم پزشکی اصفهان (خوداظهاری) ✅"
USER_STUDENT_NO = "دانشجوی علوم پزشکی اصفهان نیست (خوداظهاری)"
USER_STUDENT_UNKNOWN = "اعلام نشده ❔"
USER_BANNED_YES = "مسدود 🚫{reason}"
USER_BANNED_NO = "آزاد ✅"
USER_BAN_REASON_LINE = " — دلیل: {reason}"
USER_NEVER = "—"
USER_OVERRIDE_BUTTON = "✏️ تغییر وضعیت دانشجویی"
USER_BAN_BUTTON = "🚫 مسدودسازی"
USER_UNBAN_BUTTON = "✅ رفع مسدودی"
USER_NOTE_BUTTON = "📝 یادداشت مدیر"
USER_OVERRIDE_PROMPT = (
    "✏️ وضعیت دانشجویی «{name}» به‌صورت دستی تعیین شود؟\n"
    "این وضعیت خوداظهاری است و فقط توسط مدیر بازنویسی می‌شود."
)
USER_OVERRIDE_YES = "🎓 دانشجو"
USER_OVERRIDE_NO = "🚫 غیردانشجو"
USER_OVERRIDE_RESET = "❔ بازنشانی به «اعلام نشده»"
USER_OVERRIDE_SAVED = "✅ وضعیت دانشجویی «{name}» به‌روزرسانی شد."
USER_BAN_PROMPT = "🚫 مسدودسازی «{name}»\nبرای ثبت، دلیل مسدودی را بفرستید یا «بدون دلیل» را بزنید."
USER_BAN_NO_REASON_BUTTON = "بدون دلیل"
USER_BAN_CONFIRM = "🚫 کاربر «{name}» مسدود شود؟"
USER_BAN_DONE = "🚫 کاربر «{name}» مسدود شد."
USER_UNBAN_CONFIRM = "✅ مسدودی کاربر «{name}» برداشته شود؟"
USER_UNBAN_DONE = "✅ مسدودی کاربر «{name}» برداشته شد."
USER_NOTE_PROMPT = (
    "📝 یادداشت جدید برای «{name}» را بفرستید (حداکثر ۵۰۰ حرف).\nبرای حذف یادداشت، «-» بفرستید."
)
USER_NOTE_SAVED = "✅ یادداشت کاربر ذخیره شد."
USER_NOTE_CLEARED = "🗑 یادداشت کاربر حذف شد."

# --- Admin statistics -------------------------------------------------------

STATS_HEADER = "📊 آمار کتابخانه بروکا"
STATS_SECTION_USERS = (
    "👥 کاربران: {total}\n"
    "  • دانشجو (خوداظهاری): {students}\n"
    "  • سایر: {others}\n"
    "  • بدون پاسخ: {unknown}\n"
    "  • مسدود: {banned}\n"
    "  • فعال امروز (۲۴ ساعت): {active_day}\n"
    "  • فعال این هفته: {active_week}\n"
    "  • فعال این ماه: {active_month}"
)
STATS_SECTION_DOCUMENTS = (
    "📄 فایل‌ها: {total}\n"
    "  • فعال: {active} / غیرفعال: {inactive}\n"
    "  • عمومی: {public} / ویژه دانشجویان: {restricted}\n"
    "  • حجم کل: {size}"
)
STATS_SECTION_CATEGORIES = (
    "🗂 دسته‌بندی‌ها: {total} (فعال: {active}، غیرفعال: {inactive})\n  • بیشترین عمق: {depth} سطح"
)
STATS_SECTION_DOWNLOADS = (
    "⬇️ دانلودها: {total}\n  • ۲۴ ساعت: {day} / ۷ روز: {week} / ۳۰ روز: {month}"
)
STATS_SECTION_BY_CATEGORY = "🗂 فایل‌های فعال به تفکیک دسته ({total} فایل):\n\n{items}"
STATS_BY_CATEGORY_ITEM = "  • {name}: {count}"
STATS_BY_CATEGORY_EMPTY = "  — دسته‌بندی‌ای وجود ندارد."
STATS_SECTION_TOP = "🏆 پربازدیدترین فایل‌ها:\n{items}"
STATS_TOP_ITEM = "  {index}. {title} — {downloads} دانلود"
STATS_TOP_EMPTY = "  — هنوز دانلودی ثبت نشده است."
STATS_SECTION_STORAGE = (
    "💾 ذخیره‌سازی\n"
    "  • مسیر: {path}\n"
    "  • فایل‌های روی دیسک: {files} ({files_size})\n"
    "  • پایگاه داده: {database}"
)
STATS_SECTION_AUDIT = "🧾 رکوردهای گزارش اقدامات: {count}"
STATS_SECTION_WEEK = "📈 دانلودهای ۷ روز اخیر:\n{items}"
STATS_WEEK_ITEM = "  • {day}: {count}"
STATS_REFRESH_BUTTON = "🔄 به‌روزرسانی"
STATS_ACTIVITY_BUTTON = "🕒 فعالیت‌های اخیر"
STATS_BY_CATEGORY_BUTTON = "🗂 فایل‌ها به تفکیک دسته"

# --- Admin activity feed (Phase 7) ------------------------------------------

ACTIVITY_HEADER = "🕒 فعالیت‌های اخیر کتابخانه — صفحهٔ {page}"
ACTIVITY_PAGE_SIZE = 6
ACTIVITY_SECTION_REGISTRATIONS = "👥 آخرین ثبت‌نام‌ها:\n{items}"
ACTIVITY_SECTION_DOWNLOADS = "⬇️ آخرین دانلودها:\n{items}"
ACTIVITY_SECTION_ACTIONS = "🧾 آخرین اقدامات مدیران:\n{items}"
ACTIVITY_EMPTY = "  — چیزی برای نمایش نیست."
ACTIVITY_REGISTRATION_ITEM = "  • {name} — {date}"
ACTIVITY_DOWNLOAD_ITEM = "  • {user} ← {title} ({date})"
ACTIVITY_ACTION_ITEM = "  • {admin} — {action} ({date})"
ACTIVITY_UNKNOWN_USER = "کاربر {telegram_id}"

# --- Admin audit ------------------------------------------------------------

AUDIT_HEADER = "🧾 گزارش اقدامات مدیران — صفحهٔ {page}/{total_pages} ({total} رکورد)"
AUDIT_EMPTY = "هنوز هیچ اقدام مدیریتی ثبت نشده است."

# --- Admin error messages (code -> Persian text) -----------------------------

ADMIN_ERROR_VALUES = {
    "name_max": 80,
    "desc_max": 300,
    "max_order": 999999,
    "title_max": 200,
    "description_max": 1000,
    "note_max": 500,
    "reason_max": 200,
}

ADMIN_ERROR_MESSAGES = {
    "not_authorized": "⛔ شما مجاز به انجام این عملیات نیستید.",
    "error": ADMIN_ERROR,
    # categories
    "cat_not_found": "این دسته‌بندی یافت نشد.",
    "cat_invalid_name": "نام دسته‌بندی نمی‌تواند خالی باشد.",
    "cat_name_too_long": "نام دسته‌بندی بیش از حد مجاز طولانی است (حداکثر {name_max} حرف).",
    "cat_description_too_long": (
        "توضیحات دسته‌بندی بیش از حد مجاز طولانی است (حداکثر {desc_max} حرف)."
    ),
    "cat_duplicate_name": "دسته‌بندی هم‌نامی در این سطح وجود دارد.",
    "cat_invalid_parent": "دستهٔ والد نامعتبر است یا غیرفعال شده است.",
    "cat_too_deep": "عمق دسته‌بندی بیش از حد مجاز است.",
    "cat_cycle": "این جابه‌جایی چرخه ایجاد می‌کند و مجاز نیست.",
    "cat_invalid_order": "عدد ترتیب باید بین ۰ تا {max_order} باشد.",
    # Rendered with live counts by the handler; this fallback is used only when
    # no counts are available.
    "cat_not_empty_documents": (
        "⛔ حذف این دسته‌بندی ممکن نیست؛ فایل یا زیردسته دارد. از «غیرفعال‌سازی» استفاده کنید."
    ),
    "cat_not_empty_children": (
        "⛔ حذف این دسته‌بندی ممکن نیست؛ فایل یا زیردسته دارد. از «غیرفعال‌سازی» استفاده کنید."
    ),
    "cat_conflict": "ذخیرهٔ دسته‌بندی ممکن نشد؛ دوباره تلاش کنید.",
    "cat_parent_inactive": "ابتدا دستهٔ والد را فعال کنید.",
    # documents
    "not_found": "فایل یافت نشد.",
    "invalid_category": "دسته‌بندی نامعتبر است.",
    "invalid_material_type": "نوع محتوای نامعتبر است.",
    "invalid_access_level": "سطح دسترسی نامعتبر است.",
    "invalid_title": "عنوان نمی‌تواند خالی باشد.",
    "title_too_long": "عنوان بیش از حد مجاز طولانی است (حداکثر {title_max} حرف).",
    "description_too_long": "توضیحات بیش از حد مجاز طولانی است (حداکثر {description_max} حرف).",
    "no_edit_session": "اطلاعات این مرحله منقضی شده است. لطفاً دوباره از پنل شروع کنید.",
    # users
    "user_not_found": USER_NOT_FOUND,
    "reason_too_long": "دلیل مسدودی بیش از حد مجاز طولانی است (حداکثر {reason_max} حرف).",
    "note_too_long": "یادداشت بیش از حد مجاز طولانی است (حداکثر {note_max} حرف).",
    "note_cleared": USER_NOTE_CLEARED,
    "invalid_username": "نام کاربری نامعتبر است.",
    "invalid_query": "شناسه یا نام کاربری نامعتبر است.",
}


def _plain_text(text: str) -> str:
    """Escape ``&``, ``<`` and ``>`` for Telegram's HTML parser.

    Messages are sent with ``parse_mode="html"`` (see
    :mod:`broca_bot.handlers.rendering`), so any ``<``, ``>`` or ``&`` — including
    category names, document titles, descriptions, notes and usernames echoed
    back from the database — must be escaped or Telegram drops the content (or
    rejects the message). ``@usernames`` are left intact: they are plain text to
    the HTML parser and are exactly what an operator needs to recognise a user.
    """
    if not text:
        return text
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


USER_SEARCH_RESULTS = "🔎 نتایج جستجو برای «{query}» — صفحهٔ {page}/{total_pages} ({total} کاربر)"
USER_SEARCH_EMPTY = "کاربری با «{query}» یافت نشد."
USER_SEARCH_AGAIN_BUTTON = "🔎 جستجوی دیگر"

USER_FILTER_LABELS = {
    "recent": "🕒 کاربران اخیر",
    "banned": "🚫 کاربران مسدود",
    "students": "🎓 دانشجویان",
    "search": "🔎 نتایج جستجو",
}


def escaped(text: str) -> str:
    """Idempotent HTML escaping for outbound messages.

    Calling this twice must not double-escape: bare ``&`` (not starting an
    existing ``&amp;``, ``&lt;``, ``&gt;`` or ``&quot;`` entity) is escaped
    without sentinel placeholders, followed by ``<`` and ``>``. This makes it
    safe for the single send path to escape every message, whether or not a
    caller already escaped its own interpolated values.
    """
    if not text:
        return text
    return _BARE_AMP_RE.sub("&amp;", text).replace("<", "&lt;").replace(">", "&gt;")
