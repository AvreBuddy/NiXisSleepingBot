import os
import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo
import gspread
from oauth2client.service_account import ServiceAccountCredentials
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, Router, F
from aiogram.types import Message, CallbackQuery, InputMediaPhoto, FSInputFile, BotCommand
from aiogram.filters import Command
from aiogram.enums import ParseMode, ChatAction
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.exceptions import TelegramBadRequest
import random

# Загрузка переменных окружения
load_dotenv()

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# --- КОНФИГУРАЦИЯ БОТА ---
BOT_TOKEN = os.getenv("BOT_TOKEN")
try:
    ADMIN_ID = int(os.getenv("ADMIN_ID", 0))
except (ValueError, TypeError):
    logger.error("ADMIN_ID в .env не является числом.")
    ADMIN_ID = 0 

GOOGLE_SHEET_NAME = os.getenv("GOOGLE_SHEET_NAME")
CREDENTIALS_FILE = "credentials.json"
MOSCOW_TZ = ZoneInfo("Europe/Moscow")
GSPREAD_CLIENT = None

# Инициализация бота и диспетчера
bot = Bot(token=BOT_TOKEN, parse_mode=ParseMode.HTML)
dp = Dispatcher()
router = Router()
dp.include_router(router)

# --- ГИБКИЕ ДАННЫЕ ДЛЯ КОНТЕНТА (ШАБЛОН) ---

# Шаблоны сообщений
MESSAGES = {
    "welcome_new": "<b>💬 Привет, {user_name}</b>!\n\n<b>🕴Я BOT MANAGER NiXa. \n\n✨Он спит, но я всё передам.\n\n💬Что ты хотел?</b>",
    "main_menu_prompt": "⏰ NiX в порядке, жрет пиццу...\n\n📋 Что ты хотел?", # <-- ВОССТАНОВЛЕНО
    # Сообщение подтверждения заказа
    "order_confirmation": "🔥 Заказ принят!\n\n✅ NiX проснётся и напишет\n📋 Пакет: {package}\n🆔 Твой ник и ID у него\n📵 Не пиши в личку — он спит\n\n💳 Оплата: карта 5536 9137 6902 2563 → NiX\n\n⏳ Статус заказа: NEW\n📅 Дата: {date}\n💰 Сумма: {price} ₽",
    "admin_notification": "🔥 ПРОСЫПАЙСЯ, ЛЕНТЯЙ!\nНовый заказ на {price}₽\nОт пользователя ID: {user_id}\nTg: {username}\nИмя: {first_name}\nПакет: {package}",
    "order_status": "📋 Статус вашего заказа: NEW\n⏳ Ваш заказ находится в очереди на обработку.\n📱NiX скоро с вами свяжется.\n\n💳 Оплата:\nT-Банк: 5536 9137 6902 2563 \nNiX",
    "access_denied": "У тебя нет доступа к этой команде.",
    "stats_error": "Ошибка получения статистики.",
    "photo_caption": "{caption}",
    "carousel_error": "Ошибка редактирования медиа: {error}",
    "message_delete_error": "Не удалось удалить текущее сообщение: {error}",
}

# Подписи к фотографиям в карусели ВИЗИТКИ (Файлы: 1.png, 2.png и т.д.)
CAROUSEL_CAPTIONS = [
    "NiX, просыпается после 12. Иногда после 15.",
    "Холодильник — главный спонсор дедлайнов.",
    "Пишет ботов на Python. Даже этот — пока жрал бутер.",
    "Делает бабки на лени. Умеет и тебе.",
    "Сделает тебе такого же и лучше. Жми заказать бота."
]
TOTAL_CAROUSEL_SLIDES = len(CAROUSEL_CAPTIONS)

# NEW: Саркастические приветствия для повторных визитов
SARCASTIC_GREETINGS = [
    "<b>👤 О, это снова ты, {user_name}! Неужели NiX не написал? Шокирован.</b>",
    "<b>👤 Возвращенец, {user_name}. Ну, здравствуй. Снова к нам?</b>",
    "<b>👤 Здравствуй, {user_name}. Надеюсь, ты успел поспать, пока NiX отдыхал.</b>",
    "<b>👤 {user_name}, ты выглядишь... ожидающим. Чем на этот раз могу послужить?</b>",
    "<b>👤 {user_name}. Я уж думал, ты нашёл нормального разработчика. Ан нет.</b>",
    "<b>👤 С возвращением, {user_name}. Мы тут без тебя скучали (нет).</b>",
    "<b>👤 Опять ты, {user_name}? Может, тебе просто стоит нажать 'Заказать', а не круги нарезать?</b>",
    "<b>👤 {user_name}, твоя настойчивость впечатляет. Давай, что там у тебя?</b>",
    "<b>👤 Ну что ж, {user_name}. Уверен, что тебе нужна помощь моей рукой?</b>",
    "<b>👤 Снова здравствуйте, {user_name}. Поразительное постоянство.</b>"
]

