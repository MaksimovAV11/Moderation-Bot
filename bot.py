import os
import asyncio
import json
import re
from datetime import datetime, timedelta
from typing import Optional, Dict, List
import redis.asyncio as redis
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.storage.redis import RedisStorage
from google import genai
import random
from google.genai import types as genai_types
import logging

logging.basicConfig(level=logging.INFO)

# ==================== КОНФИГУРАЦИЯ ====================

BOT_TOKEN = "token_here"
GEMINI_API_KEY = "key_here"
REDIS_URL = "redis://redis:6379"

# КОНФИГУРАЦИЯ ВАШЕЙ ГРУППЫ
GROUP_ID = -0000000000  # ЗАМЕНИТЕ НА ID ВАШЕЙ ГРУППЫ
ADMIN_IDS = [0000000000]# ЗАМЕНИТЕ НА ID АДМИНОВ 

# ПРАВИЛА ЧАТА
CHAT_RULES = """
Правила чата
"""
MENTION_EMOJIS = [
    "👤", "🔔", "📢", "💬", "🗣", "👥", "🎯", "⚡", "🔥", "💫", 
    "✨", "🌟", "💥", "🚨", "📣", "📍", "🎪", "🎭", "🎨", "🎯",
    "🔰", "🔸", "🔹", "🔶", "🔷", "📌", "📎", "🏷", "🎌", "🏁"
]

bot = Bot(token=BOT_TOKEN)
redis_client = redis.from_url(REDIS_URL, decode_responses=True)
storage = RedisStorage(redis.from_url(REDIS_URL))
dp = Dispatcher(storage=storage)

genai_client = genai.Client(api_key=GEMINI_API_KEY)

def parse_duration(duration_str: str) -> timedelta:
    if not duration_str:
        return timedelta(hours=1)
    
    match = re.match(r'(\d+)([mhdwmt]+)', duration_str.lower())
    if not match:
        return timedelta(hours=1)
    
    value, unit = match.groups()
    value = int(value)
    
    units = {
        'm': timedelta(minutes=value),
        'h': timedelta(hours=value),
        'd': timedelta(days=value),
        'w': timedelta(weeks=value),
        'mt': timedelta(days=value * 30)
    }
    
    return units.get(unit, timedelta(hours=1))

async def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS

async def get_user_warnings(user_id: int) -> int:
    warnings = await redis_client.get(f"warnings:{user_id}")
    return int(warnings) if warnings else 0

async def add_warning(user_id: int) -> int:
    key = f"warnings:{user_id}"
    await redis_client.incr(key)
    warnings = await redis_client.get(key)
    return int(warnings)

async def mute_user(user_id: int, duration: timedelta, reason: str = ""):
    until = datetime.now() + duration
    permissions = types.ChatPermissions(can_send_messages=False)
    await bot.restrict_chat_member(
        GROUP_ID,
        user_id,
        permissions=permissions,
        until_date=until
    )
    
    mute_data = {
        "until": until.isoformat(),
        "reason": reason
    }
    await redis_client.setex(
        f"mute:{user_id}",
        int(duration.total_seconds()),
        json.dumps(mute_data)
    )

async def analyze_messages_with_ai(messages: List[Dict]) -> Optional[Dict]:
    try:
        prompt = f"""
Ты модератор чата. Вот правила чата:
{CHAT_RULES}

Проанализируй следующие сообщения и определи, нарушают ли они правила:
{json.dumps(messages, ensure_ascii=False)}

Если есть ЯВНЫЕ нарушения правил, верни ТОЛЬКО JSON в формате:
{{"action": "mute", "user_id": 123456, "duration": "1h", "reason": "конкретная причина из правил"}}

Если нарушений нет или они незначительные, верни:
{{"action": "none"}}

ВАЖНО: 
- Возвращай ТОЛЬКО JSON без дополнительного текста
- Будь строг только к явным нарушениям
- duration может быть: 30m. и тд, где m-минуты
"""
        
        contents = [
            genai_types.Content(
                role="user",
                parts=[genai_types.Part.from_text(text=prompt)]
            )
        ]
        
        response = genai_client.models.generate_content(
            model="gemini-2.0-flash-exp",
            contents=contents
        )
        
        response_text = response.text.strip()
        json_match = re.search(r'\{.*\}', response_text, re.DOTALL)
        if json_match:
            return json.loads(json_match.group())
    except Exception as e:
        logging.error(f"AI analysis error: {e}")
    
    return None

