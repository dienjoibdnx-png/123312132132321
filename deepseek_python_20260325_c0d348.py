import asyncio
import logging
import random
import time
from datetime import datetime
from io import BytesIO
from typing import Dict, Optional, Union

from aiogram import Bot, Dispatcher, F, types
from aiogram.enums import ChatMemberStatus, ChatType
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BotCommand,
    ChatPermissions,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyParameters,
)
from gtts import gTTS
from PIL import Image  # не используется напрямую, но оставлен из зависимостей

# ========== НАСТРОЙКИ ==========
TOKEN = "8530773809:AAE7vgpH8aGZXbgRQESWFrceRLuNs8qMPK4"
ADMINS_ID = [7231206509]  # ID глобальных администраторов (могут активировать бота)
STANDART_WELCOME = "Добро пожаловать в чат, {name}!"
TG_CHANNEL = "Пока что нету"  # ссылка на канал бота
VERSION = "1.0"

# Система уровней (опыт для каждого уровня)
LEVEL_EXP = {0: 0, 1: 100, 2: 250, 3: 500, 4: 1000, 5: 2000, 6: 4000, 7: 7000, 8: 11000, 9: 16000}
MAX_LEVEL = max(LEVEL_EXP.keys())

# ========== ХРАНИЛИЩА (in-memory) ==========
# Данные пользователей
users: Dict[int, Dict] = {}  # user_id -> {nick, exp, warns, admin_level, vip, muted_until, banned_until}
# Данные чатов
chats: Dict[int, Dict] = {}  # chat_id -> {active, welcome, rules, title, description, cooldown}

# ========== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ==========
def get_level(exp: int) -> int:
    """Получить уровень по количеству опыта"""
    for level, need_exp in sorted(LEVEL_EXP.items(), reverse=True):
        if exp >= need_exp:
            return level
    return 0

def get_level_info(exp: int) -> tuple:
    """Возвращает (текущий уровень, опыт для следующего уровня)"""
    level = get_level(exp)
    current_need = LEVEL_EXP.get(level, 0)
    next_need = LEVEL_EXP.get(level + 1, current_need + 1000)
    return level, current_need, next_need

def add_exp(user_id: int, amount: int = 10):
    """Добавить опыт пользователю"""
    if user_id not in users:
        users[user_id] = {"nick": None, "exp": 0, "warns": 0, "admin_level": 0, "vip": False, "muted_until": 0, "banned_until": 0}
    users[user_id]["exp"] += amount

def get_user_data(user_id: int) -> Dict:
    """Получить данные пользователя, создать при отсутствии"""
    if user_id not in users:
        users[user_id] = {"nick": None, "exp": 0, "warns": 0, "admin_level": 0, "vip": False, "muted_until": 0, "banned_until": 0}
    return users[user_id]

def is_admin(user_id: int, chat_id: int, required_level: int = 1) -> bool:
    """Проверка прав администратора (глобальный админ или уровень пользователя >= required_level)"""
    if user_id in ADMINS_ID:
        return True
    user = get_user_data(user_id)
    return user.get("admin_level", 0) >= required_level

def is_muted(user_id: int) -> bool:
    """Проверка, замьючен ли пользователь"""
    user = get_user_data(user_id)
    return user.get("muted_until", 0) > time.time()

def is_banned(user_id: int) -> bool:
    """Проверка, забанен ли пользователь"""
    user = get_user_data(user_id)
    return user.get("banned_until", 0) > time.time()

def get_chat_data(chat_id: int) -> Dict:
    """Получить настройки чата, создать при отсутствии"""
    if chat_id not in chats:
        chats[chat_id] = {
            "active": False,
            "welcome": STANDART_WELCOME,
            "rules": "Правил пока нет.",
            "title": None,
            "description": None,
            "cooldown": {},  # для антиспама exp
        }
    return chats[chat_id]

# ========== ОБРАБОТЧИКИ ==========
bot = Bot(token=TOKEN)
dp = Dispatcher()

# --- Команды пользователей ---
@dp.message(CommandStart())
async def start_command(message: Message):
    user_id = message.from_user.id
    get_user_data(user_id)  # регистрация
    await message.answer(f"Привет, {message.from_user.full_name}! Я бот-менеджер.\nИспользуй /help для списка команд.")