# NEW: Саркастические приветствия для проверки статуса заказа
SARCASTIC_STATUS_PROMPTS = [
    "<b>🧐 {user_name}, ты думаешь, что-то изменилось за последние 5 секунд?</b>",
    "<b>😴 Спи, {user_name}. Твой заказ в очереди. Очень длинной очереди.</b>",
    "<b>⏳ Расслабься, {user_name}. NiX не любит, когда его торопят. Особенно ты.</b>",
    "<b>📋 {user_name}, ты уже проверял? Да? Ну и что ты тут видишь?</b>",
    "<b>🤷‍♀️ {user_name}, я не NiX. Я не могу колдовать. Статус пока прежний.</b>",
    "<b>👀 {user_name}, хватит смотреть на меня. Посмотри лучше на статус ниже.</b>",
    "<b>🚶‍♂️ Пройдись, {user_name}. Сядь. Приляг. Может, тогда статус обновится.</b>",
    "<b>💸 {user_name}, статус 'NEW'. Если бы ты заплатил больше, было бы 'В РАБОТЕ'.</b>",
    "<b>📜 Статус, {user_name}, написан кровью. А может, просто ленивым почерком NiXа.</b>",
    "<b>⏰ {user_name}, нет. Он ещё не проснулся. Твое нетерпение не поможет.</b>",
    "<b>🤔 {user_name}, может, ты сам попробуешь написать себе бота, пока ждёшь?</b>",
    "<b>🌟 {user_name}, ты хочешь увидеть чудо? Чуда не будет. Читай статус.</b>",
    "<b>🚧 {user_name}, твой заказ ждет своего часа. И это не сегодня.</b>",
    "<b>🛎️ {user_name}, когда твой заказ будет готов, ты узнаешь. Не сомневайся.</b>",
    "<b>🧊 Замороженный статус для {user_name}. Придётся ждать, пока NiX оттает.</b>"
]

# Данные для карусели ПАКЕТОВ (Файлы: package_1.png, package_2.png и т.д.)
PACKAGE_SLIDES = {
    1: {
        "price_str": "5 000",
        "name": "Бот - нищета",
        "caption": "🦴 5 000 ₽\n\nДля нищих. Твой цифровой клон: визитка с фотоками.\n\nКак у меня — только с твоими фотками.\nСрок: 1 день.",
        "callback": "order_package:1" # <--- ИЗМЕНЕНО
    },
    2: {
        "price_str": "9 000",
        "name": "С еженедельными апдейтами",
        "caption": "🧊 9 000 ₽\n\nБаза + Google Sheets с лидами. NiX раз в неделю правит текст/фотки/.\n\n4 недели поддержки включено.\nТы спишь — бот свежий.",
        "callback": "order_package:2" # <--- ИЗМЕНЕНО
    },
    3: {
        "price_str": "15 000",
        "name": "Премиум с голосом",
        "caption": "✨15 000 ₽\n\nБаза + голосовые заказы (надиктовал — пришло).\n\nГолос в текст, логи в таблицу.\nАдаптирует для малого бизнеса.",
        "callback": "order_package:3" # <--- ИЗМЕНЕНО
    },
    4: {
        "price_str": "от 25 000",
        "name": "Кастом под тебя",
        "caption": "👑 от 25 000 ₽\n\nЛюбой фетишь, который ты придумал.\n\nПлатежи, CRM, рассылки, диалоги — всё будет.\nСрок обсуждаем.",
        "callback": "order_package:4" # <--- ИЗМЕНЕНО
    }
}
TOTAL_PACKAGES = len(PACKAGE_SLIDES)

# NEW: Имя файла для якоря Главного меню
MAIN_MENU_IMAGE_NAME = "maneg" 

# --- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ---

def format_rub(amount):
    """Форматирование числа с пробелом как разделителем тысяч"""
    return f"{amount:,.0f}".replace(",", " ")