# Обработчики команд

@dp.message(CommandStart())
async def start_handler(message: types.Message):
    if message.chat.type != "private":
        return
    
    is_admin_user = await is_admin(message.from_user.id)
    
    if is_admin_user:
        await message.answer(
            "👋 Привет, админ!\n\n"
            "✅ Вы имеете доступ к командам модерации\n"
            f"💬 Группа: {GROUP_ID}\n\n"
            "Используйте /help для списка команд"
        )
    else:
        await message.answer(
            "👋 Привет! Я бот-модератор.\n\n"
            "Я работаю только в определенной группе.\n"
            "Если вы участник группы, используйте команды там."
        )

@dp.message(Command("rules"))
async def show_rules(message: types.Message):
    # Проверяем, что команда в нужной группе или в личке от админа
    if message.chat.id != GROUP_ID and message.chat.type != "private":
        return
    
    await message.answer(f"📋 {CHAT_RULES}")

@dp.message(Command("admins"))
async def show_admins(message: types.Message):
    if message.chat.id != GROUP_ID:
        return
    
    if not await is_admin(message.from_user.id):
        return
    
    admins_list = "\n".join([f"• {admin_id}" for admin_id in ADMIN_IDS])
    await message.answer(f"👮 Админы бота:\n{admins_list}")

@dp.message(Command("warn"))
async def warn_user(message: types.Message):
    if message.chat.id != GROUP_ID:
        return
    
    if not await is_admin(message.from_user.id):
        return
    
    if not message.reply_to_message:
        await message.answer(
            "⚠️ **Как использовать:**\n"
            "Ответьте на сообщение пользователя и напишите /warn",
            parse_mode="Markdown"
        )
        return
    
    target_user = message.reply_to_message.from_user
    
    # Не варним админов
    if await is_admin(target_user.id):
        await message.answer("❌ Нельзя выдать предупреждение админу")
        return
    
    warnings = await add_warning(target_user.id)
    
    if warnings >= 3:
        await mute_user(target_user.id, timedelta(weeks=1), "3 предупреждения")
        await redis_client.delete(f"warnings:{target_user.id}")
        await message.answer(
            f"⚠️ {target_user.mention_html()} получил 3 предупреждения\n"
            f"🔇 Выдан мут на 1 неделю",
            parse_mode="HTML"
        )
    else:
        await message.answer(
            f"⚠️ Предупреждение {warnings}/3\n"
            f"Пользователь: {target_user.mention_html()}",
            parse_mode="HTML"
        )

@dp.message(Command("mute"))
async def mute_command(message: types.Message):
    if message.chat.id != GROUP_ID:
        return
    
    if not await is_admin(message.from_user.id):
        return
    
    if not message.reply_to_message:
        await message.answer(
            "🔇 **Как использовать:**\n"
            "Ответьте на сообщение пользователя и напишите /mute\n\n"
            "**Примеры:**\n"
            "`/mute` - мут на 1 час\n"
            "`/mute 30m` - мут на 30 минут\n"
            "`/mute 2h Спам` - мут на 2 часа с причиной",
            parse_mode="Markdown"
        )
        return
    
    target_user = message.reply_to_message.from_user
    
    if await is_admin(target_user.id):
        await message.answer("❌ Нельзя замутить админа")
        return
    
    args = message.text.split(maxsplit=2)
    duration_str = args[1] if len(args) > 1 else "1h"
    reason = args[2] if len(args) > 2 else "Нарушение правил"
    
    duration = parse_duration(duration_str)
    
    await mute_user(target_user.id, duration, reason)
    
    await message.answer(
        f"🔇 Пользователь замучен\n"
        f"👤 {target_user.mention_html()}\n"
        f"⏱ Длительность: {duration_str}\n"
        f"📝 Причина: {reason}",
        parse_mode="HTML"
    )

