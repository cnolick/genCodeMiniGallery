"""
Telegram бот для гадания на картах Таро с использованием LLM
"""
import os
import json
import logging
from io import BytesIO
from typing import List, Dict, Optional
from dotenv import load_dotenv

from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

from database import TarotDatabase
from memory import ChatMemory
from llm_client import LLMClient
from billing import BillingManager
from validator import RequestValidator

# Загружаем переменные окружения
load_dotenv()

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Инициализация компонентов
tarot_db = TarotDatabase(db_path=os.getenv("DB_PATH", "data/tarot_bot.db"))
chat_memory = ChatMemory(db_path=os.getenv("MEMORY_DB_PATH", "data/chat_memory.db"))
billing = BillingManager(db_path=os.getenv("BILLING_DB_PATH", "data/billing.db"))
llm_client = LLMClient(
    api_url=os.getenv("LLM_API_URL", "https://api.gpt.mws.ru/"),
    api_key=os.getenv("LLM_API_KEY", ""),
    model=os.getenv("LLM_MODEL", "deepseek-chat")
)
validator = RequestValidator(llm_client, billing)


async def extract_question_from_message(user_message: str, history: List[Dict[str, str]], user_id: int) -> Optional[str]:
    """
    Извлекает вопрос из сообщения, если оно содержит и вопрос, и просьбу вытянуть карту
    
    Args:
        user_message: Текст сообщения пользователя
        history: История разговора
        
    Returns:
        Вопрос из сообщения или None если вопроса нет
    """
    # Формируем контекст для LLM
    context_messages = []
    
    # Добавляем последние сообщения из истории для контекста
    recent_messages = history[-3:] if len(history) > 3 else history
    for msg in recent_messages:
        if "[Карта Таро" not in msg["content"]:
            context_messages.append({
                "role": msg["role"],
                "content": msg["content"]
            })
    
    # Добавляем системный промпт для извлечения вопроса
    extract_prompt = """Ты помощник, который извлекает вопрос пользователя из сообщения.

Если сообщение содержит И вопрос, И просьбу вытянуть карту - извлеки только вопрос.
Если сообщение содержит только просьбу вытянуть карту без вопроса (например, "да", "вытяни карту", "согласен") - верни "НЕТ_ВОПРОСА".

Примеры:
- "Хочу узнать про работу, вытяни карту" -> "Хочу узнать про работу"
- "Что меня ждет в любви? Вытяни карту" -> "Что меня ждет в любви?"
- "да" -> "НЕТ_ВОПРОСА"
- "вытяни карту" -> "НЕТ_ВОПРОСА"
- "Согласен, вытяни карту" -> "НЕТ_ВОПРОСА"

Отвечай ТОЛЬКО вопросом пользователя или "НЕТ_ВОПРОСА" если вопроса нет."""

    context_messages.append({
        "role": "system",
        "content": extract_prompt
    })
    
    context_messages.append({
        "role": "user",
        "content": f"Извлеки вопрос из следующего сообщения: '{user_message}'"
    })
    
    # Проверяем баланс перед запросом
    user_balance = billing.get_balance(user_id)
    if user_balance <= 0:
        return None
    
    # Отправляем запрос к LLM
    result = await llm_client.chat_completion(context_messages, temperature=0.3)
    
    if result and result.get("content"):
        # Списываем токены
        usage = result.get("usage", {})
        total_tokens = usage.get("total_tokens", 0)
        if total_tokens > 0:
            billing.spend_tokens(
                user_id=user_id,
                tokens_used=total_tokens,
                transaction_type="question_extraction",
                description="Поиск смысла в словах"
            )
        
        response_clean = result["content"].strip()
        if "НЕТ_ВОПРОСА" in response_clean.upper() or len(response_clean) < 5:
            return None
        return response_clean
    
    return None