# ИЗМЕНЕНО: Добавлен str|int для приема "maneg" или числа
def get_photo_path(name: int | str, prefix: str = ""):
    """
    Возвращает FSInputFile для реального файла или URL-заглушку.
    """
    filename = f"{prefix}{name}" if prefix else str(name)
    possible_paths = [f"./photos/{filename}{ext}" for ext in ['.png', '.jpg', '.jpeg']]
    
    photo_path = None
    for path in possible_paths:
        # Проверяем существование и что файл не пустой
        if os.path.exists(path) and os.path.getsize(path) > 0:
            photo_path = path
            break
                
    if photo_path:
        return FSInputFile(photo_path)
    else:
        # Запасной вариант с URL-заглушкой
        return f"https://via.placeholder.com/512?text={filename.capitalize()}"


def get_progress_indicator(current: int, total: int):
    """Возвращает индикатор прогресса (●○○)."""
    indicators = ['○'] * total
    indicators[current - 1] = '●'
    return "".join(indicators)


def get_main_menu_keyboard():
    """Создает клавиатуру для Главного меню."""
    keyboard = InlineKeyboardBuilder()
    # Основные разделы
    keyboard.button(text="👤 Кто такой NiX", callback_data="show_me")
    keyboard.button(text="💰 Разбудить NiXа за деньги", callback_data="wake_up")
    # Добавленный раздел
    keyboard.button(text="📋 Мой текущий заказ", callback_data="check_status") 
    keyboard.adjust(1)
    return keyboard.as_markup()

# ИЗМЕНЕНО: Использует MAIN_MENU_IMAGE_NAME и новую логику приветствия
async def send_main_menu(message_or_callback: Message | CallbackQuery, is_new_message: bool):
    """
    Отправляет или редактирует сообщение, чтобы показать Главное меню, 
    используя фото как якорь для плавного перехода.
    """
    
    if isinstance(message_or_callback, CallbackQuery):
        chat_id = message_or_callback.message.chat.id
        message_id = message_or_callback.message.message_id
    else:
        chat_id = message_or_callback.chat.id
        message_id = None # Для сообщений нет message_id в аргументе
        
    keyboard = get_main_menu_keyboard()
    # NEW: Используем новую константу для якоря Главного меню
    photo_anchor = get_photo_path(MAIN_MENU_IMAGE_NAME) 
    
    # 1. Всегда получаем имя пользователя
    user_name = message_or_callback.from_user.first_name or "путник"
    
    # Формирование подписи
    if is_new_message:
        # Для /start (Первый раз)
        caption = MESSAGES["welcome_new"].format(user_name=user_name)
    else:
        # ИЗМЕНЕНИЕ: Используем случайное саркастичное приветствие при возвращении в меню
        # 1. Выбираем случайное приветствие
        sarcastic_greeting_template = random.choice(SARCASTIC_GREETINGS)
        # 2. Форматируем его с именем пользователя
        greeting = sarcastic_greeting_template.format(user_name=user_name)
        # 3. Добавляем основной промт
        caption = greeting + "\n\n" + MESSAGES["main_menu_prompt"]
    
    try:
        if is_new_message or message_id is None:
             # /start или Fallback: отправляем новое сообщение
            await bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
            await bot.send_photo(
                chat_id=chat_id,
                photo=photo_anchor,
                caption=caption,
                reply_markup=keyboard
            )
            
        elif message_id is not None:
            # Плавный переход с помощью edit_media
            await bot.edit_message_media(
                chat_id=chat_id,
                message_id=message_id,
                media=InputMediaPhoto(media=photo_anchor, caption=caption),
                reply_markup=keyboard
            )

    except Exception as e:
        logger.warning(f"Ошибка редактирования сообщения в Главное меню ({e}). Отправка нового сообщения.")
        # Fallback (отправка нового сообщения в случае сбоя редактирования)
        await bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
        await bot.send_photo(
            chat_id=chat_id,
            photo=photo_anchor,
            caption=caption,
            reply_markup=keyboard
        )

# --- РАБОТА С GOOGLE SHEETS (НЕ ИЗМЕНЕНА) ---