@dp.message(Command("help"))
async def help_command(message: Message):
    text = (
        "🔹 Основное:\n"
        "/start - зарегистрироваться\n"
        "/profile - посмотреть свой профиль (ответь на сообщение, чтобы посмотреть профиль другого)\n"
        "/rank - узнать уровень и EXP\n"
        "/botinfo - информация о боте\n"
        "/rankinfo - информация о системе уровней\n"
        "Правила - посмотреть правила\n\n"
        "🔹 Развлечения:\n"
        "/mynick <ник> - изменить ник\n"
        "/random <от> <до> - случайное число\n"
        "/chance <текст> - узнать вероятность\n"
        "/binar <число> - перевод в двоичную/десятичную\n"
        "/say <текст> - голосовое сообщение\n"
        "/write <текст> - написать от лица бота\n\n"
        "🔹 РП команды:\n"
        "/ebaca, /kiss, /slap, /kill"
    )
    await message.answer(text)

@dp.message(Command("profile"))
async def profile_command(message: Message):
    target = message.reply_to_message.from_user if message.reply_to_message else message.from_user
    user_id = target.id
    user = get_user_data(user_id)
    nick = user.get("nick") or target.full_name
    level, _, next_exp = get_level_info(user.get("exp", 0))
    vip = "⭐ VIP" if user.get("vip") else "❌ Не VIP"
    text = (
        f"👤 Профиль: {nick}\n"
        f"🆔 ID: {user_id}\n"
        f"📊 Уровень: {level}\n"
        f"✨ Опыт: {user.get('exp', 0)} / {next_exp}\n"
        f"⭐ Статус: {vip}\n"
        f"⚠️ Предупреждения: {user.get('warns', 0)}"
    )
    await message.answer(text)

@dp.message(Command("rank"))
async def rank_command(message: Message):
    target = message.reply_to_message.from_user if message.reply_to_message else message.from_user
    user_id = target.id
    user = get_user_data(user_id)
    level, _, next_exp = get_level_info(user.get("exp", 0))
    text = f"Уровень {level} (опыт {user.get('exp', 0)}/{next_exp})"
    await message.answer(text)

@dp.message(Command("botinfo"))
async def botinfo_command(message: Message):
    text = (
        f"🤖 WonderfulBot\n"
        f"Версия: {VERSION}\n"
        f"Канал: {TG_CHANNEL}\n"
        f"Разработчик: @TastyBread123"
    )
    await message.answer(text)

@dp.message(Command("rankinfo"))
async def rankinfo_command(message: Message):
    text = "📊 Система уровней:\n"
    for lvl, exp in sorted(LEVEL_EXP.items()):
        text += f"Уровень {lvl}: {exp} EXP\n"
    await message.answer(text)

@dp.message(Command("mynick"))
async def mynick_command(message: Message, command: CommandObject):
    if not command.args:
        await message.answer("Укажите новый ник: /mynick <ник>")
        return
    new_nick = command.args.strip()
    get_user_data(message.from_user.id)["nick"] = new_nick
    await message.answer(f"Ваш ник изменён на {new_nick}")

@dp.message(Command("random"))
async def random_command(message: Message, command: CommandObject):
    args = command.args.split()
    if len(args) != 2:
        await message.answer("Использование: /random <от> <до>")
        return
    try:
        a, b = map(int, args)
        result = random.randint(a, b)
        await message.answer(f"🎲 Случайное число: {result}")
    except ValueError:
        await message.answer("Некорректные числа")

@dp.message(Command("chance"))
async def chance_command(message: Message, command: CommandObject):
    text = command.args or "это событие"
    chance = random.randint(0, 100)
    await message.answer(f"Вероятность того, что {text} составляет {chance}%")

@dp.message(Command("binar"))
async def binar_command(message: Message, command: CommandObject):
    arg = command.args.strip()
    if not arg:
        await message.answer("Укажите число: /binar 10 или /binar 0b1010")
        return
    try:
        if arg.startswith("0b"):
            # двоичное в десятичное
            dec = int(arg, 2)
            await message.answer(f"{arg} (двоичное) = {dec} (десятичное)")
        else:
            # десятичное в двоичное
            dec = int(arg)
            binary = bin(dec)[2:]
            await message.answer(f"{dec} (десятичное) = 0b{binary} (двоичное)")
    except ValueError:
        await message.answer("Некорректное число")