async def should_draw_card(user_message: str, user_id: int, history: List[Dict[str, str]]) -> bool:
    """
    Проверяет через LLM, хочет ли пользователь вытянуть карту
    
    Args:
        user_message: Текст сообщения пользователя
        user_id: ID пользователя
        history: История разговора
        
    Returns:
        True если нужно вытянуть карту
    """
    # Формируем контекст для LLM
    context_messages = []
    
    # Добавляем последние сообщения из истории для контекста (больше контекста для лучшего понимания)
    recent_messages = history[-6:] if len(history) > 6 else history
    for msg in recent_messages:
        if "[Карта Таро" not in msg["content"]:
            context_messages.append({
                "role": msg["role"],
                "content": msg["content"]
            })
    
    # Важно: добавляем информацию о последнем сообщении ассистента для контекста
    last_assistant_msg = None
    if context_messages:
        for msg in reversed(context_messages):
            if msg["role"] == "assistant":
                last_assistant_msg = msg["content"]
                break
    
    # Добавляем системный промпт для определения намерения
    intent_prompt = """Ты помощник, который определяет намерение пользователя в разговоре с таро гадалкой.

Твоя задача - определить, хочет ли пользователь вытянуть карту Таро СЕЙЧАС или просто общается/отвечает на вопросы/ведет диалог.

КРИТИЧЕСКИ ВАЖНО: Карта должна вытягиваться ТОЛЬКО когда пользователь ЯВНО просит или соглашается вытянуть карту. В режиме обычного диалога/обсуждения карта НЕ должна вытягиваться.

1. Пользователь ХОЧЕТ вытянуть карту СЕЙЧАС (отвечай "ДА") ТОЛЬКО если:
   - Явно просит вытянуть карту: "вытяни карту", "хочу карту", "давай карту", "вытяни", "вытащи карту"
   - Соглашается на ПРЕДЛОЖЕНИЕ вытянуть карту: отвечает "да", "согласен", "хорошо", "ок" НА ПРЕДЛОЖЕНИЕ типа "Хочешь вытянуть карту?" или "Вытяни карту?"
   - Просит гадать или предсказывать: "гадай", "предскажи", "погадай"

2. Пользователь НЕ хочет вытянуть карту (отвечай "НЕТ") если:
   - Задает обычный вопрос: "Что меня ждет?", "Расскажи про работу", "Что означает эта карта?"
   - Отвечает на вопрос гадалки о его жизни/ситуации: "Я работаю программистом", "У меня есть парень", "Да, я так и делаю"
   - Комментирует ответ гадалки, делится своими мыслями: "Это интересно", "Я согласен", "Да, это правда"
   - Ведет обычный диалог, обсуждает что-то: "Я думаю так", "Мне кажется", "Хорошо, понял"
   - Соглашается с интерпретацией карты: "да, это правда", "согласен, я так и делаю", "точно, это про меня"
   - Делится опытом или рассказывает о себе: "Я всегда так делаю", "У меня такая ситуация"
   - Использует слова "да", "согласен" в ответ на вопрос гадалки (не на предложение вытянуть карту)
   - Просто задает вопрос без просьбы вытянуть карту
   - ВЕДЕТ ОБЫЧНЫЙ ДИАЛОГ ИЛИ ОБСУЖДЕНИЕ без явной просьбы вытянуть карту

ВАЖНО: 
- Если пользователь просто задает вопрос БЕЗ явной просьбы вытянуть карту - отвечай "НЕТ"
- Если пользователь ведет диалог, обсуждает, отвечает на вопросы БЕЗ явной просьбы вытянуть карту - отвечай "НЕТ"
- Карта вытягивается ТОЛЬКО когда пользователь явно соглашается на предложение вытянуть карту или явно просит вытянуть карту
- В режиме обычного общения/диалога карта НЕ должна вытягиваться

Отвечай ТОЛЬКО одним словом: "ДА" или "НЕТ"."""

    context_messages.append({
        "role": "system",
        "content": intent_prompt
    })
    
    # Формируем запрос с учетом контекста последнего сообщения ассистента
    if last_assistant_msg and ("вытянуть карту" in last_assistant_msg.lower() or "вытяни карту" in last_assistant_msg.lower()):
        # Если последнее сообщение было предложением вытянуть карту
        context_query = f"Последнее сообщение гадалки было: '{last_assistant_msg}'. Пользователь ответил: '{user_message}'. Определи, соглашается ли пользователь вытянуть карту или просто отвечает на вопрос/общается."
    else:
        # Если последнее сообщение было обычным вопросом или комментарием
        context_query = f"Определи намерение пользователя в следующем сообщении: '{user_message}'. Обрати внимание на контекст разговора - если это обычный диалог или ответ на вопрос, карту вытягивать НЕ нужно."
    
    context_messages.append({
        "role": "user",
        "content": context_query
    })
    
    # Проверяем баланс перед запросом
    user_balance = billing.get_balance(user_id)
    if user_balance <= 0:
        return False
    
    # Отправляем запрос к LLM
    result = await llm_client.chat_completion(context_messages, temperature=0.3)
    
    if result and result.get("content"):
        # Списываем токены
        usage = result.get("usage", {})
        total_tokens = usage.get("total_tokens", 0)
        if total_tokens > 0:
            billing.spend_tokens(
                user_id=user_id,
                tokens_used=total_tokens,
                transaction_type="intent_check",
                description="Поиск истинных желаний"
            )
        
        # Проверяем ответ LLM
        response_upper = result["content"].strip().upper()
        return "ДА" in response_upper or "YES" in response_upper
    
    # Если LLM не ответил, по умолчанию не выдаем карту
    return False