def get_gspread_client():
    """Инициализация и возврат клиента gspread"""
    global GSPREAD_CLIENT
    if GSPREAD_CLIENT is None:
        try:
            if not os.path.exists(CREDENTIALS_FILE):
                logger.error(f"Файл учетных данных {CREDENTIALS_FILE} не найден")
                return None
            scope = ["https://spreadsheets.google.com/feeds", "https://www.googleapis.com/auth/drive"]
            creds = ServiceAccountCredentials.from_json_keyfile_name(CREDENTIALS_FILE, scope)
            GSPREAD_CLIENT = gspread.authorize(creds)
            logger.info("Клиент gspread успешно инициализирован")
        except Exception as e:
            logger.error(f"Ошибка инициализации клиента gspread: {e}")
            return None
    return GSPREAD_CLIENT

def initialize_sheet():
    """Добавление заголовков в Google Таблицу, если она пустая"""
    try:
        client = get_gspread_client()
        if client is None: return
        sheet = client.open(GOOGLE_SHEET_NAME).sheet1
        if not sheet.row_values(1):
            sheet.append_row(["Дата", "Время", "Username", "ID", "Имя", "Пакет/Действие", "Цена", "Статус"])
            logger.info("Successfully initialized sheet with headers")
    except Exception as e:
        logger.error(f"Error initializing sheet: {e}")

def log_to_sheet(data):
    """Логирование данных в Google Таблицу"""
    try:
        client = get_gspread_client()
        if client is None: return
        sheet = client.open(GOOGLE_SHEET_NAME).sheet1
        sheet.append_row(data)
        logger.info(f"Logged to sheet: {data}")
    except Exception as e:
        logger.error(f"Error logging to sheet: {e}")

def get_stats_from_sheet():
    """Получение статистики из Google Таблицы"""
    try:
        client = get_gspread_client()
        if client is None: return None
        sheet = client.open(GOOGLE_SHEET_NAME).sheet1
        records = sheet.get_all_records()
        total_visits = 0
        total_orders = 0
        new_orders = 0
        new_orders_amount = 0
        
        for record in records:
            if record.get('Пакет/Действие') == 'зашёл':
                total_visits += 1
            elif record.get('Статус') == 'NEW':
                total_orders += 1
                new_orders += 1
                try:
                    price_str = str(record.get('Цена', '0'))
                    price_clean = ''.join(filter(str.isdigit, price_str))
                    if price_clean:
                        new_orders_amount += int(price_clean)
                except:
                    pass
        
        return {
            'total_visits': total_visits,
            'total_orders': total_orders,
            'new_orders': new_orders,
            'new_orders_amount': new_orders_amount
        }
    except Exception as e:
        logger.error(f"Error getting stats from sheet: {e}")
        return None

def get_sheet_id():
    """Получение ID Google Таблицы"""
    try:
        client = get_gspread_client()
        if client is None: return "ID_НЕ_НАЙДЕН_БРАТ"
        sheet = client.open(GOOGLE_SHEET_NAME)
        return sheet.id
    except:
        return "ID_НЕ_НАЙДЕН_БРАТ"


# --- ОБРАБОТЧИКИ TELEGRAM ---

# Start command handler
@router.message(Command("start"))
async def cmd_start(message: Message):
    
    # Логирование посещения (неблокирующее)
    now = datetime.now(MOSCOW_TZ)
    user_data = [
        now.strftime("%d.%m.%Y"),
        now.strftime("%H:%M"),
        message.from_user.username or "",
        str(message.from_user.id),
        message.from_user.first_name or "",
        "зашёл",
        "",
        ""
    ]
    await asyncio.to_thread(log_to_sheet, user_data)
    
    # Используем новую функцию для отправки меню
    await send_main_menu(message, is_new_message=True)


# Обработчик callback-запроса show_me - Реализация карусели ВИЗИТКИ
@router.callback_query(F.data == "show_me")
async def callback_show_me(callback: CallbackQuery):
    await callback.answer()
    
    # Редактируем сообщение вместо удаления/отправки
    current_index = 1
    photo = get_photo_path(current_index)
    progress = get_progress_indicator(current_index, TOTAL_CAROUSEL_SLIDES)
    caption = MESSAGES["photo_caption"].format(caption=CAROUSEL_CAPTIONS[current_index - 1])
    
    # Создание клавиатуры
    keyboard = InlineKeyboardBuilder()
    
    # Кнопки навигации и прогресс (круговая прокрутка)
    keyboard.button(text="←", callback_data="carousel_prev:1") 
    keyboard.button(text=progress, callback_data="carousel_dummy")
    keyboard.button(text="→", callback_data="carousel_next:1")
    
    # Кнопки действий 
    keyboard.button(text="💰 Заказать бота", callback_data="wake_up")
    keyboard.button(text="🏠 Главное меню", callback_data="back_to_menu")
    
    keyboard.adjust(3, 1, 1)
    
    await callback.message.edit_media(
        media=InputMediaPhoto(media=photo, caption=caption),
        reply_markup=keyboard.as_markup()
    )


