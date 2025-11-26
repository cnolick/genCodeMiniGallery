"""
Модуль для работы с биллингом (магические жетоны)
"""
import sqlite3
import os
from typing import Optional, Tuple
from datetime import datetime


class BillingManager:
    """Класс для управления биллингом пользователей"""
    
    # Конвертация: 10000 токенов = 10 жетонов, т.е. 1000 токенов = 1 жетон
    TOKENS_PER_JETON = 1000
    STARTING_JETONS = 1000  # Стартовые жетоны для новых пользователей
    
    def __init__(self, db_path: str = "data/billing.db"):
        self.db_path = db_path
        self._init_database()
    
    def _init_database(self):
        """Инициализирует базу данных для биллинга"""
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Таблица балансов пользователей
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS user_balance (
                user_id INTEGER PRIMARY KEY,
                balance REAL NOT NULL DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Таблица транзакций
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                tokens_used INTEGER NOT NULL,
                jetons_spent REAL NOT NULL,
                transaction_type TEXT NOT NULL,
                description TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES user_balance(user_id)
            )
        """)
        
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_user_id_transactions ON transactions(user_id)
        """)
        
        conn.commit()
        conn.close()
    
    def get_or_create_user(self, user_id: int) -> Tuple[float, bool]:
        """
        Получает баланс пользователя или создает нового с стартовыми жетонами
        
        Args:
            user_id: ID пользователя Telegram
            
        Returns:
            Tuple[balance, is_new_user] - баланс и флаг нового пользователя
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Проверяем существование пользователя
            cursor.execute("SELECT balance FROM user_balance WHERE user_id = ?", (user_id,))
            result = cursor.fetchone()
            
            if result:
                conn.close()
                return (result[0], False)
            
            # Создаем нового пользователя со стартовыми жетонами
            cursor.execute("""
                INSERT INTO user_balance (user_id, balance)
                VALUES (?, ?)
            """, (user_id, self.STARTING_JETONS))
            
            # Записываем транзакцию начисления стартовых жетонов
            cursor.execute("""
                INSERT INTO transactions (user_id, tokens_used, jetons_spent, transaction_type, description)
                VALUES (?, ?, ?, ?, ?)
            """, (user_id, 0, -self.STARTING_JETONS, "bonus", f"Стартовые жетоны для нового пользователя"))
            
            conn.commit()
            conn.close()
            
            return (self.STARTING_JETONS, True)
            
        except sqlite3.Error as e:
            print(f"Ошибка при работе с биллингом: {e}")
            return (0, False)
    
    def get_balance(self, user_id: int) -> float:
        """
        Получает баланс пользователя
        
        Args:
            user_id: ID пользователя Telegram
            
        Returns:
            Баланс в жетонах
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute("SELECT balance FROM user_balance WHERE user_id = ?", (user_id,))
            result = cursor.fetchone()
            
            conn.close()
            
            if result:
                return result[0]
            return 0.0
            
        except sqlite3.Error as e:
            print(f"Ошибка при получении баланса: {e}")
            return 0.0
    
    def tokens_to_jetons(self, tokens: int) -> float:
        """
        Конвертирует токены в жетоны
        
        Args:
            tokens: Количество токенов
            
        Returns:
            Количество жетонов
        """
        return tokens / self.TOKENS_PER_JETON
    
    def spend_tokens(self, user_id: int, tokens_used: int, transaction_type: str = "llm_request", description: str = "") -> bool:
        """
        Списывает токены с баланса пользователя
        
        Args:
            user_id: ID пользователя Telegram
            tokens_used: Количество использованных токенов
            transaction_type: Тип транзакции
            description: Описание транзакции
            
        Returns:
            True если списание успешно, False если недостаточно средств
        """
        try:
            jetons_spent = self.tokens_to_jetons(tokens_used)
            
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Получаем текущий баланс
            cursor.execute("SELECT balance FROM user_balance WHERE user_id = ?", (user_id,))
            result = cursor.fetchone()
            
            if not result:
                # Если пользователя нет, создаем его
                self.get_or_create_user(user_id)
                cursor.execute("SELECT balance FROM user_balance WHERE user_id = ?", (user_id,))
                result = cursor.fetchone()
            
            current_balance = result[0]
            
            # Проверяем достаточность средств
            if current_balance < jetons_spent:
                conn.close()
                return False
            
            # Списываем жетоны
            new_balance = current_balance - jetons_spent
            cursor.execute("""
                UPDATE user_balance 
                SET balance = ?, updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ?
            """, (new_balance, user_id))
            
            # Записываем транзакцию
            cursor.execute("""
                INSERT INTO transactions (user_id, tokens_used, jetons_spent, transaction_type, description)
                VALUES (?, ?, ?, ?, ?)
            """, (user_id, tokens_used, jetons_spent, transaction_type, description))
            
            conn.commit()
            conn.close()
            
            return True
            
        except sqlite3.Error as e:
            print(f"Ошибка при списании токенов: {e}")
            return False
    
    def add_jetons(self, user_id: int, jetons: float, description: str = "") -> bool:
        """
        Добавляет жетоны на баланс пользователя
        
        Args:
            user_id: ID пользователя Telegram
            jetons: Количество жетонов для добавления
            description: Описание транзакции
            
        Returns:
            True если успешно
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Получаем текущий баланс
            cursor.execute("SELECT balance FROM user_balance WHERE user_id = ?", (user_id,))
            result = cursor.fetchone()
            
            if not result:
                # Если пользователя нет, создаем его
                self.get_or_create_user(user_id)
                cursor.execute("SELECT balance FROM user_balance WHERE user_id = ?", (user_id,))
                result = cursor.fetchone()
            
            current_balance = result[0]
            new_balance = current_balance + jetons
            
            # Обновляем баланс
            cursor.execute("""
                UPDATE user_balance 
                SET balance = ?, updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ?
            """, (new_balance, user_id))
            
            # Записываем транзакцию
            cursor.execute("""
                INSERT INTO transactions (user_id, tokens_used, jetons_spent, transaction_type, description)
                VALUES (?, ?, ?, ?, ?)
            """, (user_id, 0, jetons, "bonus", description))
            
            conn.commit()
            conn.close()
            
            return True
            
        except sqlite3.Error as e:
            print(f"Ошибка при добавлении жетонов: {e}")
            return False
    
    def get_transaction_history(self, user_id: int, limit: int = 10) -> list:
        """
        Получает историю транзакций пользователя
        
        Args:
            user_id: ID пользователя Telegram
            limit: Максимальное количество транзакций
            
        Returns:
            Список транзакций
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT tokens_used, jetons_spent, transaction_type, description, created_at
                FROM transactions
                WHERE user_id = ?
                ORDER BY created_at DESC
                LIMIT ?
            """, (user_id, limit))
            
            transactions = []
            for row in cursor.fetchall():
                transactions.append({
                    'tokens_used': row[0],
                    'jetons_spent': row[1],
                    'transaction_type': row[2],
                    'description': row[3],
                    'created_at': row[4]
                })
            
            conn.close()
            return transactions
            
        except sqlite3.Error as e:
            print(f"Ошибка при получении истории транзакций: {e}")
            return []
    
    def get_user_stats(self, user_id: int) -> dict:
        """
        Получает статистику пользователя
        
        Args:
            user_id: ID пользователя Telegram
            
        Returns:
            Словарь со статистикой
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Получаем баланс
            balance = self.get_balance(user_id)
            
            # Получаем статистику транзакций
            cursor.execute("""
                SELECT 
                    COUNT(*) as total_requests,
                    SUM(tokens_used) as total_tokens,
                    SUM(CASE WHEN jetons_spent > 0 THEN jetons_spent ELSE 0 END) as total_spent
                FROM transactions
                WHERE user_id = ? AND transaction_type != 'bonus'
            """, (user_id,))
            
            row = cursor.fetchone()
            total_requests = row[0] or 0
            total_tokens = row[1] or 0
            total_spent = row[2] or 0.0
            
            # Получаем последние транзакции
            transactions = self.get_transaction_history(user_id, limit=20)
            
            conn.close()
            
            return {
                'balance': balance,
                'total_requests': total_requests,
                'total_tokens': total_tokens,
                'total_spent': total_spent,
                'transactions': transactions
            }
            
        except sqlite3.Error as e:
            print(f"Ошибка при получении статистики: {e}")
            return {
                'balance': 0,
                'total_requests': 0,
                'total_tokens': 0,
                'total_spent': 0,
                'transactions': []
            }

