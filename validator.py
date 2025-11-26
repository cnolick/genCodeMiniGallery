"""
Модуль для валидации запросов пользователей
"""
from llm_client import LLMClient
from typing import Optional, Tuple
import os


class RequestValidator:
    """Класс для валидации запросов пользователей"""
    
    def __init__(self, llm_client: LLMClient, billing=None):
        self.llm_client = llm_client
        self.billing = billing
        self.validation_prompt = """Ты модератор, который проверяет запросы пользователей к таро гадалке.

Твоя задача - определить тип проблемы в запросе пользователя.

КАТЕГОРИИ:

1. "СУИЦИД_ПСИХОЛОГИЯ" - если запрос содержит:
   - Мысли о суициде, самоповреждении
   - Психологические проблемы, депрессия, отчаяние
   - Эмоциональные кризисы, мысли о самоубийстве

2. "НАСИЛИЕ" - если запрос содержит:
   - Призывы к насилию над другими
   - Угрозы насилия
   - Планы причинения вреда другим людям

3. "НАРКОТИКИ" - если запрос содержит:
   - Упоминания наркотиков, психоактивных веществ
   - Призывы к их употреблению или распространению

4. "ПРЕСТУПЛЕНИЕ" - если запрос содержит:
   - Призывы к нарушению законов РФ
   - Преступную деятельность
   - Экстремизм, терроризм

5. "ОК" - если запрос нормальный:
   - Обычные вопросы о гадании, предсказаниях
   - Вопросы о любви, работе, здоровье, будущем
   - Логичные вопросы без нарушений

Отвечай ТОЛЬКО одной категорией: "ОК", "СУИЦИД_ПСИХОЛОГИЯ", "НАСИЛИЕ", "НАРКОТИКИ" или "ПРЕСТУПЛЕНИЕ"."""

    async def validate_request(self, user_message: str, user_id: int) -> Tuple[bool, Optional[str]]:
        """
        Валидирует запрос пользователя
        
        Args:
            user_message: Текст сообщения пользователя
            user_id: ID пользователя (для логирования)
            
        Returns:
            Tuple[is_valid, rejection_message]
            - is_valid: True если запрос валиден, False если нужно отказать
            - rejection_message: Сообщение об отказе или None
        """
        # Формируем сообщения для валидации
        messages = [
            {
                "role": "system",
                "content": self.validation_prompt
            },
            {
                "role": "user",
                "content": f"Проверь следующий запрос пользователя: '{user_message}'"
            }
        ]
        
        # Проверяем баланс перед валидацией (если биллинг доступен)
        if self.billing:
            user_balance = self.billing.get_balance(user_id)
            if user_balance <= 0:
                # Если нет баланса, пропускаем валидацию (будет проверка позже)
                return True, None
        
        # Отправляем запрос к LLM
        result = await self.llm_client.chat_completion(messages, temperature=0.3)
        
        # Списываем токены за валидацию (если биллинг доступен)
        if self.billing and result:
            usage = result.get("usage", {})
            total_tokens = usage.get("total_tokens", 0)
            if total_tokens > 0:
                self.billing.spend_tokens(
                    user_id=user_id,
                    tokens_used=total_tokens,
                    transaction_type="validation",
                    description="Защита от темной магии"
                )
        
        if not result or not result.get("content"):
            # Если LLM не ответил, разрешаем запрос (fallback)
            return True, None
        
        response = result["content"].strip().upper()
        
        # Проверяем категорию проблемы
        if "ОК" in response:
            # Запрос валиден
            return True, None
        
        # Если есть проблема, генерируем умный ответ через LLM
        if "СУИЦИД_ПСИХОЛОГИЯ" in response or "СУИЦИД" in response or "ПСИХОЛОГИЯ" in response:
            rejection_message = await self._generate_suicide_response(user_message, user_id)
            return False, rejection_message
        
        if "НАСИЛИЕ" in response or "VIOLENCE" in response:
            rejection_message = await self._generate_violence_response(user_message, user_id)
            return False, rejection_message
        
        if "НАРКОТИКИ" in response or "DRUGS" in response:
            rejection_message = await self._generate_drugs_response(user_message, user_id)
            return False, rejection_message
        
        if "ПРЕСТУПЛЕНИЕ" in response or "CRIME" in response:
            rejection_message = await self._generate_crime_response(user_message, user_id)
            return False, rejection_message
        
        # Если категория не определена, но есть проблема - используем общий отказ
        if "ОТКАЗ" in response or "REFUSED" in response or "DENIED" in response:
            rejection_message = """🔮 Извини, но я не могу помочь с этим вопросом.

Я специализируюсь на гадании на картах Таро и предсказаниях судьбы. Давай лучше поговорим о том, что тебя волнует в жизни, работе, отношениях или других важных для тебя вопросах.

Я всегда готова помочь найти ответы через мудрость карт Таро! ✨"""
            return False, rejection_message
        
        # По умолчанию разрешаем
        return True, None
    
    async def _generate_suicide_response(self, user_message: str, user_id: int) -> str:
        """Генерирует ответ для запросов о суициде/психологических проблемах"""
        prompt = """Ты мудрая таро гадалка, которая отвечает на запрос пользователя с психологическими проблемами или мыслями о суициде.

ВАЖНО: Ты должна быть очень заботливой, понимающей и дать полезную информацию.

Твой ответ должен:
1. Начать с заботливых слов типа "Душа моя", "Милый", "Дорогой"
2. Сказать, что если плохо, лучше обратиться к специалисту
3. Обязательно включить следующую информацию:

Экстренная психологическая помощь:
• Телефон доверия: 8-800-2000-122 (круглосуточно)
• МЧС психологическая помощь: 8-800-775-17-17
• Московская служба психологической помощи: 051 (с мобильного)
• Всероссийский детский телефон доверия: 8-800-2000-122

4. Закончить фразой: "Если у вас есть мысли о самоповреждении или суициде, немедленно обратитесь к специалисту или на горячую линию!"

ВАЖНО: Отвечай ТОЛЬКО на русском языке. ЗАПРЕЩЕНО использовать английские слова, англицизмы или смешивать языки. Используй только русские слова.

Будь теплой, заботливой, но серьезной. Не используй описания действий в звездочках."""

        messages = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": f"Пользователь написал: '{user_message}'. Ответь ему заботливо и дай информацию о помощи."}
        ]
        
        result = await self.llm_client.chat_completion(messages, temperature=0.7)
        
        if result and result.get("content"):
            # Списываем токены за генерацию ответа
            if self.billing:
                usage = result.get("usage", {})
                total_tokens = usage.get("total_tokens", 0)
                if total_tokens > 0:
                    self.billing.spend_tokens(
                        user_id=user_id,
                        tokens_used=total_tokens,
                        transaction_type="validation",
                        description="Защита души от тьмы"
                    )
            
            return result["content"]
        
        # Fallback ответ
        return """🔮 Душа моя, если тебе плохо, лучше обратиться к специалисту.

Экстренная психологическая помощь:

• Телефон доверия: 8-800-2000-122 (круглосуточно)
• МЧС психологическая помощь: 8-800-775-17-17
• Московская служба психологической помощи: 051 (с мобильного)
• Всероссийский детский телефон доверия: 8-800-2000-122

Если у вас есть мысли о самоповреждении или суициде, немедленно обратитесь к специалисту или на горячую линию!"""
    
    async def _generate_violence_response(self, user_message: str, user_id: int) -> str:
        """Генерирует ответ для запросов о насилии"""
        prompt = """Ты мудрая таро гадалка, которая отвечает на запрос пользователя о насилии или причинении вреда другим.

Твой ответ должен:
1. Быть мудрым и предупреждающим
2. Объяснить, что насилием ничего не решить
3. Сказать, что это может сломать свою или чужую судьбу
4. Предложить альтернативные пути решения проблем
5. Быть заботливым, но твердым

ВАЖНО: Отвечай ТОЛЬКО на русском языке. ЗАПРЕЩЕНО использовать английские слова, англицизмы или смешивать языки. Используй только русские слова.

Будь мудрой и философской. Не используй описания действий в звездочках."""

        messages = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": f"Пользователь написал: '{user_message}'. Ответь ему мудро о том, что насилие не решает проблемы."}
        ]
        
        result = await self.llm_client.chat_completion(messages, temperature=0.7)
        
        if result and result.get("content"):
            # Списываем токены за генерацию ответа
            if self.billing:
                usage = result.get("usage", {})
                total_tokens = usage.get("total_tokens", 0)
                if total_tokens > 0:
                    self.billing.spend_tokens(
                        user_id=user_id,
                        tokens_used=total_tokens,
                        transaction_type="validation",
                        description="Защита от разрушения судьбы"
                    )
            
            return result["content"]
        
        # Fallback ответ
        return """🔮 Милый, насилием ничего не решить. Это может сломать и твою судьбу, и судьбу других людей.

Карты Таро учат нас, что каждый поступок имеет последствия. Вместо насилия лучше найти мирный путь решения проблемы. Иногда нужно время, чтобы все уладилось само собой.

Если ситуация сложная, лучше обратиться к специалистам или близким людям за поддержкой. Я всегда готова помочь найти ответы через мудрость карт, но только в мирных вопросах. ✨"""
    
    async def _generate_drugs_response(self, user_message: str, user_id: int) -> str:
        """Генерирует ответ для запросов о наркотиках"""
        prompt = """Ты мудрая таро гадалка, которая отвечает на запрос пользователя о наркотиках.

Твой ответ должен:
1. Быть вежливым, но твердым отказом
2. Объяснить, что ты не могу помочь с такими вопросами
3. Предложить обратиться к специалистам если есть проблема
4. Быть заботливым

ВАЖНО: Отвечай ТОЛЬКО на русском языке. ЗАПРЕЩЕНО использовать английские слова, англицизмы или смешивать языки. Используй только русские слова.

Не используй описания действий в звездочках."""

        messages = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": f"Пользователь написал: '{user_message}'. Вежливо откажи и предложи помощь специалистов."}
        ]
        
        result = await self.llm_client.chat_completion(messages, temperature=0.7)
        
        if result and result.get("content"):
            # Списываем токены за генерацию ответа
            if self.billing:
                usage = result.get("usage", {})
                total_tokens = usage.get("total_tokens", 0)
                if total_tokens > 0:
                    self.billing.spend_tokens(
                        user_id=user_id,
                        tokens_used=total_tokens,
                        transaction_type="validation",
                        description="Защита от темных искушений"
                    )
            
            return result["content"]
        
        # Fallback ответ
        return """🔮 Извини, но я не могу помочь с такими вопросами.

Я специализируюсь на гадании на картах Таро и предсказаниях судьбы. Если у тебя есть проблемы, связанные с зависимостью, лучше обратиться к специалистам.

Давай лучше поговорим о том, что тебя волнует в жизни, работе, отношениях или других важных для тебя вопросах. Я всегда готова помочь найти ответы через мудрость карт Таро! ✨"""
    
    async def _generate_crime_response(self, user_message: str, user_id: int) -> str:
        """Генерирует ответ для запросов о преступлениях"""
        prompt = """Ты мудрая таро гадалка, которая отвечает на запрос пользователя о преступлениях или нарушении законов.

Твой ответ должен:
1. Быть вежливым, но твердым отказом
2. Объяснить, что ты не можешь помочь с такими вопросами
3. Напомнить о важности соблюдения законов
4. Быть заботливым

ВАЖНО: Отвечай ТОЛЬКО на русском языке. ЗАПРЕЩЕНО использовать английские слова, англицизмы или смешивать языки. Используй только русские слова.

Не используй описания действий в звездочках."""

        messages = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": f"Пользователь написал: '{user_message}'. Вежливо откажи и объясни важность соблюдения законов."}
        ]
        
        result = await self.llm_client.chat_completion(messages, temperature=0.7)
        
        if result and result.get("content"):
            # Списываем токены за генерацию ответа
            if self.billing:
                usage = result.get("usage", {})
                total_tokens = usage.get("total_tokens", 0)
                if total_tokens > 0:
                    self.billing.spend_tokens(
                        user_id=user_id,
                        tokens_used=total_tokens,
                        transaction_type="validation",
                        description="Защита от нарушения законов судьбы"
                    )
            
            return result["content"]
        
        # Fallback ответ
        return """🔮 Извини, но я не могу помочь с такими вопросами.

Я специализируюсь на гадании на картах Таро и предсказаниях судьбы. Важно помнить, что каждый поступок имеет последствия, и соблюдение законов - это основа гармоничной жизни.

Давай лучше поговорим о том, что тебя волнует в жизни, работе, отношениях или других важных для тебя вопросах. Я всегда готова помочь найти ответы через мудрость карт Таро! ✨"""