# Обработчики навигации карусели ВИЗИТКИ
async def handle_carousel_navigation(callback: CallbackQuery, direction: str):
    await callback.answer()
    
    current_index = int(callback.data.split(":")[1])
    
    if direction == "next":
        next_index = (current_index % TOTAL_CAROUSEL_SLIDES) + 1
    else: # direction == "prev"
        next_index = ((current_index - 2) % TOTAL_CAROUSEL_SLIDES) + 1
        
    photo = get_photo_path(next_index)
    progress = get_progress_indicator(next_index, TOTAL_CAROUSEL_SLIDES)
    caption = MESSAGES["photo_caption"].format(caption=CAROUSEL_CAPTIONS[next_index - 1])
    
    keyboard = InlineKeyboardBuilder()
    
    # Круговая прокрутка
    keyboard.button(text="←", callback_data=f"carousel_prev:{next_index}")
    keyboard.button(text=progress, callback_data="carousel_dummy")
    keyboard.button(text="→", callback_data=f"carousel_next:{next_index}")
    
    keyboard.button(text="💰 Заказать бота", callback_data="wake_up")
    keyboard.button(text="🏠 Главное меню", callback_data="back_to_menu")
    
    keyboard.adjust(3, 1, 1)
    
    try:
        await callback.message.edit_media(
            media=InputMediaPhoto(media=photo, caption=caption),
            reply_markup=keyboard.as_markup()
        )
    except TelegramBadRequest as e: # <--- ИСПОЛЬЗУЕМ КОНКРЕТНОЕ ИСКЛЮЧЕНИЕ
        # Логируем, но не отвечаем, если это "Message is not modified"
        if "message is not modified" in str(e).lower():
            logger.debug(f"Media not modified: {e}")
            await callback.answer() # Просто закрываем индикатор загрузки
        else:
            logger.error(MESSAGES["carousel_error"].format(error=e))
            # Сообщаем пользователю о проблеме
            await callback.answer("Ошибка обновления карусели. Попробуйте вернуться в меню.")
    except Exception as e:
        logger.error(MESSAGES["carousel_error"].format(error=e))
        await callback.answer("Неизвестная ошибка карусели.")
        

@router.callback_query(F.data.startswith("carousel_next:"))
async def carousel_next(callback: CallbackQuery):
    await handle_carousel_navigation(callback, "next")

@router.callback_query(F.data.startswith("carousel_prev:"))
async def carousel_prev(callback: CallbackQuery):
    await handle_carousel_navigation(callback, "prev")

# --- Обработчик перехода к карусели ПАКЕТОВ (wake_up) ---
@router.callback_query(F.data == "wake_up")
async def callback_wake_up(callback: CallbackQuery):
    await callback.answer()
    
    # Плавный переход с помощью edit_media
    await handle_package_carousel_navigation(callback, direction="start", index=1)


# --- Обработчики карусели ПАКЕТОВ ---