@dp.message(Command("say"))
async def say_command(message: Message, command: CommandObject):
    if not command.args:
        await message.answer("Укажите текст для озвучивания: /say <текст>")
        return
    text = command.args
    try:
        tts = gTTS(text, lang="ru")
        audio_bytes = BytesIO()
        tts.write_to_fp(audio_bytes)
        audio_bytes.seek(0)
        await message.answer_voice(types.BufferedInputFile(audio_bytes.getvalue(), filename="voice.ogg"))
    except Exception as e:
        await message.answer(f"Ошибка генерации голоса: {e}")

@dp.message(Command("write"))
async def write_command(message: Message, command: CommandObject):
    if not command.args:
        await message.answer("Укажите текст: /write <текст>")
        return
    await message.answer(command.args)

# РП команды
@dp.message(Command("ebaca"))
async def ebaca_command(message: Message):
    target = message.reply_to_message.from_user if message.reply_to_message else None
    if target:
        await message.answer(f"{message.from_user.full_name} трахнул {target.full_name} 😈")
    else:
        await message.answer("Ответьте на сообщение пользователя для действия")

@dp.message(Command("kiss"))
async def kiss_command(message: Message):
    target = message.reply_to_message.from_user if message.reply_to_message else None
    if target:
        await message.answer(f"{message.from_user.full_name} поцеловал(а) {target.full_name} 😘")
    else:
        await message.answer("Ответьте на сообщение пользователя")

@dp.message(Command("slap"))
async def slap_command(message: Message):
    target = message.reply_to_message.from_user if message.reply_to_message else None
    if target:
        await message.answer(f"{message.from_user.full_name} ударил(а) {target.full_name} 👋")
    else:
        await message.answer("Ответьте на сообщение пользователя")

@dp.message(Command("kill"))
async def kill_command(message: Message):
    target = message.reply_to_message.from_user if message.reply_to_message else None
    if target:
        await message.answer(f"{message.from_user.full_name} убил(а) {target.full_name} 💀")
    else:
        await message.answer("Ответьте на сообщение пользователя")

# --- Команды администрации (с проверкой уровня) ---
@dp.message(Command("startbot"))
async def startbot_command(message: Message):
    if message.from_user.id not in ADMINS_ID:
        await message.answer("У вас нет прав для активации бота.")
        return
    chat_id = message.chat.id
    chat_data = get_chat_data(chat_id)
    if chat_data["active"]:
        await message.answer("Бот уже активирован в этом чате.")
        return
    chat_data["active"] = True
    await message.answer("Бот активирован! Теперь работает система уровней и команды.")

@dp.message(Command("kick"))
async def kick_command(message: Message):
    if not is_admin(message.from_user.id, message.chat.id, 1):
        await message.answer("Недостаточно прав.")
        return
    if not message.reply_to_message:
        await message.answer("Ответьте на сообщение пользователя, которого хотите кикнуть.")
        return
    user = message.reply_to_message.from_user
    try:
        await bot.ban_chat_member(message.chat.id, user.id)
        await bot.unban_chat_member(message.chat.id, user.id)
        await message.answer(f"Пользователь {user.full_name} был кикнут.")
    except Exception as e:
        await message.answer(f"Ошибка: {e}")

@dp.message(Command("mute"))
async def mute_command(message: Message, command: CommandObject):
    if not is_admin(message.from_user.id, message.chat.id, 1):
        await message.answer("Недостаточно прав.")
        return
    if not message.reply_to_message:
        await message.answer("Ответьте на сообщение пользователя.")
        return
    try:
        minutes = int(command.args) if command.args else 5
    except ValueError:
        minutes = 5
    user = message.reply_to_message.from_user
    until_date = datetime.now().timestamp() + minutes * 60
    get_user_data(user.id)["muted_until"] = until_date
    await bot.restrict_chat_member(message.chat.id, user.id, ChatPermissions(can_send_messages=False), until_date=datetime.fromtimestamp(until_date))
    await message.answer(f"{user.full_name} замьючен на {minutes} мин.")