async def should_suggest_card_for_question(user_message: str, history: List[Dict[str, str]], user_id: int) -> bool:
    """
    Определяет, стоит ли предлагать вытянуть карту на уточняющий вопрос пользователя
    
    Args:
        user_message: Текст сообщения пользователя
        user_id: ID пользователя
        history: История разговора
        
    Returns:
        True если стоит предложить карту
    """
    # Формируем контекст для LLM
    context_messages = []
    
    # Добавляем последние сообщения из истории
    recent_messages = history[-4:] if len(history) > 4 else history
    for msg in recent_messages:
        if "[Карта Таро" not in msg["content"]:
            context_messages.append({
                "role": msg["role"],
                "content": msg["content"]
            })
    
    # Системный промпт для определения, стоит ли предлагать карту
    suggest_prompt = """Ты помощник, который определяет, стоит ли предложить пользователю вытянуть карту Таро на его уточняющий вопрос.

Пользователь уже получил интерпретацию карты и задает уточняющий вопрос.

Предложить карту (отвечай "ДА") если:
- Вопрос действительно важный и глубокий
- Вопрос требует предсказания или гадания
- Вопрос связан с будущим, судьбой, отношениями, работой и т.д.

НЕ предлагать карту (отвечай "НЕТ") если:
- Это просто комментарий или согласие: "да", "понятно", "спасибо"
- Это уточнение без глубокого смысла
- Пользователь просто благодарит или комментирует

Отвечай ТОЛЬКО одним словом: "ДА" или "НЕТ"."""

    context_messages.append({
        "role": "system",
        "content": suggest_prompt
    })
    
    context_messages.append({
        "role": "user",
        "content": f"Пользователь задал уточняющий вопрос после интерпретации карты: '{user_message}'. Стоит ли предложить ему вытянуть карту на этот вопрос?"
    })
    
    # Проверяем баланс
    user_balance = billing.get_balance(user_id)
    if user_balance <= 0:
        return False
    
    # Отправляем запрос к LLM
    result = await llm_client.chat_completion(context_messages, temperature=0.3)
    
    if result and result.get("content"):
        # Списываем токены
        usage = result.get("usage", {})
        total_tokens = usage.get("total_tokens", 0)
        if total_tokens > 0:
            billing.spend_tokens(
                user_id=user_id,
                tokens_used=total_tokens,
                transaction_type="intent_check",
                description="Определение необходимости предложить карту"
            )
        
        # Проверяем ответ LLM
        response_upper = result["content"].strip().upper()
        return "ДА" in response_upper or "YES" in response_upper
    
    # По умолчанию не предлагаем
    return False


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /start"""
    user_id = update.effective_user.id
    
    # Получаем или создаем пользователя в биллинге (выдает стартовые жетоны)
    balance, is_new = billing.get_or_create_user(user_id)
    
    welcome_message = """🔮 Привет! Я мудрая гадалка на картах Таро.