async def handle_package_carousel_navigation(callback: CallbackQuery, direction: str, index=None):
    await callback.answer()
    
    if index:
        # Это начальный вызов (из wake_up)
        next_index = index
    else:
        # Это навигация
        current_index = int(callback.data.split(":")[1])
        if direction == "next":
            next_index = (current_index % TOTAL_PACKAGES) + 1
        else: # direction == "prev"
            next_index = ((current_index - 2) % TOTAL_PACKAGES) + 1
        
    package_data = PACKAGE_SLIDES[next_index]
    
    # Получение пути к фото (используем префикс 'package_')
    photo = get_photo_path(next_index, prefix="package_")
    
    # Индикаторы прогресса
    progress = get_progress_indicator(next_index, TOTAL_PACKAGES)
    
    # Создание клавиатуры
    keyboard = InlineKeyboardBuilder()
    
    # Круговая прокрутка
    keyboard.button(text="←", callback_data=f"package_prev:{next_index}")
    keyboard.button(text=progress, callback_data="carousel_dummy")
    keyboard.button(text="→", callback_data=f"package_next:{next_index}")
        
    # Кнопка действия (Заказать)
    keyboard.button(
        text=f"✅ Заказать за {package_data['price_str']} ₽", 
        callback_data=package_data['callback']
    )
    
    # Кнопка возврата
    keyboard.button(text="🏠 Главное меню", callback_data="back_to_menu")
    
    keyboard.adjust(3, 1, 1) 
    
    try:
        # Редактируем медиа для плавного перехода
        await callback.message.edit_media(
            media=InputMediaPhoto(media=photo, caption=package_data["caption"]),
            reply_markup=keyboard.as_markup()
        )
    except TelegramBadRequest as e: # <--- ИСПОЛЬЗУЕМ КОНКРЕТНОЕ ИСКЛЮЧЕНИЕ
        # Логируем, но не отвечаем, если это "Message is not modified"
        if "message is not modified" in str(e).lower():
            logger.debug(f"Media not modified: {e}")
            await callback.answer() # Просто закрываем индикатор загрузки
        else:
            logger.error(f"Ошибка редактирования карусели пакетов. Отправляем новое сообщение: {e}")
            # Сообщаем пользователю о проблеме
            await callback.answer("Ошибка обновления карусели пакетов. Попробуйте вернуться в меню.")
            # Запасной вариант на случай, если edit_media не сработало
            await callback.message.answer_photo(
                photo=photo,
                caption=package_data["caption"],
                reply_markup=keyboard.as_markup()
            )
    except Exception as e:
        logger.error(f"Ошибка редактирования карусели пакетов. Отправляем новое сообщение: {e}")
        await callback.answer("Неизвестная ошибка карусели пакетов.")
        # Запасной вариант на случай, если edit_media не сработало
        await callback.message.answer_photo(
            photo=photo,
            caption=package_data["caption"],
            reply_markup=keyboard.as_markup()
        )


@router.callback_query(F.data.startswith("package_next:"))
async def carousel_package_next(callback: CallbackQuery):
    await handle_package_carousel_navigation(callback, "next")

@router.callback_query(F.data.startswith("package_prev:"))
async def carousel_package_prev(callback: CallbackQuery):
    await handle_package_carousel_navigation(callback, "prev")

# Заглушка
@router.callback_query(F.data == "carousel_dummy")
async def carousel_dummy(callback: CallbackQuery):
    await callback.answer()


# --- Обработчики ЗАКАЗА из карусели ---

async def process_order(callback: CallbackQuery, package_name: str, price: str):
    
    now = datetime.now(MOSCOW_TZ)
    date_str = now.strftime("%d.%m.%Y")
    time_str = now.strftime("%H:%M")
    
    username = callback.from_user.username if callback.from_user.username else "нет username"
    first_name = callback.from_user.first_name if callback.from_user.first_name else "нет имени"
    user_id = callback.from_user.id
    
    order_data = [date_str, time_str, username, str(user_id), first_name, package_name, price, "NEW"]
    
    await bot.send_chat_action(chat_id=callback.message.chat.id, action=ChatAction.TYPING)

    try:
        await asyncio.to_thread(log_to_sheet, order_data)
        logger.info(f"Processing order: {package_name}, {price} for user @{username} (ID: {user_id})")
    except Exception as e:
        logger.error(f"FATAL: Google Sheet logging failed. Error: {e}")
        
    confirmation_message = MESSAGES["order_confirmation"].format(
        date=date_str,
        price=price,
        package=package_name  
    )
    
    action_keyboard = InlineKeyboardBuilder()
    action_keyboard.button(text="📋 Посмотреть статус заказа", callback_data="check_status")
    action_keyboard.button(text="🏠 Главное меню", callback_data="back_to_menu")
    action_keyboard.adjust(1, 1)
    
    # NEW: Используем якорь Главного меню (maneg.png) для консистентности
    photo_anchor = get_photo_path(MAIN_MENU_IMAGE_NAME)
    
    try:
        # 2. Редактируем текущее сообщение (карусель пакетов)
        await callback.message.edit_media(
            media=InputMediaPhoto(media=photo_anchor, caption=confirmation_message),
            reply_markup=action_keyboard.as_markup()
        )
    except Exception as e:
        logger.error(f"Ошибка редактирования сообщения для подтверждения заказа: {e}. Отправка нового сообщения.")
        # Fallback: отправляем новое сообщение, если редактирование не удалось
        await callback.message.answer_photo(
            photo=photo_anchor,
            caption=confirmation_message,
            reply_markup=action_keyboard.as_markup()
        )
    
    await send_admin_notification(callback.from_user, package_name, price)


