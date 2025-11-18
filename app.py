from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import httpx
import os
import re
from datetime import datetime, timedelta
import asyncio
from zoneinfo import ZoneInfo
from config import PROVIDERS, MODELS

# Глобальное хранилище для кешированных данных
cached_clocks_data = None
cached_loaders_data = None
cached_flag_data = None
is_generating_clocks = False
is_generating_loaders = False
is_generating_flag = False

def get_moscow_time() -> datetime:
    """Получение текущего московского времени"""
    moscow_tz = ZoneInfo("Europe/Moscow")
    return datetime.now(moscow_tz)

def get_clock_prompt(current_time: str) -> str:
    """Генерация промпта с текущим временем"""
    return f"""Создавай HTML/CSS аналоговых часов, показывающих {current_time}. При желании добавь цифры (или римские числа) и анимированную с помощью CSS секундную стрелку. Сделай верстку адаптивной и используй белый фон. Верни ТОЛЬКО HTML/CSS код без форматирования Markdown и пояснений."""

def get_loader_prompt() -> str:
    """Генерация промпта для элемента загрузки"""
    return """Создай красивый HTML/CSS элемент загрузки в виде знака бесконечности. Используй CSS анимации для плавного вращения или движения. Сделай дизайн современным, стильным и визуально привлекательным. Используй белый фон и сделай верстку адаптивной. Верни ТОЛЬКО HTML/CSS код без форматирования Markdown и пояснений."""

def get_flag_prompt() -> str:
    """Генерация промпта для флага России"""
    return """Создавай HTML/CSS флаг России развивающийся на ветру, но не меняя цвета(можешь добавить переливы и блеск). Верни ТОЛЬКО HTML/CSS код без форматирования Markdown и пояснений."""

def clean_markdown(text: str) -> str:
    """Очистка текста от markdown форматирования"""
    if not text:
        return text
    
    # Удаляем начальные markdown блоки кода
    # Обрабатываем различные варианты: ```html, ```HTML, ```, ```css и т.д.
    
    # Удаляем начальные ``` с любым языком (html, css, javascript и т.д.)
    text = re.sub(r'^```[a-zA-Z]*\s*\n?', '', text, flags=re.MULTILINE)
    
    # Удаляем конечные ```
    text = re.sub(r'\n?```\s*$', '', text, flags=re.MULTILINE)
    
    # Удаляем одиночные ``` в начале и конце строки
    text = text.strip()
    if text.startswith('```'):
        # Находим первую новую строку после ```
        lines = text.split('\n')
        if lines[0].strip() == '```' or lines[0].strip().startswith('```'):
            text = '\n'.join(lines[1:])
        else:
            # Удаляем ``` и все до первого переноса строки
            text = re.sub(r'^```[^\n]*\n?', '', text)
    
    if text.endswith('```'):
        # Находим последнюю строку с ```
        lines = text.split('\n')
        if lines[-1].strip() == '```':
            text = '\n'.join(lines[:-1])
        else:
            # Удаляем ``` в конце
            text = re.sub(r'\n?```\s*$', '', text)
    
    # Удаляем markdown символы в начале строк (для списков и т.д.)
    lines = text.split('\n')
    cleaned_lines = []
    for line in lines:
        # Удаляем markdown символы в начале строки
        line = re.sub(r'^[\s]*[-*+]\s+', '', line)  # Списки
        line = re.sub(r'^[\s]*\d+\.\s+', '', line)  # Нумерованные списки
        line = re.sub(r'^[\s]*#+\s+', '', line)  # Заголовки
        cleaned_lines.append(line)
    
    text = '\n'.join(cleaned_lines)
    
    # Финальная очистка пробелов
    text = text.strip()
    
    # Удаляем возможные оставшиеся markdown блоки
    while text.startswith('```') or text.endswith('```'):
        text = text.strip()
        if text.startswith('```'):
            # Удаляем первую строку с ```
            lines = text.split('\n')
            if lines[0].strip().startswith('```'):
                text = '\n'.join(lines[1:]) if len(lines) > 1 else ''
            else:
                text = text[3:].lstrip()
        if text.endswith('```'):
            # Удаляем последнюю строку с ```
            lines = text.split('\n')
            if lines[-1].strip() == '```':
                text = '\n'.join(lines[:-1]) if len(lines) > 1 else ''
            else:
                text = text[:-3].rstrip()
        text = text.strip()
    
    return text

