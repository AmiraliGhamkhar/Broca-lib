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
    "🛠 وضعیت کتابخانه بروکا\n\n"
    "نسخه: {version}\n"
    "کانال: @{channel}\n"
    "پوشهٔ داده: {data_dir}\n"
    "منطقهٔ زمانی: {timezone}\n"
    "تعداد مدیران: {admin_count}\n\n"
    "امکانات مدیریت اسناد و کاربران در مرحله‌های بعدی اضافه می‌شود."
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