async def send_admin_notification(user, package_name: str, price: str):
    
    if not ADMIN_ID:
        logger.error("ADMIN_ID is not set or is 0.")
        return
    
    # 1. Безопасное форматирование цены
    price_formatted = price # Начинаем с исходной строки
    try:
        # Преобразуем строку цены в число и форматируем, чтобы получить "9 000"
        price_clean_str = ''.join(filter(str.isdigit, price))
        if price_clean_str:
            price_formatted = format_rub(int(price_clean_str))
    except Exception as e:
        logger.error(f"Ошибка форматирования цены '{price}': {e}. Используем исходную цену.")
        # price_formatted останется исходной строкой
        
    # NEW: Более устойчивое получение имени и юзернейма
    username = user.username if user.username else "не указан"
    # Используем get_full_name() или first_name. Если оба пустые, то "нет имени".
    first_name = user.full_name.split()[0] if user.full_name else (user.first_name if user.first_name else "нет имени")
    user_id = user.id
    
    # 2. Основной блок отправки уведомления
    try:
        admin_message = MESSAGES["admin_notification"].format(
            price=price_formatted,
            user_id=user_id, 
            username=username, 
            first_name=first_name, 
            package=package_name
        )
        
        # Кнопка для связи с пользователем
        admin_kb = InlineKeyboardBuilder()
        admin_kb.button(text="Написать ему", url=f"tg://user?id={user_id}")
        
        await bot.send_message(chat_id=ADMIN_ID, text=admin_message, reply_markup=admin_kb.as_markup())
        logger.info(f"Admin notification sent successfully to admin ID: {ADMIN_ID}")
        
    # 3. Блок сбоя (Fallback)
    except Exception as e:
        # Логируем ошибку, которая вызвала переход в Fallback
        logger.error(f"ФАТАЛЬНАЯ ОШИБКА отправки сообщения администратору. Вероятно, ошибка API Telegram или синтаксиса: {e}")
        
        # Проверяем, является ли ошибка связанной с приватностью пользователя
        error_message = str(e).lower()
        if "button_user_privacy_restricted" in error_message:
            logger.info("Обнаружена ошибка BUTTON_USER_PRIVACY_RESTRICTED. Отправляем уведомление без кнопки.")
            try:
                # Отправляем то же самое сообщение, но без кнопки
                admin_message = MESSAGES["admin_notification"].format(
                    price=price_formatted,
                    user_id=user_id, 
                    username=username, 
                    first_name=first_name, 
                    package=package_name
                )
                await bot.send_message(chat_id=ADMIN_ID, text=admin_message)
                logger.info("Admin notification sent successfully without button due to privacy restrictions")
                return
            except Exception as fallback_error:
                logger.error(f"Ошибка при отправке уведомления без кнопки: {fallback_error}")
        
        # Запасное сообщение с полной информацией о заказе
        try:
            fallback_message = MESSAGES["admin_notification"].format(
                price=price_formatted,
                user_id=user_id,
                username=username,
                first_name=first_name,
                package=package_name
            )
            await bot.send_message(chat_id=ADMIN_ID, text=fallback_message)
            logger.info("Fallback admin notification sent successfully")
        except Exception as fallback_error:
            logger.error(f"Ошибка при отправке запасного уведомления: {fallback_error}")
            # Крайний запасной вариант - очень простое сообщение
            try:
                simple_message = f"🔥 СБОЙ В УВЕДОМЛЕНИИ. Новый заказ на {price_formatted}₽. От ID: {user_id}"
                await bot.send_message(chat_id=ADMIN_ID, text=simple_message)
            except:
                pass


# --- ЕДИНЫЙ ОБРАБОТЧИК ЗАКАЗОВ ПАКЕТОВ ---
@router.callback_query(F.data.startswith("order_package:")) # <--- ЕДИНЫЙ ФИЛЬТР
async def callback_process_package_order(callback: CallbackQuery):
    await callback.answer()
    
    package_id = int(callback.data.split(":")[1])
    
    if package_id in PACKAGE_SLIDES:
        package_data = PACKAGE_SLIDES[package_id]
        await process_order(callback, package_data["name"], package_data["price_str"])
    else:
        logger.error(f"Неизвестный ID пакета: {package_id}")
        await callback.answer("Ошибка: Неизвестный пакет.")