@dp.message(Command("unmute"))
async def unmute_command(message: types.Message):
    if message.chat.id != GROUP_ID:
        return
    
    if not await is_admin(message.from_user.id):
        return
    
    if not message.reply_to_message:
        await message.answer(
            "🔊 **Как использовать:**\n"
            "Ответьте на сообщение замученного пользователя и напишите /unmute",
            parse_mode="Markdown"
        )
        return
    
    target_user = message.reply_to_message.from_user
    
    permissions = types.ChatPermissions(
        can_send_messages=True,
        can_send_media_messages=True,
        can_send_other_messages=True,
        can_add_web_page_previews=True
    )
    await bot.restrict_chat_member(
        GROUP_ID,
        target_user.id,
        permissions=permissions
    )
    
    await redis_client.delete(f"mute:{target_user.id}")
    
    await message.answer(
        f"🔊 {target_user.mention_html()} размучен",
        parse_mode="HTML"
    )

@dp.message(Command("ban"))
async def ban_command(message: types.Message):
    if message.chat.id != GROUP_ID:
        return
    
    if not await is_admin(message.from_user.id):
        return
    
    if not message.reply_to_message:
        await message.answer(
            "🚫 **Как использовать:**\n"
            "Ответьте на сообщение пользователя и напишите /ban",
            parse_mode="Markdown"
        )
        return
    
    target_user = message.reply_to_message.from_user
    
    if await is_admin(target_user.id):
        await message.answer("❌ Нельзя забанить админа")
        return
    
    await bot.ban_chat_member(GROUP_ID, target_user.id)
    
    await message.answer(
        f"🚫 {target_user.mention_html()} забанен навсегда",
        parse_mode="HTML"
    )

@dp.message(Command("unban"))
async def unban_command(message: types.Message):
    if message.chat.id != GROUP_ID:
        return
    
    if not await is_admin(message.from_user.id):
        return
    
    args = message.text.split()
    
    if message.reply_to_message:
        target_user_id = message.reply_to_message.from_user.id
        target_user_name = message.reply_to_message.from_user.mention_html()
    elif len(args) > 1 and args[1].isdigit():
        target_user_id = int(args[1])
        target_user_name = f"Пользователь {target_user_id}"
    else:
        await message.answer(
            "✅ **Как использовать:**\n"
            "1. Ответьте на сообщение и напишите /unban\n"
            "2. Или используйте: `/unban USER_ID`",
            parse_mode="Markdown"
        )
        return
    
    try:
        await bot.unban_chat_member(GROUP_ID, target_user_id, only_if_banned=True)
        await message.answer(
            f"✅ {target_user_name} разбанен",
            parse_mode="HTML"
        )
    except Exception as e:
        await message.answer(f"❌ Ошибка при разбане: {str(e)}")

@dp.message(Command("automoder"))
async def toggle_automoderation(message: types.Message):
    if message.chat.id != GROUP_ID:
        return
    
    if not await is_admin(message.from_user.id):
        return
    
    args = message.text.split()
    if len(args) != 2 or args[1] not in ["on", "off"]:
        current = await redis_client.get("automoder_enabled")
        current_status = "✅ Включена" if current == "True" else "❌ Выключена"
        await message.answer(
            f"🤖 **Автомодерация**\n"
            f"Текущий статус: {current_status}\n\n"
            f"Для изменения используйте:\n"
            f"`/automoder on` - включить\n"
            f"`/automoder off` - выключить",
            parse_mode="Markdown"
        )
        return
    
    enabled = args[1] == "on"
    await redis_client.set("automoder_enabled", str(enabled))
    
    status = "✅ включена" if enabled else "❌ выключена"
    await message.answer(f"🤖 Автомодерация {status}")

@dp.message(Command("status"))
async def status_command(message: types.Message):
    if message.chat.id != GROUP_ID:
        return
    
    automoder = await redis_client.get("automoder_enabled")
    automoder_status = "✅ Включена" if automoder == "True" else "❌ Выключена"
    
    keys = await redis_client.keys("warnings:*")
    total_warnings = len(keys)
    
    await message.answer(
        f"📊 **Статус бота**\n\n"
        f"💬 Группа: `{GROUP_ID}`\n"
        f"👮 Админов: {len(ADMIN_IDS)}\n"
        f"🤖 Автомодерация: {automoder_status}\n"
        f"⚠️ Активных предупреждений: {total_warnings}",
        parse_mode="Markdown"
    )