async def background_clock_generator():
    """Фоновая задача для генерации часов каждую минуту"""
    global cached_clocks_data, is_generating_clocks
    
    while True:
        try:
            if not is_generating_clocks:
                is_generating_clocks = True
                
                # Получаем текущее московское время
                now = get_moscow_time()
                current_time = now.strftime("%H:%M:%S")
                
                # Генерируем промпт с текущим временем
                prompt = get_clock_prompt(current_time)
                
                # Генерируем часы для всех моделей параллельно
                async with httpx.AsyncClient(verify=False, timeout=60.0) as client:
                    tasks = [generate_clock_for_model(client, model_info, prompt) for model_info in MODELS]
                    results = await asyncio.gather(*tasks, return_exceptions=True)
                
                # Обрабатываем результаты и исключения
                processed_results = []
                for i, result in enumerate(results):
                    if isinstance(result, Exception):
                        processed_results.append({
                            "model": MODELS[i]["name"],
                            "provider": MODELS[i]["provider"],
                            "clock_html": None,
                            "error": str(result)
                        })
                    else:
                        processed_results.append(result)
                
                # Сохраняем в кеш
                cached_clocks_data = {
                    "clocks": processed_results,
                    "prompt": prompt,
                    "timestamp": now.isoformat(),
                    "current_time": current_time,
                    "type": "clocks"
                }
                
                print(f"[{current_time}] Часы сгенерированы для {len([r for r in processed_results if r.get('clock_html')])} из {len(processed_results)} моделей")
                
                is_generating_clocks = False
            else:
                print("Пропуск генерации часов - уже идет процесс")
                
        except Exception as e:
            print(f"Ошибка в фоновой генерации часов: {e}")
            is_generating_clocks = False
        
        # Ждем 60 секунд перед следующей генерацией
        await asyncio.sleep(60)

async def background_loader_generator():
    """Фоновая задача для генерации элементов загрузки каждую минуту"""
    global cached_loaders_data, is_generating_loaders
    
    while True:
        try:
            if not is_generating_loaders:
                is_generating_loaders = True
                
                # Получаем текущее московское время
                now = get_moscow_time()
                
                # Генерируем промпт для элемента загрузки
                prompt = get_loader_prompt()
                
                # Генерируем элементы загрузки для всех моделей параллельно
                async with httpx.AsyncClient(verify=False, timeout=60.0) as client:
                    tasks = [generate_clock_for_model(client, model_info, prompt) for model_info in MODELS]
                    results = await asyncio.gather(*tasks, return_exceptions=True)
                
                # Обрабатываем результаты и исключения
                processed_results = []
                for i, result in enumerate(results):
                    if isinstance(result, Exception):
                        processed_results.append({
                            "model": MODELS[i]["name"],
                            "provider": MODELS[i]["provider"],
                            "clock_html": None,
                            "error": str(result)
                        })
                    else:
                        processed_results.append(result)
                
                # Сохраняем в кеш
                cached_loaders_data = {
                    "clocks": processed_results,
                    "prompt": prompt,
                    "timestamp": now.isoformat(),
                    "type": "loaders"
                }
                
                print(f"Элементы загрузки сгенерированы для {len([r for r in processed_results if r.get('clock_html')])} из {len(processed_results)} моделей")
                
                is_generating_loaders = False
            else:
                print("Пропуск генерации элементов загрузки - уже идет процесс")
                
        except Exception as e:
            print(f"Ошибка в фоновой генерации элементов загрузки: {e}")
            is_generating_loaders = False
        
        # Ждем 60 секунд перед следующей генерацией
        await asyncio.sleep(60)