# Обработчик проверки статуса заказа (теперь использует якорь-фото)
@router.callback_query(F.data == "check_status")
async def callback_check_status(callback: CallbackQuery):
    await callback.answer()
    
    # 1. Получаем имя пользователя
    user_name = callback.from_user.first_name or "путник"
    
    # 2. Создаем клавиатуру, сохраняя кнопки Главного меню
    keyboard = InlineKeyboardBuilder()
    # NEW: Заменяем кнопку "Разбудить NiXа за деньги" на кнопку оплаты
    keyboard.button(text="💳 Оплатить картой (Тинькофф)", url="https://www.tinkoff.ru/rm/r_duBxJFtNOj.XvJfmUCoTc/BjGJ794641")
    keyboard.button(text="👤 Кто такой NiX", callback_data="show_me")
    # Кнопка "Главное меню" (для выхода из статуса)
    keyboard.button(text="🏠 Главное меню", callback_data="back_to_menu") 
    keyboard.adjust(1)
    
    # 3. Формируем саркастичное приветствие
    sarcastic_template = random.choice(SARCASTIC_STATUS_PROMPTS) #
    sarcastic_greeting = sarcastic_template.format(user_name=user_name) #
    
    # 4. Формируем полный заголовок
    status_caption = f"{sarcastic_greeting}\n\n{MESSAGES['order_status']}" #
    
    # Используем якорь-фото Главного меню (остается неизменным)
    photo_anchor = get_photo_path(MAIN_MENU_IMAGE_NAME) #
    
    try:
        # Редактируем сообщение: меняем только подпись и клавиатуру
        await callback.message.edit_media(
            media=InputMediaPhoto(media=photo_anchor, caption=status_caption), #
            reply_markup=keyboard.as_markup() #
        )
    except Exception as e:
        # Если не смогли отредактировать, отправляем новое
        logger.error(f"Ошибка редактирования статуса заказа: {e}. Отправка нового сообщения.") #
        await callback.message.answer_photo(
            photo=photo_anchor,
            caption=status_caption,
            reply_markup=keyboard.as_markup()
        )


# Кнопка возврата с улучшенным UX
@router.callback_query(F.data == "back_to_menu")
async def callback_back_to_menu(callback: CallbackQuery):
    await callback.answer()
    # Плавный возврат в меню
    await send_main_menu(callback, is_new_message=False)


# Обработчик команды stats (только для администратора)
@router.message(Command("stats"))
async def cmd_stats(message: Message):
    if message.from_user.id != ADMIN_ID:
        await message.answer(MESSAGES["access_denied"])
        return
    
    stats = await asyncio.to_thread(get_stats_from_sheet)
    if not stats:
        await message.answer(MESSAGES["stats_error"])
        return
    
    sheet_id = await asyncio.to_thread(get_sheet_id)
    
    stats_message = (
        f"https://docs.google.com/spreadsheets/d/{sheet_id}\n\n"
        f"Всего зашло: {stats['total_visits']}\n"
        f"Заказов всего: {stats['total_orders']}\n"
        f"Неоплаченных (NEW): {stats['new_orders']}\n"
        f"Сумма в NEW: {format_rub(stats['new_orders_amount'])} ₽"
    )
    
    await message.answer(stats_message)

# Основная функция
async def main():
    # Создание директории photos и заглушек
    if not os.path.exists("photos"):
        os.makedirs("photos")
    
    # NEW: Создание заглушки для изображения Главного меню с минимальным содержимым
    main_menu_placeholder_path = f"photos/{MAIN_MENU_IMAGE_NAME}.png"
    if not os.path.exists(main_menu_placeholder_path):
        # Создаем минимальное изображение PNG (1x1 пиксель черного цвета)
        minimal_png = b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa75\x82\x00\x00\x00\x00IEND\xaeB`\x82'
        with open(main_menu_placeholder_path, "wb") as f: 
            f.write(minimal_png)
    
    # Инициализация Google Таблицы с заголовками
    logger.info("Initializing Google Sheet...")
    await asyncio.to_thread(initialize_sheet)
    logger.info("Google Sheet initialization complete")
    
    # NEW: Создание гамбургер-меню
    logger.info("Setting up bot commands menu...")
    await bot.set_my_commands([
        BotCommand(command="start", description="Запустить бота"),
        BotCommand(command="stats", description="Статистика заказов (админ)")
    ])
    logger.info("Bot commands menu set up successfully")
    
    logger.info("Starting bot...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())