Я помогу тебе найти ответы на твои вопросы через древнюю мудрость карт Таро. 

Просто расскажи мне о том, что тебя волнует, и я предложу вытянуть карту для ответа на твой вопрос.

Начни с того, что хочешь узнать! ✨"""
    
    if is_new:
        welcome_message += f"\n\n✨ Тебе начислено {int(billing.STARTING_JETONS)} магических жетонов для начала!"
    
    await update.message.reply_text(welcome_message)
    
    # Очищаем историю при новом старте
    chat_memory.clear_history(user_id)


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик текстовых сообщений"""
    user_id = update.effective_user.id
    user_message = update.message.text
    
    if not user_message:
        return
    
    # Валидируем запрос пользователя перед обработкой
    is_valid, rejection_message = await validator.validate_request(user_message, user_id)
    
    if not is_valid:
        # Если запрос не прошел валидацию, отправляем сообщение об отказе
        await update.message.reply_text(rejection_message)
        return
    
    # Сохраняем сообщение пользователя
    chat_memory.add_message(user_id, "user", user_message)
    
    # Получаем историю разговора
    history = chat_memory.get_history(user_id, limit=16)
    
    # Формируем сообщения для LLM в правильном порядке:
    # 1. Системный промпт (добавится автоматически в chat_completion)
    # 2. Последняя вытянутая карта (если есть) - как отдельное сообщение
    # 3. Последний вопрос пользователя
    # 4. Вся остальная история
    # 5. Текущее сообщение пользователя
    
    messages = []
    
    # Ищем последнюю вытянутую карту в истории
    last_card = None
    for msg in history:
        if "[Карта Таро" in msg["content"]:
            last_card = msg["content"]
    
    # Ищем последний вопрос пользователя (до текущего сообщения)
    last_user_question = None
    for i in range(len(history) - 1, -1, -1):
        msg = history[i]
        if msg["role"] == "user" and msg["content"] != user_message:
            last_user_question = msg["content"]
            break
    
    # Ищем последнее сообщение ассистента (важно для понимания контекста согласия)
    last_assistant_message = None
    for i in range(len(history) - 1, -1, -1):
        msg = history[i]
        if msg["role"] == "assistant" and "[Карта Таро" not in msg["content"]:
            last_assistant_message = msg["content"]
            break
    
    # Если есть последняя карта, добавляем информацию о ней сразу после системного промпта
    # Используем роль "assistant" чтобы это было отдельным сообщением после системного промпта
    if last_card:
        # Извлекаем название карты из сообщения
        card_name = last_card.split("'")[1] if "'" in last_card else "карта"
        messages.insert(0, {
            "role": "assistant",
            "content": f"📿 Контекст: Последняя вытянутая карта Таро - '{card_name}'. Эта карта была вытянута для предыдущего вопроса пользователя."
        })
    
    # Добавляем последнее сообщение ассистента, если оно содержит предложение вытянуть карту
    # Это важно для понимания, что "да" - это согласие на предложение
    if last_assistant_message and ("вытянуть карту" in last_assistant_message.lower() or 
                                    "вытяни карту" in last_assistant_message.lower() or
                                    "вытащи карту" in last_assistant_message.lower()):
        messages.append({
            "role": "assistant",
            "content": f"📿 Контекст: В последнем сообщении я предложила вытянуть карту: '{last_assistant_message}'"
        })
    
    # Добавляем последний вопрос пользователя, если он есть
    if last_user_question:
        messages.append({
            "role": "user",
            "content": f"Последний вопрос пользователя: {last_user_question}"
        })
    
    # Добавляем всю остальную историю (кроме служебных сообщений о картах и текущего сообщения)
    for msg in history:
        # Пропускаем:
        # - служебные сообщения о картах
        # - текущее сообщение пользователя
        # - последний вопрос пользователя (он уже добавлен отдельно)
        if "[Карта Таро" not in msg["content"] and msg["content"] != user_message:
            if msg["content"] != last_user_question or msg["role"] != "user":
                messages.append({
                    "role": msg["role"],
                    "content": msg["content"]
                })
    
    # Добавляем текущее сообщение пользователя в конец
    # Если последнее сообщение ассистента содержало предложение вытянуть карту,
    # а текущее сообщение - это согласие, добавляем явный контекст
    user_message_to_send = user_message
    if last_assistant_message and ("вытянуть карту" in last_assistant_message.lower() or 
                                    "вытяни карту" in last_assistant_message.lower() or
                                    "вытащи карту" in last_assistant_message.lower()):
        # Проверяем, является ли текущее сообщение согласием
        agreement_words = ["да", "согласен", "хорошо", "ок", "окей", "давай", "вытяни", "вытащи"]
        if user_message.lower().strip() in agreement_words or any(word in user_message.lower() for word in agreement_words if len(word) > 3):
            # Добавляем явный контекст для LLM
            user_message_to_send = f"[Пользователь соглашается вытянуть карту после моего предложения] {user_message}"
    
    messages.append({
        "role": "user",
        "content": user_message_to_send
    })
    
    # Получаем определение tools
    tools = llm_client.get_tools_definition()
    
    logging.info(f"[USER {user_id}] Отправка запроса к LLM с tool calling. Сообщений в контексте: {len(messages)}")
    
    # Проверяем баланс перед запросом к LLM
    user_balance = billing.get_balance(user_id)
    if user_balance <= 0:
        await update.message.reply_text(
            "💎 У тебя закончились магические жетоны! Используй команду /balance чтобы проверить баланс."
        )
        return
    
    # Отправляем запрос к LLM с tool calling
    await update.message.chat.send_action("typing")
    
    result = await llm_client.chat_completion(messages, tools=tools)
    
    if not result:
        await update.message.reply_text("Извини, сейчас я не могу ответить. Попробуй позже.")
        return
    
    # Проверяем, вызвал ли LLM функцию вытягивания карты
    tool_calls = result.get("tool_calls")
    
    if tool_calls:
        # LLM вызвал функцию вытягивания карты
        for tool_call in tool_calls:
            if tool_call.get("function", {}).get("name") == "draw_tarot_card":
                # Получаем параметры функции
                function_args = json.loads(tool_call.get("function", {}).get("arguments", "{}"))
                question = function_args.get("question", user_message)
                
                logging.info(f"[USER {user_id}] LLM вызвал функцию draw_tarot_card для вопроса: {question}")
                
                # Вытягиваем карту
                card_data = tarot_db.get_random_card()
                
                if card_data:
                    card_id, card_name, image_data = card_data
                    
                    # Отправляем изображение карты
                    photo = BytesIO(image_data)
                    photo.name = f"card_{card_id}.jpg"
                    
                    await update.message.reply_photo(
                        photo=photo,
                        caption=f"🔮 Карта выбрана: {card_name}\n\nСейчас я расскажу тебе, что она означает..."
                    )
                    
                    # Добавляем информацию о карте в историю
                    card_message = f"[Карта Таро '{card_name}' была вытянута]"
                    chat_memory.add_message(user_id, "assistant", card_message)
                    
                    # Добавляем результат функции в историю для LLM
                    messages.append({
                        "role": "assistant",
                        "content": None,
                        "tool_calls": tool_calls
                    })
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.get("id"),
                        "content": json.dumps({"card_name": card_name, "card_id": card_id, "question": question})
                    })
                    
                    # Отправляем запрос к LLM для интерпретации карты
                    await update.message.chat.send_action("typing")
                    interpretation_result = await llm_client.chat_completion(messages)
                    
                    if interpretation_result and interpretation_result.get("content"):
                        usage = interpretation_result.get("usage", {})
                        total_tokens = usage.get("total_tokens", 0)
                        
                        # Списываем токены за оба запроса
                        if total_tokens > 0:
                            # Токены за первый запрос (tool calling)
                            first_usage = result.get("usage", {})
                            first_tokens = first_usage.get("total_tokens", 0)
                            total_tokens += first_tokens
                            
                            success = billing.spend_tokens(
                            user_id=user_id,
                            tokens_used=total_tokens,
                            transaction_type="llm_request",
                            description="Обращение к картам Таро"
                        )
                        
                        if not success:
                            await update.message.reply_text("💎 Недостаточно магических жетонов для выполнения запроса. Используй /balance чтобы проверить баланс.")
                            return
                        
                        response_content = interpretation_result["content"]
                        chat_memory.add_message(user_id, "assistant", response_content)
                        await update.message.reply_text(response_content)
                        logging.info(f"[USER {user_id}] Карта вытянута и интерпретирована: {card_name}")
                    else:
                        await update.message.reply_text("Извини, не удалось интерпретировать карту.")
                else:
                    await update.message.reply_text("К сожалению, не удалось выбрать карту. Попробуй еще раз позже.")
                    logging.error(f"[USER {user_id}] Не удалось получить карту из БД")
                return
    
    # Если функция не была вызвана, просто отвечаем на сообщение
    if result and result.get("content"):
        # Получаем информацию о токенах
        usage = result.get("usage", {})
        total_tokens = usage.get("total_tokens", 0)
        
        # Списываем токены
        if total_tokens > 0:
            success = billing.spend_tokens(
                user_id=user_id,
                tokens_used=total_tokens,
                transaction_type="llm_request",
                description="Обращение к картам Таро"
            )
            
            if not success:
                await update.message.reply_text(
                    "💎 Недостаточно магических жетонов для выполнения запроса. Используй /balance чтобы проверить баланс."
                )
                return
        
        response_content = result["content"]
        
        # Сохраняем ответ ассистента
        chat_memory.add_message(user_id, "assistant", response_content)
        
        # Отправляем ответ пользователю
        await update.message.reply_text(response_content)
        
        # Если функция не была вызвана, просто отвечаем на сообщение
        # LLM сам решит, нужно ли предлагать карту в ответе
    else:
        await update.message.reply_text(
            "Извини, сейчас я не могу ответить. Попробуй позже."
        )