async def background_flag_generator():
    """Фоновая задача для генерации флага России каждую минуту"""
    global cached_flag_data, is_generating_flag
    
    while True:
        try:
            if not is_generating_flag:
                is_generating_flag = True
                
                # Генерируем промпт для флага
                prompt = get_flag_prompt()
                
                # Генерируем флаг для всех моделей параллельно
                async with httpx.AsyncClient(verify=False, timeout=60.0) as client:
                    tasks = [generate_clock_for_model(client, model_info, prompt) for model_info in MODELS]
                    results = await asyncio.gather(*tasks, return_exceptions=True)
                
                # Обрабатываем результаты и исключения
                processed_results = []
                for i, result in enumerate(results):
                    if isinstance(result, Exception):
                        processed_results.append({
                            "model": MODELS[i]["name"],
                            "provider": MODELS[i]["provider"],
                            "clock_html": None,
                            "error": str(result)
                        })
                    else:
                        processed_results.append(result)
                
                # Сохраняем в кеш
                now = get_moscow_time()
                cached_flag_data = {
                    "clocks": processed_results,
                    "prompt": prompt,
                    "timestamp": now.isoformat(),
                    "type": "flag"
                }
                
                print(f"Флаг России сгенерирован для {len([r for r in processed_results if r.get('clock_html')])} из {len(processed_results)} моделей")
                
                is_generating_flag = False
            else:
                print("Пропуск генерации флага - уже идет процесс")
                
        except Exception as e:
            print(f"Ошибка в фоновой генерации флага: {e}")
            is_generating_flag = False
        
        # Ждем 60 секунд перед следующей генерацией
        await asyncio.sleep(60)

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Управление жизненным циклом приложения"""
    # Запускаем фоновые задачи при старте
    print("Запуск фоновой генерации часов, элементов загрузки и флага...")
    asyncio.create_task(background_clock_generator())
    asyncio.create_task(background_loader_generator())
    asyncio.create_task(background_flag_generator())
    
    # Даем время на инициализацию
    await asyncio.sleep(1)
    
    yield
    
    # Очистка при остановке (если нужно)
    print("Остановка фоновой генерации...")

app = FastAPI(lifespan=lifespan)

# Настройка CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", response_class=HTMLResponse)
async def root():
    """Главная страница"""
    with open("index.html", "r", encoding="utf-8") as f:
        return f.read()

async def generate_clock_for_model(client: httpx.AsyncClient, model_info: dict, prompt: str) -> dict:
    """Генерация для одной модели с указанием провайдера"""
    model_name = model_info["name"]
    provider_name = model_info["provider"]
    provider = PROVIDERS[provider_name]
    
    try:
        response = await client.post(
            f"{provider['base_url']}/v1/chat/completions",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {provider['api_key']}"
            },
            json={
                "model": model_name,
                "messages": [
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                "temperature": 0.7,
                "max_tokens": 3000
            }
        )
        
        if response.status_code != 200:
            error_text = response.text[:200] if len(response.text) > 200 else response.text
            return {
                "model": model_name,
                "provider": provider_name,
                "clock_html": None,
                "error": f"API error {response.status_code}: {error_text}"
            }
        
        try:
            data = response.json()
        except Exception as e:
            return {
                "model": model_name,
                "provider": provider_name,
                "clock_html": None,
                "error": f"JSON parse error: {str(e)}"
            }
        
        # Проверяем структуру ответа
        if "choices" not in data or len(data["choices"]) == 0:
            return {
                "model": model_name,
                "provider": provider_name,
                "clock_html": None,
                "error": "No choices in API response"
            }
        
        if "message" not in data["choices"][0] or "content" not in data["choices"][0]["message"]:
            return {
                "model": model_name,
                "provider": provider_name,
                "clock_html": None,
                "error": "Invalid API response structure"
            }
        
        clock_html = data["choices"][0]["message"]["content"].strip()
        
        if not clock_html:
            return {
                "model": model_name,
                "provider": provider_name,
                "clock_html": None,
                "error": "Empty response from API"
            }
        
        # Очищаем ответ от markdown форматирования
        clock_html = clean_markdown(clock_html)
        
        if not clock_html:
            return {
                "model": model_name,
                "provider": provider_name,
                "clock_html": None,
                "error": "Empty response after markdown cleaning"
            }
        
        # Проверяем что это валидный HTML
        if not (clock_html.startswith("<") or clock_html.startswith("<!DOCTYPE")):
            return {
                "model": model_name,
                "provider": provider_name,
                "clock_html": None,
                "error": "Response is not valid HTML"
            }
        
        return {
            "model": model_name,
            "provider": provider_name,
            "clock_html": clock_html,
            "error": None
        }
    except httpx.TimeoutException:
        return {
            "model": model_name,
            "provider": provider_name,
            "clock_html": None,
            "error": "Request timeout"
        }
    except Exception as e:
        return {
            "model": model_name,
            "provider": provider_name,
            "clock_html": None,
            "error": f"Error: {str(e)}"
        }

@app.get("/api/get-data")
async def get_data():
    """Получение часов, элементов загрузки и флага из кеша (генерируются в фоне)"""
    global cached_clocks_data, cached_loaders_data, cached_flag_data
    
    now = get_moscow_time()
    
    # Формируем ответ со всеми типами данных
    response_data = {
        "clocks": cached_clocks_data if cached_clocks_data else {
            "clocks": [],
            "prompt": "",
            "timestamp": now.isoformat(),
            "current_time": now.strftime("%H:%M:%S"),
            "type": "clocks",
            "status": "generating",
            "message": "Часы генерируются, подождите..."
        },
        "loaders": cached_loaders_data if cached_loaders_data else {
            "clocks": [],
            "prompt": "",
            "timestamp": now.isoformat(),
            "type": "loaders",
            "status": "generating",
            "message": "Элементы загрузки генерируются, подождите..."
        },
        "flag": cached_flag_data if cached_flag_data else {
            "clocks": [],
            "prompt": "",
            "timestamp": now.isoformat(),
            "type": "flag",
            "status": "generating",
            "message": "Флаг России генерируется, подождите..."
        }
    }
    
    return JSONResponse(response_data)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8555)