@dp.message(Command("unmute"))
async def unmute_command(message: Message):
    if not is_admin(message.from_user.id, message.chat.id, 1):
        await message.answer("Недостаточно прав.")
        return
    if not message.reply_to_message:
        await message.answer("Ответьте на сообщение пользователя.")
        return
    user = message.reply_to_message.from_user
    get_user_data(user.id)["muted_until"] = 0
    await bot.restrict_chat_member(message.chat.id, user.id, ChatPermissions(can_send_messages=True))
    await message.answer(f"{user.full_name} размьючен.")

@dp.message(Command("checkvip"))
async def checkvip_command(message: Message):
    if not is_admin(message.from_user.id, message.chat.id, 1):
        await message.answer("Недостаточно прав.")
        return
    target = message.reply_to_message.from_user if message.reply_to_message else message.from_user
    user = get_user_data(target.id)
    vip = "есть" if user.get("vip") else "нет"
    await message.answer(f"У пользователя {target.full_name} VIP статус: {vip}")

@dp.message(Command("reg"))
async def reg_command(message: Message):
    if not is_admin(message.from_user.id, message.chat.id, 1):
        await message.answer("Недостаточно прав.")
        return
    target = message.reply_to_message.from_user if message.reply_to_message else message.from_user
    get_user_data(target.id)  # регистрирует, если не было
    await message.answer(f"Пользователь {target.full_name} зарегистрирован.")

@dp.message(Command("pin"))
async def pin_command(message: Message):
    if not is_admin(message.from_user.id, message.chat.id, 2):
        await message.answer("Недостаточно прав.")
        return
    if not message.reply_to_message:
        await message.answer("Ответьте на сообщение, которое нужно закрепить.")
        return
    try:
        await message.reply_to_message.pin()
        await message.answer("Сообщение закреплено.")
    except Exception as e:
        await message.answer(f"Ошибка: {e}")

@dp.message(Command("unpin"))
async def unpin_command(message: Message):
    if not is_admin(message.from_user.id, message.chat.id, 2):
        await message.answer("Недостаточно прав.")
        return
    if not message.reply_to_message:
        await message.answer("Ответьте на сообщение, которое нужно открепить.")
        return
    try:
        await message.reply_to_message.unpin()
        await message.answer("Сообщение откреплено.")
    except Exception as e:
        await message.answer(f"Ошибка: {e}")

@dp.message(Command("unpinall"))
async def unpinall_command(message: Message):
    if not is_admin(message.from_user.id, message.chat.id, 2):
        await message.answer("Недостаточно прав.")
        return
    try:
        await bot.unpin_all_chat_messages(message.chat.id)
        await message.answer("Все сообщения откреплены.")
    except Exception as e:
        await message.answer(f"Ошибка: {e}")

@dp.message(Command("welcome"))
async def welcome_command(message: Message):
    if not is_admin(message.from_user.id, message.chat.id, 2):
        await message.answer("Недостаточно прав.")
        return
    chat_data = get_chat_data(message.chat.id)
    await message.answer(f"Текущее приветствие: {chat_data['welcome']}")

@dp.message(Command("clear"))
async def clear_command(message: Message, command: CommandObject):
    if not is_admin(message.from_user.id, message.chat.id, 2):
        await message.answer("Недостаточно прав.")
        return
    try:
        count = int(command.args) if command.args else 10
        if count < 1 or count > 100:
            raise ValueError
    except ValueError:
        await message.answer("Укажите число от 1 до 100.")
        return
    try:
        await message.delete()
        deleted = await bot.delete_messages(message.chat.id, [msg.message_id for msg in await message.chat.get_messages(range(count))])
        await message.answer(f"Удалено {len(deleted)} сообщений.")
    except Exception as e:
        await message.answer(f"Ошибка: {e}")

