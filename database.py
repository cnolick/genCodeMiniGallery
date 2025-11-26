"""
Модуль для работы с базой данных карт Таро
"""
import sqlite3
import random
import os
from typing import Optional, Tuple


class TarotDatabase:
    """Класс для работы с базой данных карт Таро"""
    
    def __init__(self, db_path: str = "data/tarot_bot.db"):
        self.db_path = db_path
        self._ensure_db_exists()
    
    def _ensure_db_exists(self):
        """Проверяет существование БД и создает подключение"""
        if not os.path.exists(self.db_path):
            os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
    
    def get_random_card(self) -> Optional[Tuple[int, str, bytes]]:
        """
        Получает случайную карту из БД
        
        Returns:
            Tuple[card_id, name_ru, image_data] или None если карт нет
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Проверяем существование таблицы
            cursor.execute("""
                SELECT name FROM sqlite_master 
                WHERE type='table' AND name='tarot_cards'
            """)
            if not cursor.fetchone():
                conn.close()
                print("Таблица tarot_cards не найдена в БД")
                return None
            
            # Выбираем случайную карту используя ORDER BY RANDOM()
            cursor.execute(
                "SELECT id, name_ru, image_data FROM tarot_cards ORDER BY RANDOM() LIMIT 1"
            )
            result = cursor.fetchone()
            
            conn.close()
            
            if result:
                return (result[0], result[1], result[2])
            return None
            
        except sqlite3.Error as e:
            print(f"Ошибка при работе с БД: {e}")
            return None
    
    def get_card_by_id(self, card_id: int) -> Optional[Tuple[int, str, bytes]]:
        """
        Получает карту по ID
        
        Args:
            card_id: ID карты
            
        Returns:
            Tuple[card_id, name_ru, image_data] или None
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute(
                "SELECT id, name_ru, image_data FROM tarot_cards WHERE id = ?",
                (card_id,)
            )
            result = cursor.fetchone()
            
            conn.close()
            
            if result:
                return (result[0], result[1], result[2])
            return None
            
        except sqlite3.Error as e:
            print(f"Ошибка при работе с БД: {e}")
            return None