@dp.message(Command("clearwarns"))
async def clear_warnings(message: types.Message):
    if message.chat.id != GROUP_ID:
        return
    
    if not await is_admin(message.from_user.id):
        return
    
    if not message.reply_to_message:
        await message.answer(
            "🧹 **Как использовать:**\n"
            "Ответьте на сообщение пользователя и напишите /clearwarns",
            parse_mode="Markdown"
        )
        return
    
    target_user = message.reply_to_message.from_user
    await redis_client.delete(f"warnings:{target_user.id}")
    
    await message.answer(
        f"✅ Предупреждения {target_user.mention_html()} очищены",
        parse_mode="HTML"
    )
@dp.message(Command("callalld"))
async def call_all_members(message: types.Message):
    if message.chat.id != GROUP_ID:
        return
    
    if not await is_admin(message.from_user.id):
        return
    
    try:

        args = message.text.split(maxsplit=1)
        announcement_text = args[1] if len(args) > 1 else "📢 Внимание!"
        

        status_msg = await message.answer("⏳ Собираю участников...")

        members = []
        
        try:

            member_ids = await redis_client.smembers(f"group_members:{GROUP_ID}")
            
            if member_ids:
                members = [int(mid) for mid in member_ids if mid]

                bot_id = bot.id
                members = [m for m in members if m != bot_id]

            if len(members) < 10:
                messages_raw = await redis_client.lrange("messages_queue", 0, -1)
                seen_users = set(members)
                
                for msg_raw in messages_raw:
                    try:
                        msg_data = json.loads(msg_raw)
                        user_id = msg_data.get("user_id")
                        if user_id and user_id not in seen_users and user_id != bot_id:
                            seen_users.add(user_id)
                            members.append(user_id)
                    except:
                        pass

            for admin_id in ADMIN_IDS:
                if admin_id not in members:
                    members.append(admin_id)
            

            if message.from_user.id not in members:
                members.append(message.from_user.id)
                
        except Exception as e:
            logging.error(f"Error getting members: {e}")

            members = ADMIN_IDS.copy()
            if message.from_user.id not in members:
                members.append(message.from_user.id)
        
        if not members:
            await status_msg.edit_text("❌ Не удалось получить список участников")
            return
        

        await status_msg.delete()

        chunk_size = 50
        member_chunks = [members[i:i + chunk_size] for i in range(0, len(members), chunk_size)]
        
        for chunk_num, chunk in enumerate(member_chunks, 1):

            mentions = []
            used_emojis = MENTION_EMOJIS.copy()
            random.shuffle(used_emojis)
            
            for i, user_id in enumerate(chunk):
                try:

                    emoji = used_emojis[i % len(used_emojis)]
                    

                    mention = f'<a href="tg://user?id={user_id}">{emoji}</a>'
                    mentions.append(mention)
                except Exception as e:
                    logging.error(f"Error creating mention for {user_id}: {e}")
            

            if len(member_chunks) > 1:
                header = f"📣 **{announcement_text}** [{chunk_num}/{len(member_chunks)}]\n\n"
            else:
                header = f"📣 **{announcement_text}**\n\n"
            

            mention_text = " ".join(mentions)
            full_message = f"{header}{mention_text}"
            
            await message.answer(
                full_message,
                parse_mode="HTML"
            )
            

            if chunk_num < len(member_chunks):
                await asyncio.sleep(0.5)
        

        await message.answer(
            f"✅ Оповещено участников: {len(members)} 👥",
            reply_to_message_id=message.message_id
        )
        
    except Exception as e:
        logging.error(f"Error in call_all_members: {e}")
        await message.answer(f"❌ Ошибка при оповещении: {str(e)}")