@dp.message(Command("ban"))
async def ban_command(message: Message, command: CommandObject):
    if not is_admin(message.from_user.id, message.chat.id, 3):
        await message.answer("Недостаточно прав.")
        return
    if not message.reply_to_message:
        await message.answer("Ответьте на сообщение пользователя.")
        return
    try:
        days = int(command.args) if command.args else 0
    except ValueError:
        days = 0
    user = message.reply_to_message.from_user
    until_date = datetime.now().timestamp() + days * 86400 if days else None
    get_user_data(user.id)["banned_until"] = until_date or float('inf')
    await bot.ban_chat_member(message.chat.id, user.id, until_date=until_date)
    await message.answer(f"Пользователь {user.full_name} забанен на {days} дн.")

@dp.message(Command("unban"))
async def unban_command(message: Message):
    if not is_admin(message.from_user.id, message.chat.id, 3):
        await message.answer("Недостаточно прав.")
        return
    if not message.reply_to_message:
        await message.answer("Ответьте на сообщение пользователя.")
        return
    user = message.reply_to_message.from_user
    get_user_data(user.id)["banned_until"] = 0
    await bot.unban_chat_member(message.chat.id, user.id)
    await message.answer(f"Пользователь {user.full_name} разбанен.")

@dp.message(Command("warn"))
async def warn_command(message: Message):
    if not is_admin(message.from_user.id, message.chat.id, 3):
        await message.answer("Недостаточно прав.")
        return
    if not message.reply_to_message:
        await message.answer("Ответьте на сообщение пользователя.")
        return
    user = message.reply_to_message.from_user
    user_data = get_user_data(user.id)
    user_data["warns"] += 1
    await message.answer(f"Пользователю {user.full_name} выдан варн. Всего: {user_data['warns']}")

@dp.message(Command("unwarn"))
async def unwarn_command(message: Message):
    if not is_admin(message.from_user.id, message.chat.id, 3):
        await message.answer("Недостаточно прав.")
        return
    if not message.reply_to_message:
        await message.answer("Ответьте на сообщение пользователя.")
        return
    user = message.reply_to_message.from_user
    user_data = get_user_data(user.id)
    if user_data["warns"] > 0:
        user_data["warns"] -= 1
    await message.answer(f"У пользователя {user.full_name} снят варн. Осталось: {user_data['warns']}")

@dp.message(Command("setnick"))
async def setnick_command(message: Message, command: CommandObject):
    if not is_admin(message.from_user.id, message.chat.id, 3):
        await message.answer("Недостаточно прав.")
        return
    if not message.reply_to_message:
        await message.answer("Ответьте на сообщение пользователя, которому нужно изменить ник.")
        return
    if not command.args:
        await message.answer("Укажите новый ник: /setnick <ник>")
        return
    user = message.reply_to_message.from_user
    get_user_data(user.id)["nick"] = command.args.strip()
    await message.answer(f"Ник пользователя {user.full_name} изменён на {command.args}")

@dp.message(Command("title"))
async def title_command(message: Message, command: CommandObject):
    if not is_admin(message.from_user.id, message.chat.id, 4):
        await message.answer("Недостаточно прав.")
        return
    if not command.args:
        await message.answer("Укажите новое название чата.")
        return
    try:
        await bot.set_chat_title(message.chat.id, command.args)
        get_chat_data(message.chat.id)["title"] = command.args
        await message.answer(f"Название чата изменено на {command.args}")
    except Exception as e:
        await message.answer(f"Ошибка: {e}")

@dp.message(Command("description"))
async def description_command(message: Message, command: CommandObject):
    if not is_admin(message.from_user.id, message.chat.id, 4):
        await message.answer("Недостаточно прав.")
        return
    if not command.args:
        await message.answer("Укажите новое описание чата.")
        return
    try:
        await bot.set_chat_description(message.chat.id, command.args)
        get_chat_data(message.chat.id)["description"] = command.args
        await message.answer(f"Описание чата изменено.")
    except Exception as e:
        await message.answer(f"Ошибка: {e}")

@dp.message(Command("setwelcome"))
async def setwelcome_command(message: Message, command: CommandObject):
    if not is_admin(message.from_user.id, message.chat.id, 4):
        await message.answer("Недостаточно прав.")
        return
    if not command.args:
        await message.answer("Укажите текст приветствия.")
        return
    get_chat_data(message.chat.id)["welcome"] = command.args
    await message.answer("Приветствие обновлено.")

