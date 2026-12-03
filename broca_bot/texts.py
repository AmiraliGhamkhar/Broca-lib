"""All Persian user-facing strings, centralized (no literals in handlers)."""

# --- Onboarding screens -----------------------------------------------------

JOIN_SCREEN = (
    "📚 به کتابخانه بروکا خوش آمدید.\n\n"
    "برای استفاده از کتابخانه، عضویت در کانال بروکا الزامی است:\n"
    "{channel_url}\n\n"
    "پس از عضویت، دکمهٔ «بررسی عضویت» را بزنید."
)

MEMBERSHIP_UNVERIFIABLE = (
    "⚠️ در حال حاضر امکان بررسی عضویت شما در کانال وجود ندارد.\n"
    "برای دسترسی، باید عضویت شما تأیید شود؛ لطفاً کمی بعد دوباره تلاش کنید.\n\n"
    "اگر عضو کانال نیستید، ابتدا عضو شوید:\n"
    "{channel_url}"
)
MEMBERSHIP_RETRY_HINT = "\n⏳ لطفاً پس از {seconds} ثانیه دوباره تلاش کنید."

STUDENT_QUESTION = (
    "آیا دانشجوی دانشگاه علوم پزشکی اصفهان هستید؟\n\n"
    "پاسخ شما به‌صورت خوداظهاری ثبت می‌شود."
)
STUDENT_YES_BUTTON = "بله، دانشجوی علوم پزشکی اصفهان هستم"
STUDENT_NO_BUTTON = "خیر، دانشجوی علوم پزشکی اصفهان نیستم"

READY_FULL = (
    "✅ بر اساس اعلام شما، دانشجوی دانشگاه علوم پزشکی اصفهان هستید.\n"
    "شما به کل کتابخانه دسترسی دارید.\n\n"
    "برای ورود، از دستور /library استفاده کنید."
)
READY_PUBLIC = (
    "✅ ثبت شد. شما به بخش عمومی کتابخانه (خلاصه‌ها و مرورها) دسترسی دارید.\n\n"
    "برای ورود، از دستور /library استفاده کنید."
)

BANNED = (
    "⛔ دسترسی شما به کتابخانه بروکا مسدود شده است.\n"
    "در صورت نیاز با مدیران تماس بگیرید."
)
BANNED_REASON = "\nدلیل: {reason}"

# --- Library browsing (Phase 4) ---------------------------------------------

LIBRARY_HOME = "📚 کتابخانه بروکا\n\nدسته‌بندی مورد نظر را انتخاب کنید."
LIBRARY_ACCESS_LINE = "\nسطح دسترسی شما: {access}"
LIBRARY_ACCESS_FULL = "کامل (دانشجویی)"
LIBRARY_ACCESS_PUBLIC = "عمومی"
LIBRARY_CATEGORY_HEADER = "📚 {name}"
LIBRARY_CATEGORY_COUNTS = "\n\n📄 {total} فایل — صفحهٔ {page}/{total_pages}"
LIBRARY_EMPTY_CATEGORY = "\n\nاین دسته‌بندی هنوز فایل یا زیردسته‌ای ندارد."
LIBRARY_EMPTY_HOME = "\n\nکتابخانه هنوز دسته‌بندی‌ای ندارد."
LIBRARY_CATEGORY_NOT_FOUND = "این دسته‌بندی یافت نشد یا غیرفعال است."
LIBRARY_DOC_NOT_AVAILABLE = "این فایل در حال حاضر در دسترس نیست."
LIBRARY_ACCESS_DENIED = "شما به این فایل دسترسی ندارید."
LIBRARY_DELIVERY_ERROR = "در ارسال فایل خطایی رخ داد. لطفاً دوباره تلاش کنید."
LIBRARY_DOWNLOAD_CAPTION = "📄 {title}"

# --- Help / admin -----------------------------------------------------------

HELP = (
    "دستورهای کتابخانه بروکا:\n\n"
    "/start — شروع و بررسی دسترسی\n"
    "/help — نمایش این راهنما\n"
    "/membership — بررسی عضویت در کانال\n"
    "/library — ورود به کتابخانه\n"
    "/admin — پنل مدیریت (ویژهٔ مدیران)"
)

ADMIN_ONLY = "⛔ این دستور ویژهٔ مدیران کتابخانه است."
ADMIN_PANEL = (
    "🛠 پنل مدیریت کتابخانه بروکا\n\n"
    "نسخه: {version}\n"
    "کانال: @{channel}\n"
    "پوشهٔ داده: {data_dir}\n"
    "منطقهٔ زمانی: {timezone}\n"
    "تعداد مدیران: {admin_count}"
)