async def clear_history(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /clear - очистка истории"""
    user_id = update.effective_user.id
    chat_memory.clear_history(user_id)
    await update.message.reply_text("✨ История разговора очищена. Можешь начать заново!")


async def show_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /balance - показ баланса магических жетонов"""
    user_id = update.effective_user.id
    
    # Получаем или создаем пользователя
    balance, is_new = billing.get_or_create_user(user_id)
    
    # Получаем последние транзакции
    transactions = billing.get_transaction_history(user_id, limit=5)
    
    message = f"💎 Твой баланс: {int(balance)} магических жетонов\n\n"
    
    if transactions:
        message += "📜 Последние обращения к магии:\n"
        for trans in transactions[:3]:  # Показываем только последние 3
            if trans['jetons_spent'] > 0:
                message += f"  • -{int(trans['jetons_spent'])} жетонов\n"
            else:
                message += f"  • +{int(abs(trans['jetons_spent']))} жетонов (бонус)\n"
    
    message += f"\n📊 Для детальной статистики используй команду /stats"
    
    await update.message.reply_text(message)


async def show_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /stats - открытие веб-приложения со статистикой"""
    user_id = update.effective_user.id
    
    # URL веб-приложения
    webapp_url = os.getenv("WEBAPP_URL", "http://localhost:5000")
    
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    
    keyboard = [
        [InlineKeyboardButton("📊 Открыть статистику", web_app={"url": f"{webapp_url}/?user_id={user_id}"})]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        "🔮 Открой веб-приложение для просмотра детальной статистики магических жетонов!",
        reply_markup=reply_markup
    )


def main():
    """Основная функция запуска бота"""
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
    
    if not bot_token:
        logger.error("TELEGRAM_BOT_TOKEN не установлен!")
        return
    
    # Создаем приложение
    application = Application.builder().token(bot_token).build()
    
    # Регистрируем обработчики
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("clear", clear_history))
    application.add_handler(CommandHandler("balance", show_balance))
    application.add_handler(CommandHandler("stats", show_stats))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    # Запускаем бота
    logger.info("Бот запущен...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