@dp.message(Command("setadmin"))
async def setadmin_command(message: Message, command: CommandObject):
    if not is_admin(message.from_user.id, message.chat.id, 5):
        await message.answer("Недостаточно прав.")
        return
    if not message.reply_to_message:
        await message.answer("Ответьте на сообщение пользователя.")
        return
    if not command.args:
        await message.answer("Укажите уровень (1-6).")
        return
    try:
        level = int(command.args)
        if level < 0 or level > 6:
            raise ValueError
    except ValueError:
        await message.answer("Уровень должен быть числом от 0 до 6.")
        return
    user = message.reply_to_message.from_user
    get_user_data(user.id)["admin_level"] = level
    await message.answer(f"Уровень админа для {user.full_name} установлен {level}")

@dp.message(Command("setvip"))
async def setvip_command(message: Message, command: CommandObject):
    if not is_admin(message.from_user.id, message.chat.id, 5):
        await message.answer("Недостаточно прав.")
        return
    if not message.reply_to_message:
        await message.answer("Ответьте на сообщение пользователя.")
        return
    if not command.args:
        await message.answer("Укажите 1 (выдать) или 0 (забрать).")
        return
    try:
        value = int(command.args)
        if value not in (0, 1):
            raise ValueError
    except ValueError:
        await message.answer("Укажите 1 или 0.")
        return
    user = message.reply_to_message.from_user
    get_user_data(user.id)["vip"] = bool(value)
    status = "выдан" if value else "забран"
    await message.answer(f"VIP статус {status} для {user.full_name}")

@dp.message(Command("setrules"))
async def setrules_command(message: Message, command: CommandObject):
    if not is_admin(message.from_user.id, message.chat.id, 5):
        await message.answer("Недостаточно прав.")
        return
    if not command.args:
        await message.answer("Укажите новые правила.")
        return
    get_chat_data(message.chat.id)["rules"] = command.args
    await message.answer("Правила обновлены.")

# --- Обработка текстовых сообщений: правила и опыт ---
@dp.message(F.text.lower() == "правила")
async def rules_text(message: Message):
    chat_data = get_chat_data(message.chat.id)
    await message.answer(chat_data["rules"])

@dp.message(F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def handle_group_messages(message: Message):
    chat_id = message.chat.id
    chat_data = get_chat_data(chat_id)
    if not chat_data["active"]:
        return
    user_id = message.from_user.id
    if is_banned(user_id):
        try:
            await bot.ban_chat_member(chat_id, user_id)
            await message.answer("Вы забанены.")
        except:
            pass
        return
    if is_muted(user_id):
        await message.delete()
        return
    # Начисление опыта (раз в минуту)
    last_time = chat_data["cooldown"].get(user_id, 0)
    if time.time() - last_time > 60:
        add_exp(user_id, 10)
        chat_data["cooldown"][user_id] = time.time()
        # Проверка повышения уровня
        user_data = get_user_data(user_id)
        old_level = get_level(user_data["exp"] - 10)
        new_level = get_level(user_data["exp"])
        if new_level > old_level:
            await message.answer(f"🎉 {message.from_user.full_name} достиг уровня {new_level}!")

# --- Приветствие новых участников ---
@dp.message(F.new_chat_members)
async def welcome_new_members(message: Message):
    chat_data = get_chat_data(message.chat.id)
    if not chat_data["active"]:
        return
    for member in message.new_chat_members:
        if member.id == bot.id:
            continue
        welcome_text = chat_data["welcome"].format(name=member.full_name)
        await message.answer(welcome_text)

# ========== ЗАПУСК ==========
async def main():
    await bot.set_my_commands([
        BotCommand(command="start", description="Зарегистрироваться"),
        BotCommand(command="help", description="Список команд"),
        BotCommand(command="profile", description="Профиль"),
        BotCommand(command="rank", description="Уровень и EXP"),
        BotCommand(command="botinfo", description="Информация о боте"),
        BotCommand(command="rankinfo", description="Система уровней"),
    ])
    logging.basicConfig(level=logging.INFO)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