# --- Buttons / callback data ------------------------------------------------

JOIN_CHANNEL_BUTTON = "📢 عضویت در کانال بروکا"
CHECK_MEMBERSHIP_BUTTON = "✅ بررسی عضویت"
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

ADMIN_FILES_BUTTON = "📁 مدیریت فایل‌ها"
ADMIN_ADD_FILE_BUTTON = "➕ افزودن فایل"
ADMIN_LIST_FILES_BUTTON = "📄 فهرست فایل‌ها"
ADMIN_PANEL_BUTTON = "🛠 پنل مدیریت"
ADMIN_FILES_MENU = "📁 مدیریت فایل‌ها\n\nیکی از گزینه‌ها را انتخاب کنید."

UPLOAD_SELECT_CATEGORY = "➕ افزودن فایل\n\nدسته‌بندی فایل را انتخاب کنید."
UPLOAD_NO_CATEGORIES = "هیچ دسته‌بندی فعالی وجود ندارد. ابتدا یک دسته‌بندی بسازید."
UPLOAD_SEND_FILE = (
    "📎 فایل را ارسال کنید.\n\n"
    "فرمت‌های مجاز: PDF، DOC، DOCX، PPT، PPTX، TXT\n"
    "حداکثر حجم: {max_mb} مگابایت"
)
UPLOAD_ENTER_TITLE = "✏️ عنوان فایل را وارد کنید."
UPLOAD_ENTER_DESCRIPTION = (
    "📝 توضیحات فایل را وارد کنید (اختیاری).\n"
    "برای رد کردن، دکمهٔ «رد کردن» را بزنید."
)
UPLOAD_SKIP_BUTTON = "⏭ رد کردن"
UPLOAD_SELECT_MATERIAL = "🗂 نوع محتوا را انتخاب کنید."
UPLOAD_SELECT_ACCESS = "🔒 سطح دسترسی را انتخاب کنید."
UPLOAD_CONFIRM = "✅ تأیید نهایی\n\n{summary}\n\nفایل ذخیره شود؟"
UPLOAD_CONFIRM_BUTTON = "✅ تأیید و ذخیره"
UPLOAD_CANCEL_BUTTON = "❌ لغو"
UPLOAD_SUCCESS = "✅ فایل «{title}» با موفقیت ذخیره شد."
UPLOAD_CANCELLED = "❌ عملیات افزودن فایل لغو شد."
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

DOC_LIST_HEADER = "📄 فهرست فایل‌ها — صفحهٔ {page}/{total_pages} ({total} فایل)"
DOC_LIST_EMPTY = "هنوز فایلی ثبت نشده است."
DOC_DETAIL = (
    "📄 {title}\n\n"
    "دسته‌بندی: {category}\n"
    "نوع محتوا: {material}\n"
    "سطح دسترسی: {access}\n"
    "وضعیت: {status}\n"
    "نام فایل: {file_name}\n"
    "حجم: {size}\n"
    "تعداد دانلود: {downloads}"
)
DOC_STATUS_ACTIVE = "فعال ✅"
DOC_STATUS_INACTIVE = "غیرفعال 🚫"
DOC_NOT_FOUND = "فایل یافت نشد."
DOC_UPDATED = "✅ تغییرات ذخیره شد."
DOC_DELETED = "🗑 فایل برای همیشه حذف شد."
DOC_DELETE_CONFIRM = (
    "⚠️ حذف دائمی\n\n"
    "فایل «{title}» برای همیشه حذف شود؟\n"
    "این عملیات قابل بازگشت نیست."
)
DOC_DELETE_CONFIRM_BUTTON = "🗑 بله، حذف دائمی"

EDIT_TITLE_BUTTON = "✏️ ویرایش عنوان"
EDIT_DESC_BUTTON = "📝 ویرایش توضیحات"
EDIT_CATEGORY_BUTTON = "📁 تغییر دسته‌بندی"
EDIT_TYPE_BUTTON = "🗂 تغییر نوع"
EDIT_ACCESS_BUTTON = "🔒 تغییر دسترسی"
DEACTIVATE_BUTTON = "🚫 غیرفعال‌سازی"
ACTIVATE_BUTTON = "✅ فعال‌سازی"
DELETE_BUTTON = "🗑 حذف دائمی"
DOC_EDIT_TITLE_PROMPT = "✏️ عنوان جدید را وارد کنید."
DOC_EDIT_DESC_PROMPT = "📝 توضیحات جدید را وارد کنید."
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
