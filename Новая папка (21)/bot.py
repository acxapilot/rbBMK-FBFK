"""Магазин: аккаунты по странам, звёзды, Premium, GRAM, накрутка, NFT, профиль, рефералы, промокоды, рассылка."""

import asyncio
import html
import json
import logging
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, User

# ===================== НАСТРОЙКИ =====================
BOT_TOKEN = "8892460957:AAF5RmVzAc5R5F7SYGGUcMvv3wJYTVL0YsA"
ADMIN_ID = 6358456805
ADMIN_USERNAME = "acxa_1"
SHOP_NAME = "Accounts Shop"
CURRENCY = "₽"
DB_PATH = "shop.db"
# =====================================================

TZ = timezone(timedelta(hours=4))
PAGE = 5
STAR_MIN, STAR_MAX = 50, 100000
router = Router()
log = logging.getLogger("shop")
LOCK = asyncio.Lock()
DB = sqlite3.connect(DB_PATH, check_same_thread=False)
DB.row_factory = sqlite3.Row
BOT = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))

COUNTRIES = ["Россия", "США", "Германия", "Япония", "Армения", "Украина", "Бангладеш", "Грузия"]
KIND_TITLES = {
    "account": "📱 Аккаунты", "stars": "⭐ Звёзды", "premium": "👑 Premium",
    "gram": "💳 GRAM-карточка", "boost": "🚀 Накрутка",
}
ITEM_TABLE = {"account": "accounts"}
COLORS = [("🔵 Синий", "primary"), ("🟢 Зелёный", "success"), ("🔴 Красный", "danger"), ("⚪ Обычный", "none")]
PAID_SQL = "('paid','processing','finishing','completed')"
TIERS = [(0, "🌱 Новичок"), (5000, "🥈 Постоянный"), (20000, "🥇 VIP")]
CFG = {
    "star_rate": 1.5,
    "star_presets": [50, 100, 150, 200, 250, 300, 500, 750, 1000],
    "prem_3": 1000, "prem_6": 1800, "prem_12": 3200,
    "gram_price": 500,
    "ref_percent": 10,
}
CFG_TITLES = {
    "star_rate": "⭐ Курс звезды (₽ за 1 ⭐)", "star_presets": "🔢 Варианты количества звёзд",
    "prem_3": "👑 Premium 3 мес.", "prem_6": "👑 Premium 6 мес.", "prem_12": "👑 Premium 12 мес.",
    "gram_price": "💳 Цена GRAM-карточки", "ref_percent": "🎁 Реферальный процент",
}


class AdminS(StatesGroup):
    wait = State()


class AccS(StatesGroup):
    number = State()
    country = State()
    price = State()


class BoostAdminS(StatesGroup):
    svc = State()
    it_name = State()
    it_price = State()
    it_min = State()
    it_max = State()


class ChannelS(StatesGroup):
    add = State()


class StarS(StatesGroup):
    custom = State()


class RecipS(StatesGroup):
    target = State()


class BoostS(StatesGroup):
    qty = State()
    link = State()


class UserS(StatesGroup):
    promo = State()
    receipt = State()


SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY, username TEXT, name TEXT, reg TEXT NOT NULL, referrer INTEGER);
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, country TEXT NOT NULL, price REAL NOT NULL,
    descr TEXT NOT NULL DEFAULT '', media TEXT, status TEXT NOT NULL DEFAULT 'available',
    order_id INTEGER, number TEXT, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS promos (
    code TEXT PRIMARY KEY, percent INTEGER NOT NULL, max_uses INTEGER NOT NULL,
    used INTEGER NOT NULL DEFAULT 0, expires TEXT, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS promo_uses (uid INTEGER, code TEXT, PRIMARY KEY (uid, code));
CREATE TABLE IF NOT EXISTS user_promo (uid INTEGER PRIMARY KEY, code TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER NOT NULL, cat TEXT NOT NULL,
    pid INTEGER, title TEXT NOT NULL, price REAL NOT NULL, promo TEXT,
    target TEXT NOT NULL, status TEXT NOT NULL, receipt TEXT,
    created TEXT NOT NULL, updated TEXT NOT NULL,
    meta TEXT NOT NULL DEFAULT '', ref_bonus REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS boost_services (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS boost_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT, service_id INTEGER NOT NULL, name TEXT NOT NULL,
    per1000 REAL NOT NULL, min_qty INTEGER NOT NULL, max_qty INTEGER NOT NULL,
    descr TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 1);
"""

# ---------- тексты экранов (HTML: <b>, <i>, <blockquote>, <code>, премиум-эмодзи) ----------

SCREENS = {
    "welcome": "✨ <b>Добро пожаловать в {shop}!</b> ✨\n\n"
               "<blockquote>Аккаунты по странам, звёзды Telegram, Premium, GRAM-карточки и накрутка — всё в одном месте.</blockquote>\n\n"
               "👇 <b>Выберите раздел:</b>",
    "accounts": "📱 <b>Аккаунты по странам</b>\n\n"
                "<blockquote>Нажмите страну — аккаунт подберём автоматически и сразу выставим счёт.</blockquote>",
    "acc_number": "✅ <b>Оплата подтверждена!</b>\n\n🧾 Заказ: <b>#{id}</b>\n📦 Тип: <b>{type}</b>\n"
                  "🌍 Страна: <b>{country}</b>\n📞 Номер: <code>{number}</code>\n💰 Сумма: <b>{price}</b>\n\n"
                  "<blockquote>Нажмите <b>«📩 Получить код»</b> — администратор пришлёт код в чате.</blockquote>",
    "acc_done": "🎉 <b>Заказ #{id} выполнен!</b>\n\n<blockquote>Спасибо за покупку! Будем рады видеть вас снова 🙏</blockquote>",
    "stars": "⭐ <b>Звёзды Telegram</b>\n\n💎 Курс: <b>{rate}</b> за одну звезду.\n"
             "<blockquote>Выберите количество или введите своё.</blockquote>",
    "stars_custom": "✏️ <b>Своё количество звёзд</b>\n\nВведите число от <b>{min}</b> до <b>{max}</b>.",
    "premium": "👑 <b>Telegram Premium</b>\n\n<blockquote>Выберите срок подписки.</blockquote>",
    "gram": "💳 <b>Активация GRAM-карточки</b>\n\n💰 Цена: <b>{price}</b>\n"
            "<blockquote>Кому активировать карточку?</blockquote>",
    "who": "🎯 <b>{what}</b>\n\n<blockquote>Кому выдать?</blockquote>",
    "recipient": "👤 <b>Укажите получателя</b>\n\nОтправьте <b>@username</b> одним сообщением.",
    "boost": "🚀 <b>Накрутка</b>\n\n<blockquote>Выберите сервис, затем услугу.</blockquote>",
    "boost_items": "🚀 <b>{service}</b>\n\n👇 Выберите услугу:",
    "boost_item": "🚀 <b>{name}</b>\n\n{descr}\n\n💰 Цена за <b>1000</b>: <b>{per}</b>\n"
                  "📊 Количество: от <b>{min}</b> до <b>{max}</b>",
    "boost_qty": "🔢 <b>Количество</b>\n\nВведите число от <b>{min}</b> до <b>{max}</b>.",
    "boost_link": "🔗 <b>Ссылка</b>\n\nПришлите ссылку на пост, канал или профиль одним сообщением.",
    "nft": "💎 <b>Покупаем NFT</b>\n\n<blockquote>Даём цену <b>ниже флора на 10–20%</b>. "
           "Хотите продать — пишите администратору.</blockquote>",
    "profile": "👤 <b>Ваш профиль</b>\n\n🆔 ID: <code>{id}</code>\n🔖 Username: {username}\n"
               "🏅 Уровень: <b>{tier}</b>\n💸 Выкуплено на: <b>{spent}</b>\n🛒 Покупок: <b>{count}</b>\n\n"
               "<blockquote>🎁 <b>Рефералы</b>\n👥 Приглашено: <b>{invited}</b>\n💰 Заработано: <b>{earned}</b>\n"
               "🔗 Ваша ссылка:\n<code>{reflink}</code></blockquote>\n\n📜 <b>История заказов:</b>\n{history}",
    "promo": "🎟 <b>Промокод</b>\n\nОтправьте код одним сообщением.",
    "pay": "💳 <b>Заказ #{id}</b>\n\n🏷 {title}\n💰 К оплате: <b>{price}</b>\n\n📋 <b>Реквизиты:</b>\n{details}\n\n"
           "<blockquote>После оплаты нажмите <b>«✅ Я оплатил»</b> и отправьте чек.</blockquote>",
    "receipt": "🧾 <b>Отправьте чек</b>\n\n<blockquote>Фото или файл, одним сообщением.</blockquote>",
    "sent": "✅ <b>Чек получен!</b>\n\n🧾 Заказ <b>#{id}</b> отправлен на проверку.\n"
            "<blockquote>⏳ Ожидайте подтверждения. Вопросы — @{admin}</blockquote>",
    "paid": "✅ <b>Оплата принята!</b>\n\n🧾 Заказ <b>#{id}</b> в работе.",
    "done": "🎉 <b>Заказ #{id} выполнен!</b>\n\n🛍 {title}\n\n<blockquote>Спасибо за покупку! 🙏</blockquote>",
    "rejected": "⚠️ <b>Чек #{id} не принят.</b>\n\n<blockquote>Пришлите верный чек или напишите @{admin}.</blockquote>",
    "cancelled": "❌ <b>Заказ #{id} отменён.</b>",
    "subscribe": "📢 <b>Подпишитесь на каналы</b>\n\n{items}\n\n"
                 "<blockquote>После подписки нажмите <b>«✅ Я подписался»</b>.</blockquote>",
}
TEXT_GROUPS = [
    ("Магазин", ["welcome", "accounts", "stars", "stars_custom", "premium", "gram", "who", "recipient",
                 "boost", "boost_items", "boost_item", "boost_qty", "boost_link", "nft", "profile",
                 "promo", "subscribe"]),
    ("Заказы", ["pay", "receipt", "sent", "paid", "done", "rejected", "cancelled", "acc_number", "acc_done"]),
]
SCREEN_TITLES = {
    "welcome": "Приветствие", "accounts": "Аккаунты (страны)", "acc_number": "После оплаты аккаунта",
    "acc_done": "Аккаунт выдан", "stars": "Звёзды", "stars_custom": "Звёзды: своё количество",
    "premium": "Premium", "gram": "GRAM-карточка", "who": "Выбор получателя", "recipient": "Ввод получателя",
    "boost": "Накрутка: сервисы", "boost_items": "Накрутка: услуги", "boost_item": "Накрутка: карточка",
    "boost_qty": "Накрутка: количество", "boost_link": "Накрутка: ссылка", "nft": "NFT",
    "profile": "Профиль", "promo": "Промокод", "pay": "Оплата", "receipt": "Запрос чека",
    "sent": "Чек получен", "paid": "Оплата принята", "done": "Заказ выполнен",
    "rejected": "Чек не принят", "cancelled": "Заказ отменён", "subscribe": "Обязательная подписка",
}

# ---------- все кнопки: текст по умолчанию (меняется в админке) ----------

BTN_DEFAULTS = {
    "accounts": "📱 Купить аккаунты", "stars": "⭐ Звёзды", "premium": "👑 Premium",
    "gram": "💳 Активация GRAM", "boost": "🚀 Накрутка", "nft": "💎 NFT", "profile": "👤 Профиль",
    "promo": "🎟 Промокод", "adm_open": "🛠 Админ-панель",
    "back_countries": "🌍 К странам", "back_menu": "⬅️ В меню", "back": "⬅️ Назад",
    "star_q": "⭐ {qty} · {price}", "star_custom": "✏️ Своё количество",
    "prem_m": "👑 {months} мес. · {price}",
    "who_self": "🙋 Купить себе", "who_other": "👤 Другому",
    "boost_svc": "🚀 {name}", "boost_item_btn": "{name} · {price}/1000",
    "buy": "🛒 Оформить", "paid": "✅ Я оплатил", "cancel_order": "❌ Отменить",
    "get_code": "📩 Получить код", "rules": "📜 Правила входа", "promo_again": "🎟 Ввести другой",
    "nft_sell": "💰 Продать свой NFT", "check_sub": "✅ Я подписался", "channel_btn": "📢 {title}",
    "adm_texts": "📝 Тексты и медиа", "adm_btns": "🎛 Кнопки и цвета", "adm_layout": "🏠 Раскладка меню",
    "adm_countries": "🌍 Кнопки стран", "adm_acc": "📱 Аккаунты", "adm_boost": "🚀 Накрутка",
    "adm_prices": "💰 Цены и курсы", "adm_promo": "🎟 Промокоды", "adm_sub": "📢 Подписка",
    "adm_settings": "⚙️ Настройки", "adm_orders": "🧾 Заказы", "adm_stats": "📊 Статистика",
    "adm_broadcast": "📣 Рассылка", "adm_back_shop": "⬅️ В магазин", "adm_back": "⬅️ Назад",
    "adm_cancel": "❌ Отмена", "adm_add": "➕ Добавить", "adm_del": "🗑 Удалить",
    "adm_t_text": "✏️ Текст", "adm_t_media": "🖼 Медиа", "adm_t_clear": "🗑 Убрать медиа",
    "adm_t_prev": "👁 Предпросмотр", "adm_k_text": "✏️ Текст", "adm_k_color": "🎨 Цвет",
    "adm_k_reset": "🔄 Сбросить", "adm_ok": "✅ Подтвердить оплату", "adm_no": "❌ Не принять",
    "adm_receipt": "📄 Показать чек", "adm_fin": "✅ Код выдан, завершить",
    "adm_out": "🚪 Выход подтверждён", "adm_done": "✅ Выполнено", "adm_cancel_order": "❌ Отменить",
    "set_pay": "💳 Реквизиты для оплаты", "set_gram": "💎 Кошелёк GRAM",
    "set_contact": "👨‍💼 Контакт для «Получить код»", "set_rules": "📜 Ссылка «Правила входа»",
    "set_acct": "🏷 Тип аккаунта",
}
for _i in range(len(COUNTRIES)):
    BTN_DEFAULTS[f"ctry_{_i}"] = "🌍 {name} · {price}"

BTN_GROUPS = [
    ("🏠 Главное меню", ["accounts", "stars", "premium", "gram", "boost", "nft", "profile", "promo", "adm_open"]),
    ("🌍 Страны", [f"ctry_{i}" for i in range(len(COUNTRIES))] + ["back_countries"]),
    ("⭐ Звёзды и Premium", ["star_q", "star_custom", "prem_m", "who_self", "who_other"]),
    ("🧾 Оплата и заказы", ["buy", "paid", "cancel_order", "get_code", "rules", "promo_again"]),
    ("🚀 Накрутка и прочее", ["boost_svc", "boost_item_btn", "nft_sell", "check_sub", "channel_btn"]),
    ("🧭 Навигация", ["back_menu", "back"]),
    ("🛠 Админ: главное", ["adm_texts", "adm_btns", "adm_layout", "adm_countries", "adm_acc", "adm_boost",
                          "adm_prices", "adm_promo", "adm_sub", "adm_settings", "adm_orders", "adm_stats",
                          "adm_broadcast", "adm_back_shop", "adm_back", "adm_cancel", "adm_add", "adm_del"]),
    ("🛠 Админ: тексты и заказы", ["adm_t_text", "adm_t_media", "adm_t_clear", "adm_t_prev", "adm_k_text",
                                  "adm_k_color", "adm_k_reset", "adm_ok", "adm_no", "adm_receipt", "adm_fin",
                                  "adm_out", "adm_done", "adm_cancel_order"]),
    ("🛠 Админ: настройки", ["set_pay", "set_gram", "set_contact", "set_rules", "set_acct"]),
]
MENU_KEYS = ("accounts", "stars", "premium", "gram", "boost", "nft", "profile", "promo")
DEFAULT_LAYOUT = [["accounts"], ["stars", "premium"], ["gram"], ["boost", "nft"], ["profile", "promo"]]
SETTINGS = {
    "pay_details": "Реквизиты уточните у администратора.",
    "gram_wallet": "Адрес GRAM-кошелька уточните у администратора.",
    "support_user": ADMIN_USERNAME,
    "rules_url": "",
    "acc_type": "обычный аккаунт",
}
STATUS = {
    "pending": "Ожидает оплаты", "awaiting": "Ожидает подтверждения", "paid": "Оплачен",
    "processing": "В работе", "finishing": "Завершение", "completed": "Выполнен", "cancelled": "Отменён",
}
FILL_DEFAULTS = {
    "shop": SHOP_NAME, "admin": ADMIN_USERNAME, "price": "—", "id": "0000", "title": "",
    "target": "", "details": "", "count": "0", "history": "—", "username": "", "name": "",
    "items": "", "descr": "", "number": "", "country": "", "type": "", "what": "", "rate": "",
    "service": "", "per": "", "min": "", "max": "", "tier": "", "spent": "0 ₽", "invited": "0",
    "earned": "0 ₽", "reflink": "", "text": "",
}


# ---------- утилиты ----------

class ShopError(Exception):
    pass


def now() -> datetime:
    return datetime.now(TZ)


def now_iso() -> str:
    return now().isoformat(timespec="seconds")


def e(value) -> str:
    return html.escape(str(value))


def fill(text: str, **kw) -> str:
    values = {**FILL_DEFAULTS, **kw}
    for k, v in values.items():
        text = text.replace("{" + k + "}", str(v))
    return text


def money(value) -> str:
    s = f"{float(value):,.2f}".replace(",", " ")
    return (s[:-3] if s.endswith(".00") else s) + f" {CURRENCY}"


def fmt_dt(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone(TZ).strftime("%d.%m.%Y %H:%M")


def cut16(s: str, off: int, ln: int) -> str:
    b = s.encode("utf-16-le")
    return (b[: off * 2] + b[(off + ln) * 2 :]).decode("utf-16-le")


def strip_custom(m: Message) -> tuple[str, str | None]:
    """Текст без премиум-эмодзи и id первого премиум-эмодзи (для кнопок)."""
    ents = sorted((x for x in (m.entities or []) if x.type == "custom_emoji"), key=lambda x: x.offset)
    icon = ents[0].custom_emoji_id if ents else None
    text = m.text or ""
    for x in reversed(ents):
        text = cut16(text, x.offset, x.length)
    return text.strip(), icon


def media_of(m: Message) -> dict | None:
    if m.photo:
        return {"type": "photo", "file_id": m.photo[-1].file_id}
    for t in ("video", "animation", "document", "audio", "voice", "video_note", "sticker"):
        obj = getattr(m, t)
        if obj:
            return {"type": t, "file_id": obj.file_id}
    return None


def make_btn(text: str, cb: str | None = None, url: str | None = None,
             icon: str | None = None, style: str | None = None) -> InlineKeyboardButton:
    kw = {"text": text, "callback_data": cb, "url": url, "icon_custom_emoji_id": icon}
    if style:
        kw["style"] = style  # цвет кнопки (Bot API 9.4, нужна свежая версия aiogram)
    return InlineKeyboardButton(**kw)


def kb(*rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[list(r) for r in rows if r])


def ab(text: str, cb: str) -> InlineKeyboardButton:
    return make_btn(text, cb=cb)


async def get_btn(key: str) -> dict:
    x = await kget(f"btn:{key}", {})
    return {"text": x.get("text", ""), "icon": x.get("icon"), "style": x.get("style")}


async def bt(key: str, cb: str | None = None, url: str | None = None, **fmt) -> InlineKeyboardButton:
    """Редактируемая кнопка: текст, эмодзи и цвет из настроек. fmt подставляет {переменные}."""
    x = await get_btn(key)
    text = x["text"] or BTN_DEFAULTS.get(key, key)
    for k, v in fmt.items():
        text = text.replace("{" + k + "}", str(v))
    return make_btn(text, cb=cb, url=url, icon=x["icon"], style=x["style"])


async def cancel_kb(cb: str = "adm:menu") -> InlineKeyboardMarkup:
    return kb([await bt("adm_cancel", cb=cb)])


async def kb_back_menu() -> InlineKeyboardMarkup:
    return kb([await bt("back_menu", cb="m:menu")])


async def kb_back(cb: str) -> InlineKeyboardMarkup:
    return kb([await bt("back", cb=cb)], [await bt("back_menu", cb="m:menu")])


async def contact_user() -> str:
    return str(await sget("support_user")).strip().lstrip("@")


async def contact_url() -> str:
    return f"https://t.me/{await contact_user()}"


async def contact_link(number: str) -> str:
    text = f"Здравствуйте, скажите пожалуйста код для {number}"
    return f"https://t.me/{await contact_user()}?text={quote(text)}"


async def bot_username() -> str:
    me = await BOT.get_me()
    return me.username


def valid_username(raw: str) -> str | None:
    raw = raw.strip()
    if re.fullmatch(r"@?[A-Za-z][A-Za-z0-9_]{4,31}", raw):
        return "@" + raw.lstrip("@")
    return None


def self_target(user: User) -> str:
    return f"@{user.username}" if user.username else user.full_name


def tier_of(spent: float) -> str:
    name = TIERS[0][1]
    for threshold, title in TIERS:
        if spent >= threshold:
            name = title
    return name


def free_clause(cat: str) -> str:
    """Товар свободен: не продан и не занят оплаченным заказом. Неоплаченные заказы ничего не блокируют."""
    return (
        "status='available' AND id NOT IN (SELECT pid FROM orders WHERE cat='" + cat + "' "
        f"AND status IN {PAID_SQL} AND pid IS NOT NULL)"
    )


# ---------- обязательная подписка ----------

async def get_channels() -> list[dict]:
    return await kget("channels", [])


def parse_channel(raw: str) -> str | None:
    raw = raw.strip()
    m = re.fullmatch(r"(?:https?://)?(?:t\.me|telegram\.me)/([A-Za-z][A-Za-z0-9_]{4,31})/?", raw)
    if m:
        return "@" + m.group(1)
    return valid_username(raw)


async def unsubscribed(uid: int) -> list[dict]:
    if uid == ADMIN_ID:
        return []
    missing = []
    for ch in await get_channels():
        try:
            member = await BOT.get_chat_member(ch["username"], uid)
            if member.status in ("left", "kicked"):
                missing.append(ch)
        except Exception as exc:
            log.warning("Проверка подписки на %s не удалась: %s", ch["username"], exc)
            missing.append(ch)
    return missing


async def subscribe_view(missing: list[dict]):
    items = "\n".join(f"• <b>{e(ch['title'])}</b>" for ch in missing)
    rows = [[await bt("channel_btn", url=f"https://t.me/{ch['username'].lstrip('@')}", title=ch["title"])]
            for ch in missing]
    rows.append([await bt("check_sub", cb="m:check_sub")])
    return await screen_msg("subscribe", kb(*rows), items=items)


async def require_subscription(target, uid: int) -> bool:
    missing = await unsubscribed(uid)
    if not missing:
        return True
    text, markup, media = await subscribe_view(missing)
    if isinstance(target, CallbackQuery):
        await replace(target, text, markup, media)
    else:
        await send_card(target.chat.id, text, markup, media)
    return False


# ---------- база данных ----------

def migrate() -> None:
    for sql in (
        "ALTER TABLE users ADD COLUMN referrer INTEGER",
        "ALTER TABLE orders ADD COLUMN meta TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE orders ADD COLUMN ref_bonus REAL NOT NULL DEFAULT 0",
    ):
        try:
            DB.execute(sql)
        except sqlite3.OperationalError:
            pass
    DB.commit()


async def q1(sql: str, p=()):
    return DB.execute(sql, p).fetchone()


async def qall(sql: str, p=()):
    return DB.execute(sql, p).fetchall()


async def run(sql: str, p=()):
    async with LOCK:
        cur = DB.execute(sql, p)
        DB.commit()
        return cur.lastrowid, cur.rowcount


async def kget(key: str, default=None):
    r = DB.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return json.loads(r["value"]) if r else default


async def kset(key: str, value) -> None:
    await run(
        "INSERT INTO kv(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, json.dumps(value, ensure_ascii=False)),
    )


async def cfg_get(key: str):
    return await kget(f"cfg:{key}", CFG[key])


async def cfg_set(key: str, value) -> None:
    await kset(f"cfg:{key}", value)


async def get_screen(key: str) -> dict:
    return await kget(f"screen:{key}", {"html": SCREENS[key], "media": None})


async def set_screen(key: str, data: dict) -> None:
    await kset(f"screen:{key}", data)


async def sget(key: str) -> str:
    return await kget(f"set:{key}", SETTINGS[key])


async def save_user(u: User, referrer: int | None = None) -> None:
    exists = DB.execute("SELECT 1 FROM users WHERE id=?", (u.id,)).fetchone()
    if exists:
        await run("UPDATE users SET username=?, name=? WHERE id=?", (u.username, u.full_name, u.id))
        return
    ref = None
    if referrer and referrer != u.id and DB.execute("SELECT 1 FROM users WHERE id=?", (referrer,)).fetchone():
        ref = referrer
    await run(
        "INSERT INTO users(id, username, name, reg, referrer) VALUES(?,?,?,?,?)",
        (u.id, u.username, u.full_name, now_iso(), ref),
    )


def check_promo(uid: int, code: str) -> tuple[dict | None, str | None]:
    p = DB.execute("SELECT * FROM promos WHERE code=?", (code,)).fetchone()
    if not p or not p["active"]:
        return None, "Промокод не найден или отключён."
    if p["expires"] and datetime.fromisoformat(p["expires"]) < now():
        return None, "Срок действия промокода истёк."
    if p["used"] >= p["max_uses"]:
        return None, "Лимит использований промокода исчерпан."
    if DB.execute("SELECT 1 FROM promo_uses WHERE uid=? AND code=?", (uid, code)).fetchone():
        return None, "Вы уже использовали этот промокод."
    return dict(p), None


def _insert_order(uid, cat, pid, title, base, target, meta="", use_promo=True):
    """Вызывать только внутри LOCK. Неоплаченный заказ ничего не резервирует."""
    row = DB.execute("SELECT code FROM user_promo WHERE uid=?", (uid,)).fetchone()
    code, pct = None, 0
    if use_promo and row:
        promo, _ = check_promo(uid, row["code"])
        if promo:
            code, pct = row["code"], promo["percent"]
        else:
            DB.execute("DELETE FROM user_promo WHERE uid=?", (uid,))
    price = round(base * (100 - pct) / 100, 2)
    ts = now_iso()
    cur = DB.execute(
        "INSERT INTO orders(uid, cat, pid, title, price, promo, target, status, meta, created, updated) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (uid, cat, pid, title, price, code, target, "pending", meta, ts, ts),
    )
    oid = cur.lastrowid
    if code:
        DB.execute("INSERT INTO promo_uses(uid, code) VALUES(?,?)", (uid, code))
        DB.execute("UPDATE promos SET used=used+1 WHERE code=?", (code,))
        DB.execute("DELETE FROM user_promo WHERE uid=?", (uid,))
    return oid, price


async def make_order(uid, cat, title, base, target, pid=None, meta="", use_promo=True):
    async with LOCK:
        try:
            oid, price = _insert_order(uid, cat, pid, title, base, target, meta, use_promo)
            DB.commit()
            return oid, price
        except Exception:
            DB.rollback()
            raise


async def create_account_order(uid: int, country: str):
    async with LOCK:
        try:
            a = DB.execute(
                f"SELECT * FROM accounts WHERE country=? AND {free_clause('account')} ORDER BY RANDOM() LIMIT 1",
                (country,),
            ).fetchone()
            if not a:
                raise ShopError(f"В стране «{country}» сейчас нет в наличии.")
            oid, price = _insert_order(uid, "account", a["id"], f"Аккаунт · {country}", a["price"], "")
            DB.commit()
            return oid, price
        except Exception:
            DB.rollback()
            raise


async def order_for(kind: str, arg: str, uid: int, target: str) -> int:
    if kind == "stars":
        qty = int(arg)
        rate = float(await cfg_get("star_rate"))
        oid, _ = await make_order(uid, "stars", f"⭐ {qty} звёзд", qty * rate, target, meta=str(qty))
    elif kind == "premium":
        months = int(arg)
        base = float(await cfg_get(f"prem_{months}"))
        oid, _ = await make_order(uid, "premium", f"👑 Premium · {months} мес.", base, target, meta=str(months))
    else:
        base = float(await cfg_get("gram_price"))
        oid, _ = await make_order(uid, "gram", "💳 Активация GRAM-карточки", base, target)
    return oid


async def item_taken(o) -> bool:
    table = ITEM_TABLE.get(o["cat"])
    if not table or not o["pid"]:
        return False
    it = await q1(f"SELECT status FROM {table} WHERE id=?", (o["pid"],))
    if not it or it["status"] != "available":
        return True
    other = await q1(
        f"SELECT 1 FROM orders WHERE cat=? AND pid=? AND id!=? AND status IN {PAID_SQL}",
        (o["cat"], o["pid"], o["id"]),
    )
    return other is not None


async def notify(uid: int, key: str, **kw) -> None:
    try:
        await show(uid, key, **kw)
    except Exception as exc:
        log.warning("Не удалось отправить сообщение %s: %s", uid, exc)


async def set_status(oid: int, new: str, notify_user: bool = True):
    o = await q1("SELECT * FROM orders WHERE id=?", (oid,))
    if not o:
        return None
    table = ITEM_TABLE.get(o["cat"])

    if new == "completed":
        if table and o["pid"]:
            await run(f"UPDATE {table} SET status='sold' WHERE id=?", (o["pid"],))
        buyer = await q1("SELECT referrer FROM users WHERE id=?", (o["uid"],))
        if buyer and buyer["referrer"] and not o["ref_bonus"]:
            pct = float(await cfg_get("ref_percent"))
            bonus = round(o["price"] * pct / 100, 2)
            await run("UPDATE orders SET ref_bonus=? WHERE id=?", (bonus, oid))

    await run("UPDATE orders SET status=?, updated=? WHERE id=?", (new, now_iso(), oid))
    if not notify_user:
        return o

    kw = {"id": f"{oid:04d}", "title": e(o["title"]), "target": e(o["target"]), "admin": ADMIN_USERNAME}
    if new == "paid" and o["cat"] == "account":
        await send_number(oid)
    elif new == "paid":
        await notify(o["uid"], "paid", **kw)
    elif new == "completed":
        await notify(o["uid"], "acc_done" if o["cat"] == "account" else "done", **kw)
    elif new == "cancelled":
        await notify(o["uid"], "cancelled", **kw)
    else:
        try:
            await BOT.send_message(o["uid"], f"📦 Статус заказа #{oid:04d}: <b>{STATUS[new]}</b>")
        except Exception as exc:
            log.warning("Не удалось уведомить покупателя: %s", exc)
    return o


async def send_number(oid: int) -> None:
    o = await q1("SELECT * FROM orders WHERE id=?", (oid,))
    acc = await q1("SELECT * FROM accounts WHERE id=?", (o["pid"],))
    number = acc["number"] if acc and acc["number"] else "уточните у администратора"
    country = acc["country"] if acc else ""
    text, _ = await render(
        "acc_number", id=f"{oid:04d}", number=e(number), type=e(await sget("acc_type")),
        country=e(country), price=money(o["price"]),
    )
    rows = [[await bt("get_code", url=await contact_link(number))]]
    rules = str(await sget("rules_url")).strip()
    if rules.startswith("https://"):
        rows.append([await bt("rules", url=rules)])
    try:
        await BOT.send_message(o["uid"], text, reply_markup=kb(*rows))
    except Exception as exc:
        log.warning("Не удалось отправить номер покупателю %s: %s", o["uid"], exc)


# ---------- показ экранов и редактирование одного сообщения ----------

async def render(key: str, **kw) -> tuple[str, dict | None]:
    s = await get_screen(key)
    return fill(s["html"], **kw), s["media"]


async def screen_msg(key: str, markup=None, **kw):
    text, media = await render(key, **kw)
    return text, markup, media


async def send_card(chat_id: int, text: str, markup=None, media: dict | None = None) -> Message:
    if not media:
        return await BOT.send_message(chat_id, text, reply_markup=markup)
    t, fid = media["type"], media["file_id"]
    send = getattr(BOT, f"send_{t}")
    if t in ("sticker", "video_note"):
        await send(chat_id, **{t: fid})
        return await BOT.send_message(chat_id, text, reply_markup=markup)
    return await send(chat_id, reply_markup=markup, caption=text[:1024], **{t: fid})


async def show(chat_id: int, key: str, markup=None, **kw) -> Message:
    text, media = await render(key, **kw)
    return await send_card(chat_id, text, markup, media)


async def replace(cq: CallbackQuery, text: str, markup=None, media: dict | None = None):
    """Меняет экран на месте: текст редактируется, медиа заменяется новым сообщением."""
    old = cq.message
    has_media = any(getattr(old, t, None) for t in (
        "photo", "video", "animation", "document", "audio", "voice", "video_note", "sticker"))
    if not media and not has_media:
        try:
            return await old.edit_text(text, reply_markup=markup)
        except Exception as exc:
            if "not modified" in str(exc):
                return old
    try:
        await old.delete()
    except Exception:
        pass
    return await send_card(old.chat.id, text, markup, media)


async def replace_screen(cq: CallbackQuery, key: str, markup=None, **kw):
    return await replace(cq, *(await screen_msg(key, markup, **kw)))


async def show_prompt(cq: CallbackQuery, state: FSMContext, text: str, markup=None, media=None):
    """Показывает запрос ввода и запоминает его сообщение, чтобы ответ заменил именно его."""
    msg = await replace(cq, text, markup, media)
    await state.update_data(pmid=msg.message_id)
    return msg


async def _safe_delete(m: Message) -> None:
    try:
        await m.delete()
    except Exception:
        pass


async def edit_prompt(m: Message, state: FSMContext, text: str, markup=None, media=None, keep: bool = False):
    """Ответ на текстовый ввод: заменяет запрос бота, сообщение пользователя удаляет."""
    d = await state.get_data()
    pmid = d.get("pmid")
    await _safe_delete(m)
    if pmid and not media:
        try:
            await BOT.edit_message_text(text, chat_id=m.chat.id, message_id=pmid, reply_markup=markup)
            return
        except Exception as exc:
            if "not modified" in str(exc):
                return
    if pmid:
        try:
            await BOT.delete_message(m.chat.id, pmid)
        except Exception:
            pass
    msg = await send_card(m.chat.id, text, markup, media)
    if keep:
        await state.update_data(pmid=msg.message_id)
    return msg


async def main_menu(uid: int) -> InlineKeyboardMarkup:
    layout = await kget("layout", DEFAULT_LAYOUT)
    rows = []
    for r in layout:
        row = [await bt(k, cb=f"m:{k}") for k in r if k in MENU_KEYS]
        if row:
            rows.append(row)
    if uid == ADMIN_ID:
        rows.append([await bt("adm_open", cb="adm:menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def show_home(cq: CallbackQuery, uid: int):
    text, media = await render("welcome")
    return await replace(cq, text, await main_menu(uid), media)


# ---------- магазин: представления ----------

async def countries_view():
    rows = []
    for i, name in enumerate(COUNTRIES):
        r = await q1(f"SELECT MIN(price) p FROM accounts WHERE country=? AND {free_clause('account')}", (name,))
        price = money(r["p"]) if r and r["p"] is not None else "нет"
        rows.append([await bt(f"ctry_{i}", cb=f"a:c:{i}", name=name, price=price)])
    rows.append([await bt("back_menu", cb="m:menu")])
    return await screen_msg("accounts", kb(*rows))


async def pay_view(oid: int):
    o = await q1("SELECT * FROM orders WHERE id=?", (oid,))
    details = await sget("gram_wallet" if o["cat"] == "gram" else "pay_details")
    text, media = await render(
        "pay", id=f"{oid:04d}", title=e(o["title"]), price=money(o["price"]), details=details,
    )
    markup = kb([await bt("paid", cb=f"u:paid:{oid}")], [await bt("cancel_order", cb=f"u:cancel:{oid}")])
    return text, markup, media


async def stars_view():
    rate = float(await cfg_get("star_rate"))
    rows, row = [], []
    for q in await cfg_get("star_presets"):
        row.append(await bt("star_q", cb=f"st:q:{q}", qty=q, price=money(q * rate)))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([await bt("star_custom", cb="st:custom")])
    rows.append([await bt("back_menu", cb="m:menu")])
    return await screen_msg("stars", kb(*rows), rate=f"{rate} {CURRENCY}")


async def premium_view():
    rows = []
    for months in (3, 6, 12):
        price = await cfg_get(f"prem_{months}")
        rows.append([await bt("prem_m", cb=f"pm:p:{months}", months=months, price=money(price))])
    rows.append([await bt("back_menu", cb="m:menu")])
    return await screen_msg("premium", kb(*rows))


async def who_view(prefix: str, arg: str, screen: str, **kw):
    rows = [
        [await bt("who_self", cb=f"{prefix}:me:{arg}")],
        [await bt("who_other", cb=f"{prefix}:o:{arg}")],
        [await bt("back_menu", cb="m:menu")],
    ]
    return await screen_msg(screen, kb(*rows), **kw)


async def gram_view():
    return await who_view("gr", "0", "gram", price=money(await cfg_get("gram_price")))


async def boost_services_view():
    rows = []
    for s in await qall("SELECT * FROM boost_services WHERE active=1 ORDER BY id"):
        rows.append([await bt("boost_svc", cb=f"bs:{s['id']}", name=s["name"])])
    rows.append([await bt("back_menu", cb="m:menu")])
    return await screen_msg("boost", kb(*rows))


async def boost_items_view(sid: int):
    svc = await q1("SELECT * FROM boost_services WHERE id=? AND active=1", (sid,))
    if not svc:
        return await boost_services_view()
    rows = []
    for it in await qall("SELECT * FROM boost_items WHERE service_id=? AND active=1 ORDER BY id", (sid,)):
        rows.append([await bt("boost_item_btn", cb=f"bi:{it['id']}", name=it["name"], price=money(it["per1000"]))])
    rows.append([await bt("back", cb="m:boost")])
    rows.append([await bt("back_menu", cb="m:menu")])
    return await screen_msg("boost_items", kb(*rows), service=e(svc["name"]))


async def boost_item_card(iid: int):
    it = await q1("SELECT * FROM boost_items WHERE id=? AND active=1", (iid,))
    if not it:
        return await boost_services_view()
    markup = kb(
        [await bt("buy", cb=f"bo:{iid}")],
        [await bt("back", cb=f"bs:{it['service_id']}")],
        [await bt("back_menu", cb="m:menu")],
    )
    return await screen_msg(
        "boost_item", markup, name=e(it["name"]), descr=it["descr"],
        per=money(it["per1000"]), min=it["min_qty"], max=it["max_qty"],
    )


async def nft_view():
    return await screen_msg("nft", kb(
        [await bt("nft_sell", url=await contact_url())],
        [await bt("back_menu", cb="m:menu")],
    ))


async def profile_view(user: User):
    uid = user.id
    u = await q1("SELECT * FROM users WHERE id=?", (uid,))
    spent = await q1(
        f"SELECT IFNULL(SUM(price),0) s, COUNT(*) c FROM orders WHERE uid=? AND status IN {PAID_SQL}", (uid,),
    )
    invited = (await q1("SELECT COUNT(*) c FROM users WHERE referrer=?", (uid,)))["c"]
    earned = (await q1(
        "SELECT IFNULL(SUM(o.ref_bonus),0) s FROM orders o JOIN users r ON r.id=o.uid WHERE r.referrer=?",
        (uid,),
    ))["s"]
    hist = await qall("SELECT * FROM orders WHERE uid=? ORDER BY id DESC LIMIT 10", (uid,))
    lines = "\n".join(
        f"#{o['id']:04d} · {e(o['title'])} · {money(o['price'])} · {STATUS[o['status']]}" for o in hist
    ) or "пока пусто"
    return await screen_msg(
        "profile", await kb_back_menu(),
        id=uid, username=e("@" + u["username"]) if u["username"] else "—",
        tier=tier_of(spent["s"]), spent=money(spent["s"]), count=spent["c"],
        invited=invited, earned=money(earned),
        reflink=f"https://t.me/{await bot_username()}?start=ref_{uid}", history=lines,
    )


# ---------- пользовательская часть ----------

@router.message(Command("cancel"))
async def cmd_cancel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Отменено.", reply_markup=await main_menu(m.from_user.id))


@router.message(CommandStart())
async def cmd_start(m: Message, state: FSMContext):
    await state.clear()
    ref = None
    parts = (m.text or "").split(maxsplit=1)
    if len(parts) > 1 and parts[1].startswith("ref_"):
        try:
            ref = int(parts[1][4:])
        except ValueError:
            ref = None
    await save_user(m.from_user, referrer=ref)
    if not await require_subscription(m, m.from_user.id):
        return
    text, media = await render("welcome")
    await send_card(m.chat.id, text, await main_menu(m.from_user.id), media)


@router.callback_query(F.data == "m:check_sub")
async def on_check_sub(cq: CallbackQuery, state: FSMContext):
    uid = cq.from_user.id
    if await unsubscribed(uid):
        return await cq.answer("Вы ещё не подписались на все каналы.", show_alert=True)
    await cq.answer()
    text, media = await render("welcome")
    await replace(cq, text, await main_menu(uid), media)


@router.callback_query(F.data.startswith("m:"))
async def on_menu(cq: CallbackQuery, state: FSMContext):
    await cq.answer()
    await save_user(cq.from_user)
    key = cq.data.split(":")[1]
    uid = cq.from_user.id
    await state.clear()
    if not await require_subscription(cq, uid):
        return

    if key == "menu":
        return await show_home(cq, uid)
    if key == "accounts":
        return await replace(cq, *(await countries_view()))
    if key == "stars":
        return await replace(cq, *(await stars_view()))
    if key == "premium":
        return await replace(cq, *(await premium_view()))
    if key == "gram":
        return await replace(cq, *(await gram_view()))
    if key == "boost":
        return await replace(cq, *(await boost_services_view()))
    if key == "nft":
        return await replace(cq, *(await nft_view()))
    if key == "profile":
        return await replace(cq, *(await profile_view(cq.from_user)))
    if key == "promo":
        await state.set_state(UserS.promo)
        text, media = await render("promo")
        return await show_prompt(cq, state, text, await kb_back_menu(), media)


@router.message(UserS.promo, F.text)
async def on_promo(m: Message, state: FSMContext):
    if not await require_subscription(m, m.from_user.id):
        return
    code = m.text.strip().upper()
    promo, err = check_promo(m.from_user.id, code)
    if err:
        return await edit_prompt(
            m, state, f"⚠️ {err}",
            kb([await bt("promo_again", cb="m:promo")], [await bt("back_menu", cb="m:menu")]),
            keep=True,
        )
    await run(
        "INSERT INTO user_promo(uid, code) VALUES(?,?) ON CONFLICT(uid) DO UPDATE SET code=excluded.code",
        (m.from_user.id, code),
    )
    await edit_prompt(m, state, f"✅ Промокод <b>{e(code)}</b> применён: скидка {promo['percent']}%.",
                      await kb_back_menu())
    await state.clear()


@router.callback_query(F.data.startswith("a:"))
async def on_account_cb(cq: CallbackQuery, state: FSMContext):
    await cq.answer()
    await save_user(cq.from_user)
    await state.clear()
    if not await require_subscription(cq, cq.from_user.id):
        return
    parts = cq.data.split(":")
    if parts[1] == "list":
        return await replace(cq, *(await countries_view()))
    if parts[1] == "c":
        idx = int(parts[2])
        if not 0 <= idx < len(COUNTRIES):
            return await replace(cq, *(await countries_view()))
        try:
            oid, _ = await create_account_order(cq.from_user.id, COUNTRIES[idx])
        except ShopError as exc:
            return await replace(cq, f"⚠️ {exc}", kb(
                [await bt("back_countries", cb="a:list")],
                [await bt("back_menu", cb="m:menu")],
            ))
        return await replace(cq, *(await pay_view(oid)))


@router.callback_query(F.data.startswith(("st:", "pm:", "gr:", "bs:", "bi:", "bo:")))
async def on_shop_cb(cq: CallbackQuery, state: FSMContext):
    await cq.answer()
    await save_user(cq.from_user)
    if not await require_subscription(cq, cq.from_user.id):
        return
    uid = cq.from_user.id
    parts = cq.data.split(":")
    pre, act = parts[0], parts[1]
    arg = parts[2] if len(parts) > 2 else ""
    await state.clear()

    if pre == "st":
        if act == "q":
            return await replace(cq, *(await who_view("st", arg, "who", what=f"{arg} ⭐")))
        if act == "custom":
            await state.set_state(StarS.custom)
            text, media = await render("stars_custom", min=STAR_MIN, max=STAR_MAX)
            return await show_prompt(cq, state, text, await kb_back_menu(), media)
        if act == "me":
            oid = await order_for("stars", arg, uid, self_target(cq.from_user))
            return await replace(cq, *(await pay_view(oid)))
        if act == "o":
            await state.set_state(RecipS.target)
            await state.update_data(kind="stars", arg=arg)
            text, media = await render("recipient")
            return await show_prompt(cq, state, text, await kb_back_menu(), media)

    if pre == "pm":
        if act == "p":
            return await replace(cq, *(await who_view("pm", arg, "who", what=f"Premium · {arg} мес.")))
        if act == "me":
            oid = await order_for("premium", arg, uid, self_target(cq.from_user))
            return await replace(cq, *(await pay_view(oid)))
        if act == "o":
            await state.set_state(RecipS.target)
            await state.update_data(kind="premium", arg=arg)
            text, media = await render("recipient")
            return await show_prompt(cq, state, text, await kb_back_menu(), media)

    if pre == "gr":
        if act == "me":
            oid = await order_for("gram", "0", uid, self_target(cq.from_user))
            return await replace(cq, *(await pay_view(oid)))
        if act == "o":
            await state.set_state(RecipS.target)
            await state.update_data(kind="gram", arg="0")
            text, media = await render("recipient")
            return await show_prompt(cq, state, text, await kb_back_menu(), media)

    # для bs/bi/bo идентификатор записан во второй части callback_data: "bs:<id>", "bi:<id>", "bo:<id>"
    if pre == "bs":
        return await replace(cq, *(await boost_items_view(int(act))))
    if pre == "bi":
        return await replace(cq, *(await boost_item_card(int(act))))
    if pre == "bo":
        iid = int(act)
        it = await q1("SELECT * FROM boost_items WHERE id=? AND active=1", (iid,))
        if not it:
            return await replace(cq, *(await boost_services_view()))
        await state.set_state(BoostS.qty)
        await state.update_data(iid=iid)
        text, media = await render("boost_qty", min=it["min_qty"], max=it["max_qty"])
        return await show_prompt(cq, state, text, await kb_back_menu(), media)


@router.message(StarS.custom, F.text)
async def on_star_custom(m: Message, state: FSMContext):
    if not await require_subscription(m, m.from_user.id):
        return
    try:
        qty = int((m.text or "").strip())
    except ValueError:
        qty = 0
    if not STAR_MIN <= qty <= STAR_MAX:
        return await edit_prompt(m, state, f"⚠️ Введите число от {STAR_MIN} до {STAR_MAX}.",
                                 await kb_back_menu(), keep=True)
    await edit_prompt(m, state, *(await who_view("st", str(qty), "who", what=f"{qty} ⭐")))
    await state.clear()


@router.message(RecipS.target, F.text)
async def on_recipient(m: Message, state: FSMContext):
    if not await require_subscription(m, m.from_user.id):
        return
    target = valid_username(m.text or "")
    if not target:
        return await edit_prompt(m, state, "⚠️ Неверный username. Пример: @username",
                                 await kb_back_menu(), keep=True)
    d = await state.get_data()
    oid = await order_for(d["kind"], d["arg"], m.from_user.id, target)
    await edit_prompt(m, state, *(await pay_view(oid)))
    await state.clear()


@router.message(BoostS.qty, F.text)
async def on_boost_qty(m: Message, state: FSMContext):
    if not await require_subscription(m, m.from_user.id):
        return
    d = await state.get_data()
    it = await q1("SELECT * FROM boost_items WHERE id=?", (d["iid"],))
    if not it:
        await state.clear()
        return await edit_prompt(m, state, "⚠️ Услуга недоступна.", await kb_back_menu())
    try:
        qty = int((m.text or "").strip())
    except ValueError:
        qty = 0
    if not it["min_qty"] <= qty <= it["max_qty"]:
        return await edit_prompt(m, state, f"⚠️ Введите число от {it['min_qty']} до {it['max_qty']}.",
                                 await kb_back_menu(), keep=True)
    await state.update_data(qty=qty)
    await state.set_state(BoostS.link)
    text, media = await render("boost_link")
    await edit_prompt(m, state, text, await kb_back_menu(), media, keep=True)


@router.message(BoostS.link, F.text)
async def on_boost_link(m: Message, state: FSMContext):
    if not await require_subscription(m, m.from_user.id):
        return
    link = (m.text or "").strip()
    if not re.match(r"^(https?://|t\.me/|@)\S+$", link):
        return await edit_prompt(m, state, "⚠️ Пришлите ссылку, например https://t.me/... или @username.",
                                 await kb_back_menu(), keep=True)
    d = await state.get_data()
    it = await q1(
        "SELECT b.*, s.name AS sname FROM boost_items b JOIN boost_services s ON s.id=b.service_id WHERE b.id=?",
        (d["iid"],),
    )
    if not it:
        await state.clear()
        return await edit_prompt(m, state, "⚠️ Услуга недоступна.", await kb_back_menu())
    qty = d["qty"]
    base = qty * it["per1000"] / 1000
    oid, _ = await make_order(
        m.from_user.id, "boost", f"🚀 {it['sname']} · {it['name']} · {qty}", base, link, meta=str(qty),
    )
    await edit_prompt(m, state, *(await pay_view(oid)))
    await state.clear()


@router.callback_query(F.data.startswith("u:"))
async def on_user_cb(cq: CallbackQuery, state: FSMContext):
    await cq.answer()
    if not await require_subscription(cq, cq.from_user.id):
        return
    parts = cq.data.split(":")
    act, arg = parts[1], (parts[2] if len(parts) > 2 else "")
    uid = cq.from_user.id
    if act == "paid":
        oid = int(arg)
        o = await q1("SELECT * FROM orders WHERE id=? AND uid=?", (oid, uid))
        if not o or o["status"] not in ("pending", "awaiting"):
            return await cq.message.answer("Заказ недоступен для оплаты.", reply_markup=await kb_back_menu())
        await state.set_state(UserS.receipt)
        await state.update_data(oid=oid)
        text, media = await render("receipt")
        await show_prompt(cq, state, text, await kb_back_menu(), media)
    elif act == "cancel":
        oid = int(arg)
        o = await q1("SELECT * FROM orders WHERE id=? AND uid=?", (oid, uid))
        if o and o["status"] in ("pending", "awaiting"):
            await set_status(oid, "cancelled", notify_user=False)
            await replace_screen(cq, "cancelled", await kb_back_menu(), id=f"{oid:04d}")
        else:
            await cq.message.answer("Этот заказ уже нельзя отменить.", reply_markup=await kb_back_menu())


@router.message(UserS.receipt, F.photo | F.document)
async def on_receipt(m: Message, state: FSMContext):
    if not await require_subscription(m, m.from_user.id):
        return
    d = await state.get_data()
    oid = d.get("oid")
    o = await q1("SELECT * FROM orders WHERE id=? AND uid=?", (oid, m.from_user.id))
    if not o or o["status"] not in ("pending", "awaiting"):
        await edit_prompt(m, state, "⚠️ Заказ недоступен.", await kb_back_menu())
        return await state.clear()
    if m.photo:
        kind, fid = "photo", m.photo[-1].file_id
    else:
        kind, fid = "document", m.document.file_id
    await run("UPDATE orders SET status='awaiting', receipt=?, updated=? WHERE id=?",
              (f"{kind}:{fid}", now_iso(), oid))
    caption = (
        f"💰 <b>Чек по заказу #{oid:04d}</b>\n{KIND_TITLES.get(o['cat'], '')}\n"
        f"{e(o['title'])} · {money(o['price'])}\n"
        f"Получатель: {e(o['target'])}\nПокупатель: {e(m.from_user.full_name)} (<code>{m.from_user.id}</code>)"
    )
    markup = kb([await bt("adm_ok", cb=f"adm:ok:{oid}"), await bt("adm_no", cb=f"adm:no:{oid}")])
    if kind == "photo":
        await BOT.send_photo(ADMIN_ID, fid, caption=caption, reply_markup=markup)
    else:
        await BOT.send_document(ADMIN_ID, fid, caption=caption, reply_markup=markup)
    text, markup, media = await screen_msg("sent", await kb_back_menu(), id=f"{oid:04d}", admin=ADMIN_USERNAME)
    await edit_prompt(m, state, text, markup, media)
    await state.clear()


@router.message(UserS.receipt)
async def on_receipt_other(m: Message, state: FSMContext):
    await edit_prompt(m, state, "Отправьте фото или файл чека.", await kb_back_menu(), keep=True)


# ---------- админ-панель: представления ----------

ADMIN_TITLE = ("🛠 <b>Админ-панель</b>\n\n<blockquote>Выберите раздел. Любую кнопку панели и магазина "
               "можно переименовать, сменить цвет и эмодзи в разделе «Кнопки и цвета».</blockquote>")


async def adm_kb_home():
    return kb(
        [await bt("adm_texts", cb="adm:tg"), await bt("adm_btns", cb="adm:kg")],
        [await bt("adm_layout", cb="adm:lay"), await bt("adm_countries", cb="adm:ctry")],
        [await bt("adm_acc", cb="adm:acc"), await bt("adm_boost", cb="adm:boost")],
        [await bt("adm_prices", cb="adm:price"), await bt("adm_promo", cb="adm:pro")],
        [await bt("adm_sub", cb="adm:chn"), await bt("adm_settings", cb="adm:set")],
        [await bt("adm_orders", cb="adm:ord"), await bt("adm_stats", cb="adm:stat")],
        [await bt("adm_broadcast", cb="adm:bc")],
        [await bt("adm_back_shop", cb="m:menu")],
    )


async def adm_show(cq: CallbackQuery, text: str, markup=None):
    return await replace(cq, text, markup)


async def ask(cq: CallbackQuery, state: FSMContext, act: str, key: str, prompt: str):
    await state.set_state(AdminS.wait)
    await state.update_data(act=act, key=key)
    return await show_prompt(cq, state, prompt, await cancel_kb())


async def color_markup(key: str):
    rows = [[ab(label, f"adm:kcs:{key}:{code}")] for label, code in COLORS]
    rows.append([await bt("adm_back", cb=f"adm:k:{key}")])
    return kb(*rows)


async def set_style(key: str, color: str) -> None:
    x = await kget(f"btn:{key}", {})
    x["style"] = None if color == "none" else color
    await kset(f"btn:{key}", x)


async def item_mark(cat: str, row) -> str:
    if row["status"] == "sold":
        return "⚪"
    busy = await q1(
        "SELECT 1 FROM orders WHERE cat=? AND pid=? AND status IN ('paid','processing','finishing') LIMIT 1",
        (cat, row["id"]),
    )
    return "🟡" if busy else "🟢"


async def acc_admin_view():
    rows = []
    for a in await qall("SELECT * FROM accounts ORDER BY id DESC LIMIT 50"):
        mark = await item_mark("account", a)
        rows.append([
            ab(f"{mark} {a['country']} · {a['number'] or '—'} · {money(a['price'])}", "adm:acc"),
            await bt("adm_del", cb=f"adm:acc_d:{a['id']}"),
        ])
    rows.append([await bt("adm_add", cb="adm:acc_n")])
    rows.append([await bt("adm_back", cb="adm:menu")])
    text = ("<b>Аккаунты</b>\n🟢 в каталоге · 🟡 оплачен, в работе · ⚪ продан\n"
            "<blockquote>Пропадает из каталога только после «Выход подтверждён».</blockquote>")
    return text, kb(*rows)


async def boost_admin_view():
    rows = []
    for s in await qall("SELECT * FROM boost_services ORDER BY id"):
        rows.append([ab(f"🚀 {s['name']}", f"adm:bsv:{s['id']}"), await bt("adm_del", cb=f"adm:bsv_d:{s['id']}")])
    rows.append([await bt("adm_add", cb="adm:bsv_n")])
    rows.append([await bt("adm_back", cb="adm:menu")])
    return "<b>Накрутка: сервисы</b>\n<blockquote>Выберите сервис, чтобы управлять его услугами.</blockquote>", kb(*rows)


async def boost_items_admin_view(sid: int):
    svc = await q1("SELECT * FROM boost_services WHERE id=?", (sid,))
    if not svc:
        return await boost_admin_view()
    rows = []
    for it in await qall("SELECT * FROM boost_items WHERE service_id=? ORDER BY id", (sid,)):
        rows.append([
            ab(f"{it['name']} · {money(it['per1000'])}/1000 · {it['min_qty']}–{it['max_qty']}", f"adm:bit:{it['id']}"),
            await bt("adm_del", cb=f"adm:bit_d:{it['id']}"),
        ])
    rows.append([await bt("adm_add", cb=f"adm:bit_n:{sid}")])
    rows.append([await bt("adm_back", cb="adm:boost")])
    return f"<b>{e(svc['name'])}</b>\nУслуги сервиса:", kb(*rows)


async def channels_admin_view():
    rows = []
    for ch in await get_channels():
        rows.append([ab(f"📢 {ch['title']} ({ch['username']})", "adm:chn"),
                     await bt("adm_del", cb=f"adm:chn_d:{ch['username'].lstrip('@')}")])
    rows.append([await bt("adm_add", cb="adm:chn_n")])
    rows.append([await bt("adm_back", cb="adm:menu")])
    text = ("<b>Обязательная подписка</b>\n<blockquote>Перед магазином пользователь должен подписаться на все каналы. "
            "Бот должен быть администратором каждого канала.</blockquote>")
    return text, kb(*rows)


async def stats_text() -> str:
    users = (await q1("SELECT COUNT(*) c FROM users"))["c"]
    total = (await q1("SELECT COUNT(*) c FROM orders"))["c"]
    paid_all = await q1(f"SELECT COUNT(*) c, IFNULL(SUM(price),0) t FROM orders WHERE status IN {PAID_SQL}")
    day_start = now().replace(hour=0, minute=0, second=0, microsecond=0).isoformat(timespec="seconds")
    week_start = (now() - timedelta(days=7)).isoformat(timespec="seconds")

    def period(since: str):
        return DB.execute(
            f"SELECT COUNT(*) c, IFNULL(SUM(price),0) t FROM orders WHERE status IN {PAID_SQL} AND created>=?",
            (since,),
        ).fetchone()

    week = period(week_start)
    day = period(day_start)
    return (
        "📊 <b>Статистика</b>\n\n"
        f"👥 Пользователей: <b>{users}</b>\n"
        f"🧾 Всего заказов: <b>{total}</b>\n"
        f"✅ Оплаченных: <b>{paid_all['c']}</b>\n"
        f"💰 Сумма выкупа: <b>{money(paid_all['t'])}</b>\n\n"
        "<blockquote>"
        f"📅 <b>За неделю:</b> {week['c']} заказов · {money(week['t'])}\n"
        f"🌞 <b>За сегодня:</b> {day['c']} заказов · {money(day['t'])}"
        "</blockquote>"
    )


@router.message(Command("admin"), F.from_user.id == ADMIN_ID)
async def cmd_admin(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(ADMIN_TITLE, reply_markup=await adm_kb_home())


@router.callback_query(F.data.startswith("adm:"), F.from_user.id == ADMIN_ID)
async def admin_cb(cq: CallbackQuery, state: FSMContext):
    await cq.answer()
    parts = cq.data.split(":")
    act = parts[1]
    a1 = parts[2] if len(parts) > 2 else ""
    a2 = parts[3] if len(parts) > 3 else ""

    if act == "menu":
        await state.clear()
        return await adm_show(cq, ADMIN_TITLE, await adm_kb_home())

    # ----- тексты и медиа -----
    if act == "tg":
        if not a1:
            rows = [[ab(title, f"adm:tg:{i}")] for i, (title, _) in enumerate(TEXT_GROUPS)]
            rows.append([await bt("adm_back", cb="adm:menu")])
            return await adm_show(cq, "<b>Тексты и медиа</b>\nВыберите раздел:", kb(*rows))
        title, keys = TEXT_GROUPS[int(a1)]
        rows = [[ab(SCREEN_TITLES[k], f"adm:s:{k}")] for k in keys]
        rows.append([await bt("adm_back", cb="adm:tg")])
        return await adm_show(cq, f"<b>{title}</b>", kb(*rows))
    if act == "s":
        s = await get_screen(a1)
        media = s["media"]["type"] if s["media"] else "нет"
        back = next((f"adm:tg:{i}" for i, (_, keys) in enumerate(TEXT_GROUPS) if a1 in keys), "adm:tg")
        return await adm_show(cq, f"<b>{SCREEN_TITLES[a1]}</b>\nМедиа: {media}", kb(
            [await bt("adm_t_text", cb=f"adm:st:{a1}"), await bt("adm_t_media", cb=f"adm:sm:{a1}")],
            [await bt("adm_t_clear", cb=f"adm:sc:{a1}"), await bt("adm_t_prev", cb=f"adm:sv:{a1}")],
            [await bt("adm_back", cb=back)],
        ))
    if act == "st":
        return await ask(
            cq, state, "text", a1,
            "✏️ <b>Новый текст экрана</b>\n\nПришлите сообщение. Поддерживается:\n"
            "<b>жирный</b> · <i>курсив</i> · <code>код</code>\n"
            "<blockquote>Цитата: блок в тегах blockquote</blockquote>\n"
            "🙂 премиум-эмодзи · ссылки\n\n"
            "Переменные: {shop}, {id}, {price}, {title}, {target}, {details}, {rate}, {what}, {service}, "
            "{name}, {descr}, {per}, {min}, {max}, {tier}, {spent}, {invited}, {earned}, {reflink}, "
            "{history}, {number}, {country}, {type}, {admin}, {items}, {count}, {username}.",
        )
    if act == "sm":
        return await ask(cq, state, "media", a1,
                         "🖼 Пришлите фото, видео, GIF, файл, аудио, голосовое, кружок или стикер. "
                         "Подпись станет текстом экрана.")
    if act == "sc":
        s = await get_screen(a1)
        s["media"] = None
        await set_screen(a1, s)
        return await adm_show(cq, "🗑 Медиа убрано.", await adm_kb_home())
    if act == "sv":
        await show(cq.message.chat.id, a1)
        return

    # ----- кнопки и цвета -----
    if act == "kg":
        rows = [[ab(title, f"adm:kl:{i}")] for i, (title, _) in enumerate(BTN_GROUPS)]
        rows.append([await bt("adm_back", cb="adm:menu")])
        return await adm_show(cq, "<b>Кнопки и цвета</b>\n<blockquote>Выберите группу. Можно поменять текст, "
                                  "премиум-эмодзи и цвет любой кнопки.</blockquote>", kb(*rows))
    if act == "kl":
        title, keys = BTN_GROUPS[int(a1)]
        rows = [[ab(BTN_DEFAULTS.get(k, k), f"adm:k:{k}")] for k in keys]
        rows.append([await bt("adm_back", cb="adm:kg")])
        return await adm_show(cq, f"<b>{title}</b>", kb(*rows))
    if act == "k":
        x = await get_btn(a1)
        current = x["text"] or BTN_DEFAULTS.get(a1, a1)
        return await adm_show(
            cq, f"🎛 <b>Кнопка</b>\nСейчас: {e(current)}\nЦвет: <b>{x['style'] or 'обычный'}</b>",
            kb(
                [await bt("adm_k_text", cb=f"adm:kt:{a1}"), await bt("adm_k_color", cb=f"adm:kc:{a1}")],
                [await bt("adm_k_reset", cb=f"adm:kr:{a1}")],
                [await bt("adm_back", cb="adm:kg")],
            ),
        )
    if act == "kt":
        return await ask(cq, state, "btn", a1,
                         "✏️ <b>Текст кнопки</b>\n\nПришлите новый текст. Премиум-эмодзи сохранятся.\n"
                         "<blockquote>Переменные работают в кнопках с ценой или названием: {name}, {price}, "
                         "{qty}, {months}, {title}.</blockquote>")
    if act == "kc":
        return await adm_show(cq, "🎨 <b>Цвет кнопки</b>", await color_markup(a1))
    if act == "kcs":
        await set_style(a1, a2)
        return await adm_show(cq, "✅ Цвет обновлён.\n\n<i>Чтобы покупатели увидели изменения, пусть нажмут /start.</i>",
                              kb([await bt("adm_back", cb=f"adm:k:{a1}")]))
    if act == "kr":
        await run("DELETE FROM kv WHERE key=?", (f"btn:{a1}",))
        return await adm_show(cq, "🔄 Кнопка сброшена к стандартной.", kb([await bt("adm_back", cb=f"adm:k:{a1}")]))

    if act == "lay":
        cur = await kget("layout", DEFAULT_LAYOUT)
        shown = "\n".join(" ".join(r) for r in cur)
        return await ask(cq, state, "layout", "",
                         "🏠 <b>Раскладка меню</b>\n\nКаждая строка — ряд кнопок, ключи через пробел.\n"
                         f"Ключи: {', '.join(MENU_KEYS)}.\n\n<b>Сейчас:</b>\n<code>{e(shown)}</code>")
    if act == "ctry":
        rows = [[ab(name, f"adm:k:ctry_{i}")] for i, name in enumerate(COUNTRIES)]
        rows.append([await bt("adm_back", cb="adm:menu")])
        return await adm_show(cq, "<b>Кнопки стран</b>\n<blockquote>Выберите страну, чтобы поменять её кнопку, "
                                  "цвет и эмодзи.</blockquote>", kb(*rows))

    # ----- цены и курсы -----
    if act == "price":
        rows = [[ab(CFG_TITLES[k], f"adm:cf:{k}")] for k in CFG_TITLES]
        rows.append([await bt("adm_back", cb="adm:menu")])
        return await adm_show(cq, "<b>Цены и курсы</b>\nВыберите параметр:", kb(*rows))
    if act == "cf":
        if a1 == "star_presets":
            cur = ", ".join(str(x) for x in await cfg_get("star_presets"))
            return await ask(cq, state, "cfgl", a1,
                             f"🔢 Варианты звёзд через запятую, например:\n<code>50, 100, 200, 500</code>\nСейчас: {cur}")
        cur = await cfg_get(a1)
        return await ask(cq, state, "cfg", a1, f"{CFG_TITLES[a1]}\nСейчас: <b>{cur}</b>\n\nПришлите новое число.")

    # ----- накрутка -----
    if act == "boost":
        return await adm_show(cq, *(await boost_admin_view()))
    if act == "bsv_n":
        await state.set_state(BoostAdminS.svc)
        return await show_prompt(cq, state, "Введите название сервиса, например «Instagram».",
                                 await cancel_kb("adm:boost"))
    if act == "bsv":
        return await adm_show(cq, *(await boost_items_admin_view(int(a1))))
    if act == "bsv_d":
        await run("UPDATE boost_services SET active=0 WHERE id=?", (int(a1),))
        return await adm_show(cq, *(await boost_admin_view()))
    if act == "bit_n":
        await state.set_state(BoostAdminS.it_name)
        await state.update_data(sid=int(a1))
        return await show_prompt(cq, state, "Введите название услуги, например «Подписчики».",
                                 await cancel_kb("adm:boost"))
    if act == "bit":
        it = await q1("SELECT * FROM boost_items WHERE id=?", (int(a1),))
        if not it:
            return await adm_show(cq, *(await boost_admin_view()))
        return await adm_show(
            cq, f"<b>{e(it['name'])}</b>\n{money(it['per1000'])} за 1000 · {it['min_qty']}–{it['max_qty']}\n{e(it['descr'])}",
            kb([await bt("adm_del", cb=f"adm:bit_d:{it['id']}")],
               [await bt("adm_back", cb=f"adm:bsv:{it['service_id']}")]),
        )
    if act == "bit_d":
        it = await q1("SELECT * FROM boost_items WHERE id=?", (int(a1),))
        await run("UPDATE boost_items SET active=0 WHERE id=?", (int(a1),))
        if it:
            return await adm_show(cq, *(await boost_items_admin_view(it["service_id"])))
        return await adm_show(cq, *(await boost_admin_view()))

    # ----- аккаунты -----
    if act == "acc":
        return await adm_show(cq, *(await acc_admin_view()))
    if act == "acc_n":
        await state.set_state(AccS.number)
        return await show_prompt(cq, state, "📱 <b>Шаг 1/3</b>\nВведите номер аккаунта, например +79991234567.",
                                 await cancel_kb())
    if act == "ac":
        if await state.get_state() != AccS.country.state:
            return await adm_show(cq, "Начните добавление аккаунта заново.", await adm_kb_home())
        country = COUNTRIES[int(a1)]
        await state.update_data(country=country)
        await state.set_state(AccS.price)
        return await show_prompt(cq, state,
                                 f"📱 <b>Шаг 3/3</b>\nСтрана: <b>{country}</b>\nВведите цену, например 1500.",
                                 await cancel_kb())
    if act == "acc_d":
        a = await q1(f"SELECT * FROM accounts WHERE id=? AND {free_clause('account')}", (int(a1),))
        if a:
            await run("DELETE FROM accounts WHERE id=?", (int(a1),))
        return await adm_show(cq, *(await acc_admin_view()))

    # ----- промокоды -----
    if act == "pro":
        rows = [[ab(f"{p['code']} −{p['percent']}% ({p['used']}/{p['max_uses']})", "adm:pro"),
                 await bt("adm_del", cb=f"adm:pr_d:{p['code']}")]
                for p in await qall("SELECT * FROM promos ORDER BY code")]
        rows.append([await bt("adm_add", cb="adm:pr_n")])
        rows.append([await bt("adm_back", cb="adm:menu")])
        return await adm_show(cq, "<b>Промокоды</b>", kb(*rows))
    if act == "pr_n":
        return await ask(cq, state, "promo", "",
                         "🎟 <b>Новый промокод</b>\n\nФормат: <code>КОД | скидка % | лимит | срок в днях</code>\n"
                         "<blockquote>Срок 0 — бессрочно.</blockquote>")
    if act == "pr_d":
        await run("DELETE FROM promos WHERE code=?", (a1,))
        return await adm_show(cq, "🗑 Промокод удалён.", kb([await bt("adm_back", cb="adm:pro")]))

    # ----- подписка -----
    if act == "chn":
        return await adm_show(cq, *(await channels_admin_view()))
    if act == "chn_n":
        await state.set_state(ChannelS.add)
        return await show_prompt(cq, state,
                                 "📢 Пришлите @username канала или ссылку t.me/username.\n"
                                 "<blockquote>Канал публичный, бот — его администратор.</blockquote>",
                                 await cancel_kb("adm:chn"))
    if act == "chn_d":
        chans = [c for c in await get_channels() if c["username"].lstrip("@") != a1]
        await kset("channels", chans)
        return await adm_show(cq, *(await channels_admin_view()))

    # ----- настройки -----
    if act == "set":
        return await adm_show(cq, "⚙️ <b>Настройки</b>", kb(
            [await bt("set_pay", cb="adm:x:pay_details")],
            [await bt("set_gram", cb="adm:x:gram_wallet")],
            [await bt("set_contact", cb="adm:x:support_user")],
            [await bt("set_rules", cb="adm:x:rules_url")],
            [await bt("set_acct", cb="adm:x:acc_type")],
            [await bt("adm_back", cb="adm:menu")],
        ))
    if act == "x":
        hint = {
            "pay_details": "Реквизиты для оплаты (можно HTML).",
            "gram_wallet": "Адрес GRAM-кошелька.",
            "support_user": "Username контакта, например @acxa_1.",
            "rules_url": "Ссылка https://… или «-», чтобы убрать кнопку.",
            "acc_type": "Тип аккаунта, например: обычный аккаунт.",
        }.get(a1, "Новое значение.")
        return await ask(cq, state, "setting", a1, f"⚙️ <b>Настройка</b>\n{hint}")

    # ----- статистика и рассылка -----
    if act == "stat":
        return await adm_show(cq, await stats_text(), kb([await bt("adm_back", cb="adm:menu")]))
    if act == "bc":
        return await ask(cq, state, "broadcast", "",
                         "📣 <b>Рассылка</b>\n\nПришлите сообщение, оно уйдёт всем пользователям бота.\n"
                         "<blockquote>Поддерживаются жирный, курсив, цитата и премиум-эмодзи.</blockquote>")

    # ----- заказы -----
    if act == "ord":
        rows = [[ab(f"#{o['id']:04d} · {KIND_TITLES.get(o['cat'], '')} · {STATUS[o['status']]}", f"adm:o:{o['id']}")]
                for o in await qall("SELECT * FROM orders ORDER BY id DESC LIMIT 15")]
        rows.append([await bt("adm_back", cb="adm:menu")])
        return await adm_show(cq, "<b>Последние заказы</b>", kb(*rows))
    if act == "o":
        o = await q1("SELECT * FROM orders WHERE id=?", (int(a1),))
        if not o:
            return await adm_show(cq, "Заказ не найден.", kb([await bt("adm_back", cb="adm:ord")]))
        text = (f"<b>Заказ #{o['id']:04d}</b> · {KIND_TITLES.get(o['cat'], o['cat'])}\n"
                f"Покупатель: <code>{o['uid']}</code>\n{e(o['title'])} · {money(o['price'])}\n"
                f"Получатель / ссылка: {e(o['target'])}\nПромокод: {e(o['promo'] or '—')}\n"
                f"Статус: <b>{STATUS[o['status']]}</b>\nСоздан: {fmt_dt(o['created'])}")
        rows = []
        if o["status"] == "awaiting":
            rows.append([await bt("adm_ok", cb=f"adm:ok:{o['id']}"), await bt("adm_no", cb=f"adm:no:{o['id']}")])
        if o["receipt"]:
            rows.append([await bt("adm_receipt", cb=f"adm:rc:{o['id']}")])
        if o["cat"] == "account":
            if o["status"] == "paid":
                rows.append([await bt("adm_fin", cb=f"adm:fin:{o['id']}")])
            elif o["status"] == "finishing":
                rows.append([await bt("adm_out", cb=f"adm:out:{o['id']}")])
        elif o["status"] in ("paid", "processing"):
            rows.append([await bt("adm_done", cb=f"adm:os:{o['id']}:completed")])
        if o["status"] not in ("completed", "cancelled"):
            rows.append([await bt("adm_cancel_order", cb=f"adm:os:{o['id']}:cancelled")])
        rows.append([await bt("adm_back", cb="adm:ord")])
        return await adm_show(cq, text, kb(*rows))
    if act == "fin":
        await set_status(int(a1), "finishing", notify_user=False)
        return await adm_show(
            cq, f"Заказ #{int(a1):04d}: код выдан. Когда подтвердите выход из аккаунта, нажмите ниже.",
            kb([await bt("adm_out", cb=f"adm:out:{a1}")], [await bt("adm_back", cb=f"adm:o:{a1}")]),
        )
    if act == "out":
        await set_status(int(a1), "completed")
        return await adm_show(cq, f"Заказ #{int(a1):04d} завершён. Аккаунт убран из каталога, покупатель уведомлён.",
                              kb([await bt("adm_back", cb="adm:ord")]))
    if act == "rc":
        o = await q1("SELECT * FROM orders WHERE id=?", (int(a1),))
        if o and o["receipt"]:
            kind, fid = o["receipt"].split(":", 1)
            if kind == "photo":
                await BOT.send_photo(ADMIN_ID, fid, caption=f"Чек #{int(a1):04d}")
            else:
                await BOT.send_document(ADMIN_ID, fid, caption=f"Чек #{int(a1):04d}")
        return
    if act == "ok":
        o = await q1("SELECT * FROM orders WHERE id=?", (int(a1),))
        if not o:
            return await adm_show(cq, "Заказ не найден.", kb([await bt("adm_back", cb="adm:ord")]))
        if await item_taken(o):
            return await adm_show(
                cq, f"⚠️ Заказ #{int(a1):04d} не подтверждён: товар уже продан или занят другим оплаченным заказом.",
                kb([await bt("adm_no", cb=f"adm:no:{a1}")], [await bt("adm_back", cb="adm:ord")]),
            )
        await set_status(int(a1), "paid")
        return await adm_show(cq, f"✅ Оплата заказа #{int(a1):04d} подтверждена. Покупатель уведомлён.",
                              kb([await bt("adm_back", cb=f"adm:o:{a1}")]))
    if act == "no":
        o = await q1("SELECT * FROM orders WHERE id=?", (int(a1),))
        if o:
            await run("UPDATE orders SET status='pending', receipt=NULL, updated=? WHERE id=?", (now_iso(), int(a1)))
            await notify(o["uid"], "rejected", id=f"{int(a1):04d}", admin=ADMIN_USERNAME)
        return await adm_show(cq, "❌ Чек отклонён. Покупатель может отправить новый.",
                              kb([await bt("adm_back", cb="adm:ord")]))
    if act == "os":
        await set_status(int(a1), a2)
        return await adm_show(cq, f"Статус заказа #{int(a1):04d}: {STATUS[a2]}. Покупатель уведомлён.",
                              kb([await bt("adm_back", cb="adm:ord")]))


# ---------- ввод значений админа (каждый шаг — то же сообщение) ----------

@router.message(ChannelS.add, F.text, F.from_user.id == ADMIN_ID)
async def channel_add(m: Message, state: FSMContext):
    uname = parse_channel(m.text or "")
    if not uname:
        return await edit_prompt(m, state, "⚠️ Укажите @username или ссылку t.me/username.",
                                 await cancel_kb("adm:chn"), keep=True)
    try:
        chat = await BOT.get_chat(uname)
    except Exception as exc:
        log.warning("get_chat %s: %s", uname, exc)
        return await edit_prompt(m, state, "⚠️ Канал не найден. Проверьте, что он публичный.",
                                 await cancel_kb("adm:chn"), keep=True)
    try:
        me = await BOT.get_me()
        member = await BOT.get_chat_member(chat.id, me.id)
        if member.status not in ("administrator", "creator"):
            raise ValueError("bot is not admin")
    except Exception:
        return await edit_prompt(m, state, f"⚠️ Бот не администратор в {uname}. Добавьте бота админом.",
                                 await cancel_kb("adm:chn"), keep=True)
    channels = await get_channels()
    if any(c["username"].lower() == uname.lower() for c in channels):
        await edit_prompt(m, state, "Этот канал уже в списке.", kb([await bt("adm_back", cb="adm:chn")]))
    else:
        channels.append({"username": uname, "title": chat.title or uname})
        await kset("channels", channels)
        await edit_prompt(m, state, f"✅ {e(chat.title or uname)} добавлен в обязательную подписку.",
                          kb([await bt("adm_back", cb="adm:chn")]))
    await state.clear()


@router.message(AccS.number, F.text, F.from_user.id == ADMIN_ID)
async def acc_number_input(m: Message, state: FSMContext):
    number = re.sub(r"[\s-]", "", m.text or "")
    if not re.fullmatch(r"\+?\d{7,15}", number):
        return await edit_prompt(m, state, "⚠️ Введите номер, например +79991234567.", await cancel_kb(), keep=True)
    if await q1("SELECT 1 FROM accounts WHERE number=?", (number,)):
        return await edit_prompt(m, state, "⚠️ Такой номер уже есть в продаже.", await cancel_kb(), keep=True)
    await state.update_data(number=number)
    await state.set_state(AccS.country)
    rows = [[ab(name, f"adm:ac:{i}")] for i, name in enumerate(COUNTRIES)]
    rows.append([await bt("adm_cancel", cb="adm:menu")])
    await edit_prompt(m, state, "📱 <b>Шаг 2/3</b>\nВыберите страну:", kb(*rows), keep=True)


@router.message(AccS.country, F.from_user.id == ADMIN_ID)
async def acc_country_wait(m: Message, state: FSMContext):
    await edit_prompt(m, state, "Выберите страну кнопкой ниже.", await cancel_kb(), keep=True)


@router.message(AccS.price, F.text, F.from_user.id == ADMIN_ID)
async def acc_price(m: Message, state: FSMContext):
    try:
        price = float(m.text.replace(" ", "").replace(",", "."))
        if price < 0:
            raise ValueError
    except ValueError:
        return await edit_prompt(m, state, "⚠️ Введите цену числом, например 1500.", await cancel_kb(), keep=True)
    d = await state.get_data()
    await run(
        "INSERT INTO accounts(country, price, number, status, created) VALUES(?,?,?,'available',?)",
        (d["country"], price, d["number"], now_iso()),
    )
    await edit_prompt(m, state, f"✅ Аккаунт · {d['country']} · {d['number']} добавлен в продажу.",
                      await adm_kb_home())
    await state.clear()


@router.message(BoostAdminS.svc, F.text, F.from_user.id == ADMIN_ID)
async def boost_svc_name(m: Message, state: FSMContext):
    name = (m.text or "").strip()
    if not 2 <= len(name) <= 40:
        return await edit_prompt(m, state, "⚠️ Название от 2 до 40 символов.", await cancel_kb("adm:boost"), keep=True)
    await run("INSERT INTO boost_services(name) VALUES(?)", (name,))
    await edit_prompt(m, state, f"✅ Сервис «{e(name)}» добавлен.", kb([await bt("adm_back", cb="adm:boost")]))
    await state.clear()


@router.message(BoostAdminS.it_name, F.text, F.from_user.id == ADMIN_ID)
async def boost_it_name(m: Message, state: FSMContext):
    await state.update_data(it_name=(m.text or "").strip())
    await state.set_state(BoostAdminS.it_price)
    await edit_prompt(m, state, "Цена за 1000 штук, например 150.", await cancel_kb("adm:boost"), keep=True)


@router.message(BoostAdminS.it_price, F.text, F.from_user.id == ADMIN_ID)
async def boost_it_price(m: Message, state: FSMContext):
    try:
        price = float(m.text.replace(" ", "").replace(",", "."))
        if price <= 0:
            raise ValueError
    except ValueError:
        return await edit_prompt(m, state, "⚠️ Введите цену числом, например 150.", await cancel_kb("adm:boost"), keep=True)
    await state.update_data(it_price=price)
    await state.set_state(BoostAdminS.it_min)
    await edit_prompt(m, state, "Минимальное количество, например 100.", await cancel_kb("adm:boost"), keep=True)


@router.message(BoostAdminS.it_min, F.text, F.from_user.id == ADMIN_ID)
async def boost_it_min(m: Message, state: FSMContext):
    try:
        mn = int(m.text.strip())
        if mn < 1:
            raise ValueError
    except ValueError:
        return await edit_prompt(m, state, "⚠️ Введите целое число, например 100.", await cancel_kb("adm:boost"), keep=True)
    await state.update_data(it_min=mn)
    await state.set_state(BoostAdminS.it_max)
    await edit_prompt(m, state, "Максимальное количество, например 10000.", await cancel_kb("adm:boost"), keep=True)


@router.message(BoostAdminS.it_max, F.text, F.from_user.id == ADMIN_ID)
async def boost_it_max(m: Message, state: FSMContext):
    d = await state.get_data()
    try:
        mx = int(m.text.strip())
        if mx < d["it_min"]:
            raise ValueError
    except ValueError:
        return await edit_prompt(m, state, "⚠️ Максимум должен быть не меньше минимума.",
                                 await cancel_kb("adm:boost"), keep=True)
    await run(
        "INSERT INTO boost_items(service_id, name, per1000, min_qty, max_qty, descr) VALUES(?,?,?,?,?,'')",
        (d["sid"], d["it_name"], d["it_price"], d["it_min"], mx),
    )
    await edit_prompt(m, state, f"✅ Услуга «{e(d['it_name'])}» добавлена.",
                      kb([await bt("adm_back", cb=f"adm:bsv:{d['sid']}")]))
    await state.clear()


async def admin_apply(act: str, key: str, m: Message) -> str:
    """Применяет ввод админа и возвращает текст результата. Ошибки ввода — ValueError."""
    if act == "text":
        if not (m.text or m.caption):
            raise ValueError("Отправьте текст.")
        s = await get_screen(key)
        s["html"] = m.html_text
        await set_screen(key, s)
        await show(m.chat.id, key)
        return "✅ Текст сохранён. Выше предпросмотр."

    if act == "media":
        md = media_of(m)
        if not md:
            raise ValueError("Это не медиа. Пришлите фото, видео, GIF, файл, аудио, голосовое, кружок или стикер.")
        s = await get_screen(key)
        s["media"] = md
        if m.caption:
            s["html"] = m.html_text
        await set_screen(key, s)
        await show(m.chat.id, key)
        return "✅ Медиа сохранено. Выше предпросмотр."

    if act == "btn":
        if not m.text:
            raise ValueError("Пришлите текст кнопки.")
        text, icon = strip_custom(m)
        x = await kget(f"btn:{key}", {})
        x["text"], x["icon"] = text, icon
        await kset(f"btn:{key}", x)
        return "✅ Текст кнопки сохранён."

    if act == "layout":
        layout = []
        for line in (m.text or "").splitlines():
            keys = line.replace(",", " ").split()
            if not keys:
                continue
            bad = [k for k in keys if k not in MENU_KEYS]
            if bad:
                raise ValueError(f"Неизвестные ключи: {', '.join(bad)}")
            layout.append(keys)
        if not layout:
            raise ValueError("Раскладка пустая.")
        await kset("layout", layout)
        return "✅ Раскладка сохранена. Покупатели увидят её после /start."

    if act == "cfg":
        value = float((m.text or "").replace(" ", "").replace(",", "."))
        if value < 0:
            raise ValueError("Число не может быть отрицательным.")
        await cfg_set(key, value)
        return "✅ Значение сохранено."

    if act == "cfgl":
        nums = [int(x) for x in re.split(r"[,\s]+", (m.text or "").strip()) if x]
        if not 1 <= len(nums) <= 12 or any(n <= 0 for n in nums):
            raise ValueError("Укажите от 1 до 12 положительных чисел через запятую.")
        await cfg_set(key, sorted(set(nums)))
        return "✅ Варианты сохранены."

    if act == "setting":
        value = (m.html_text or "").strip()
        if key == "support_user":
            user = valid_username(value)
            if not user:
                raise ValueError("Укажите username контакта, например @acxa_1.")
            value = user
        elif key == "rules_url":
            if value == "-":
                value = ""
            elif not value.startswith("https://"):
                raise ValueError("Ссылка должна начинаться с https://")
        await kset(f"set:{key}", value)
        return "✅ Настройка сохранена."

    if act == "promo":
        parts = [x.strip() for x in (m.text or "").split("|")]
        if len(parts) != 4:
            raise ValueError("Формат: КОД | скидка % | лимит | срок в днях.")
        code, pct, mx, days = parts[0].upper(), int(parts[1]), int(parts[2]), int(parts[3])
        if not 1 <= pct <= 100:
            raise ValueError("Скидка должна быть от 1 до 100%.")
        expires = (now() + timedelta(days=days)).isoformat(timespec="seconds") if days > 0 else None
        try:
            await run("INSERT INTO promos(code, percent, max_uses, expires) VALUES(?,?,?,?)",
                      (code, pct, mx, expires))
        except sqlite3.IntegrityError:
            raise ValueError("Такой промокод уже есть.")
        return f"✅ Промокод {code} создан."

    if act == "broadcast":
        if not (m.text or m.caption):
            raise ValueError("Отправьте текст рассылки.")
        text = m.html_text
        users = await qall("SELECT id FROM users")
        sent = 0
        for u in users:
            try:
                await BOT.send_message(u["id"], text)
                sent += 1
            except Exception:
                pass
            await asyncio.sleep(0.05)
        return f"📣 Рассылка отправлена: <b>{sent}</b> из {len(users)}."

    raise ValueError("Неизвестное действие.")


@router.message(AdminS.wait, F.from_user.id == ADMIN_ID)
async def admin_input(m: Message, state: FSMContext):
    d = await state.get_data()
    try:
        result = await admin_apply(d["act"], d["key"], m)
    except (ValueError, IndexError) as exc:
        return await edit_prompt(m, state, f"⚠️ {e(exc)}\n\nПришлите значение ещё раз или нажмите «Отмена».",
                                 await cancel_kb(), keep=True)
    await edit_prompt(m, state, result, await adm_kb_home())
    await state.clear()


# ---------- запуск ----------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    handlers=[logging.StreamHandler(), logging.FileHandler("bot.log", encoding="utf-8")],
)


async def main() -> None:
    DB.executescript(SCHEMA)
    migrate()
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    log.info("Бот запущен")
    await dp.start_polling(BOT)


if __name__ == "__main__":
    asyncio.run(main())