@dp.message(F.text & ~F.text.startswith("/"))
async def handle_message(message: types.Message):
    """Обработка сообщений для автомодерации"""
    if message.chat.id != GROUP_ID:
        return
    

    try:
        await redis_client.sadd(f"group_members:{GROUP_ID}", message.from_user.id)
    except Exception as e:
        logging.error(f"Error saving member: {e}")
    

    if await is_admin(message.from_user.id):
        return

    try:
        automoder = await redis_client.get("automoder_enabled")
        if automoder != "True":
            return
    except Exception as e:
        logging.error(f"Error checking automoder status: {e}")
        return
    

    msg_data = {
        "user_id": message.from_user.id,
        "username": message.from_user.username or message.from_user.first_name,
        "text": message.text,
        "timestamp": message.date.isoformat()
    }
    
    try:
        await redis_client.lpush("messages_queue", json.dumps(msg_data))
        

        await redis_client.ltrim("messages_queue", 0, 100)
        

        msg_count = await redis_client.llen("messages_queue")
        

        if msg_count >= 25 and genai_client:

            messages_raw = await redis_client.lrange("messages_queue", 0, 24)
            messages = [json.loads(msg) for msg in messages_raw]
            

            result = await analyze_messages_with_ai(messages)
            
            if result and result.get("action") == "mute":
                user_id = result.get("user_id")
                duration_str = result.get("duration", "1h")
                reason = result.get("reason", "Нарушение правил (AI)")
                
                if user_id and not await is_admin(user_id):
                    duration = parse_duration(duration_str)
                    try:
                        await mute_user(user_id, duration, reason)
                        

                        user_info = await bot.get_chat_member(GROUP_ID, user_id)
                        user_name = user_info.user.first_name or "Пользователь"
                        
                        await message.answer(
                            f"🤖 **Автомодерация**\n"
                            f"🔇 Замучен: {user_name}\n"
                            f"⏱ Время: {duration_str}\n"
                            f"📝 Причина: {reason}",
                            parse_mode="Markdown"
                        )
                    except Exception as e:
                        logging.error(f"Failed to mute user: {e}")
            

            await redis_client.delete("messages_queue")
    except Exception as e:
        logging.error(f"Error processing message for automoderation: {e}")


@dp.message(F.new_chat_members)
async def on_bot_added(message: types.Message):

    for member in message.new_chat_members:
        if member.id == bot.id:
            if message.chat.id == GROUP_ID:
                await message.answer(
                    f"👋 Привет! Я бот-модератор этой группы.\n\n"
                    f"✅ Группа авторизована\n"
                    f"👮 Админов: {len(ADMIN_IDS)}\n\n"
                    f"Используйте:\n"
                    f"• /automoder on - включить автомодерацию\n"
                    f"• /rules - показать правила\n"
                    f"• /help - список команд"
                )
            else:
                await message.answer(
                    f"⚠️ Я работаю только в определенной группе.\n"
                    f"Эта группа: `{message.chat.id}`\n"
                    f"Моя группа: `{GROUP_ID}`\n\n"
                    f"Обратитесь к администратору для настройки.",
                    parse_mode="Markdown"
                )
                await bot.leave_chat(message.chat.id)

@dp.message(Command("help"))
async def help_command(message: types.Message):

    if message.chat.id != GROUP_ID and message.chat.type != "private":
        return
    
    if not await is_admin(message.from_user.id):
        user_help = """
📖 **Команды для пользователей:**

/rules - показать правила группы
/help - эта справка
        """
        await message.answer(user_help, parse_mode="Markdown")
        return
    
    admin_help = """
📖 **Команды админов:**

**🔨 Модерация (ответить на сообщение):**
`/warn` - предупреждение (3 = мут на неделю)
`/mute [время] [причина]` - замутить
`/unmute` - размутить  
`/ban` - забанить навсегда
`/unban` - разбанить
`/clearwarns` - очистить предупреждения

**⚙️ Управление:**
`/automoder on/off` - автомодерация AI
`/rules` - показать правила
`/admins` - список админов
`/status` - статус бота

**⏱ Форматы времени для /mute:**
• `30m` - 30 минут
• `2h` - 2 часа  
• `1d` - 1 день
• `1w` - 1 неделя

**📝 Примеры:**
Ответить на сообщение и написать:
• `/warn`
• `/mute 2h Спам`
• `/ban`
    """
    await message.answer(admin_help, parse_mode="Markdown")

@dp.message(Command("test"))
async def test_command(message: types.Message):
    await message.answer(
        f"✅ Бот работает!\n"
        f"Chat ID: `{message.chat.id}`\n"
        f"User ID: `{message.from_user.id}`\n"
        f"Is Admin: {await is_admin(message.from_user.id)}",
        parse_mode="Markdown"
    )

async def main():
    logging.info("Starting bot...")
    logging.info(f"Configured for group: {GROUP_ID}")
    logging.info(f"Admin IDs: {ADMIN_IDS}")
    
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())