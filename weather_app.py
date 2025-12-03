import requests
from dotenv import load_dotenv
import os
import sys
import json
import time
from datetime import datetime, timedelta

load_dotenv()
API_KEY = os.getenv("API_KEY")
CACHE_FILE = "weather_cache.json"
CACHE_EXPIRY_HOURS = 3
MAX_RETRIES = 3

def load_cache():
    """Загружает кэш из файла"""
    try:
        if os.path.exists(CACHE_FILE):
            with open(CACHE_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
    except (json.JSONDecodeError, IOError) as e:
        print(f"⚠️  Предупреждение: Не удалось загрузить кэш ({e})")
    return None


def save_cache(weather_data: dict, city: str = None, lat: float = None, lon: float = None):
    """Сохраняет данные о погоде в кэш"""
    cache_data = {
        "weather": weather_data,
        "city": city,
        "lat": lat,
        "lon": lon,
        "fetched_at": datetime.now().isoformat()
    }
    try:
        with open(CACHE_FILE, 'w', encoding='utf-8') as f:
            json.dump(cache_data, f, ensure_ascii=False, indent=2)
    except IOError as e:
        print(f"⚠️  Предупреждение: Не удалось сохранить кэш ({e})")


def is_cache_valid(cache_data: dict) -> bool:
    """Проверяет, актуален ли кэш (меньше 3 часов)"""
    if not cache_data or 'fetched_at' not in cache_data:
        return False
    
    try:
        fetched_at = datetime.fromisoformat(cache_data['fetched_at'])
        age = datetime.now() - fetched_at
        return age < timedelta(hours=CACHE_EXPIRY_HOURS)
    except (ValueError, TypeError):
        return False


def offer_cached_data():
    """Предлагает использовать кэшированные данные"""
    cache = load_cache()
    if cache and is_cache_valid(cache):
        age = datetime.now() - datetime.fromisoformat(cache['fetched_at'])
        minutes = int(age.total_seconds() / 60)
        
        print(f"\n💾 Доступны кэшированные данные (возраст: {minutes} мин)")
        print(f"   Город: {cache.get('city', 'N/A')}, Координаты: {cache.get('lat', 'N/A')}, {cache.get('lon', 'N/A')}")
        
        choice = input("Показать кэшированные данные? (да/нет): ").strip().lower()
        if choice in ['да', 'yes', 'y', 'д']:
            return cache['weather']
    else:
        print("\n⚠️  Актуальные кэшированные данные недоступны")
    
    return None


def get_current_weather(city: str=None, latitude: float=None, longitude: float=None) -> dict:
    if not API_KEY:
        print("❌ Ошибка: API ключ не найден. Проверьте файл .env")
        return None
    
    if city:
        print(f"Получаем погоду для города: {city}")
        latitude, longitude = get_coordinates_with_retry(city)
        if latitude is None or longitude is None:
            # Предлагаем кэш при ошибке
            cached = offer_cached_data()
            return cached
        
        weather = get_weather_by_coordinates_with_retry(latitude, longitude)
        if weather:
            save_cache(weather, city=city, lat=latitude, lon=longitude)
        else:
            # Предлагаем кэш при ошибке
            cached = offer_cached_data()
            return cached
        return weather 

    if latitude and longitude:
        print(f"Получаем погоду для координат: {latitude}, {longitude}")
        weather = get_weather_by_coordinates_with_retry(latitude, longitude)
        if weather:
            save_cache(weather, lat=latitude, lon=longitude)
        else:
            # Предлагаем кэш при ошибке
            cached = offer_cached_data()
            return cached
        return weather
    
    print("❌ Ошибка: Необходимо указать либо город, либо координаты")
    return None

def get_coordinates(city: str) -> tuple:
    """Получает координаты города через Geocoding API"""
    url = f"https://api.openweathermap.org/geo/1.0/direct?q={city}&appid={API_KEY}&limit=1&lang=ru"
    
    try:
        response = requests.get(url, timeout=10)
    except requests.exceptions.ConnectionError:
        raise ConnectionError("Не удалось подключиться к серверу")
    except requests.exceptions.Timeout:
        raise TimeoutError("Превышено время ожидания ответа от сервера")
    except requests.exceptions.RequestException as e:
        raise Exception(f"Ошибка при запросе: {e}")
    
    if response.status_code == 200:
        try:
            data = response.json()
        except ValueError:
            print("❌ Ошибка: Получен невалидный JSON-ответ от сервера")
            return None, None
        
        if data and len(data) > 0:
            return data[0]["lat"], data[0]["lon"]
        else:
            print(f"❌ Город '{city}' не найден. Проверьте правильность написания")
            return None, None
    elif response.status_code == 401:
        print("❌ Ошибка: Невалидный API ключ. Проверьте правильность ключа в файле .env")
        return None, None
    elif response.status_code == 404:
        print(f"❌ Город '{city}' не найден")
        return None, None
    elif response.status_code == 429:
        raise Exception("Rate limit exceeded")
    else:
        raise Exception(f"Server error: {response.status_code}")


def get_coordinates_with_retry(city: str) -> tuple:
    """Получает координаты с повторными попытками"""
    for attempt in range(MAX_RETRIES):
        try:
            return get_coordinates(city)
        except Exception as e:
            error_msg = str(e)
            
            if "Rate limit exceeded" in error_msg or "Server error" in error_msg:
                if attempt < MAX_RETRIES - 1:
                    delay = 2 ** attempt  # Экспоненциальная задержка: 1, 2, 4 секунды
                    print(f"⏳ Повторная попытка {attempt + 1}/{MAX_RETRIES} через {delay} сек...")
                    time.sleep(delay)
                else:
                    print(f"❌ Ошибка после {MAX_RETRIES} попыток: {error_msg}")
                    return None, None
            else:
                print(f"❌ Ошибка: {error_msg}")
                return None, None
    
    return None, None


def get_weather_by_coordinates(latitude: float, longitude: float) -> dict:
    """Получает данные о погоде по координатам через Weather API"""
    url = f"https://api.openweathermap.org/data/2.5/weather?lat={latitude}&lon={longitude}&appid={API_KEY}&units=metric&lang=ru"
    
    try:
        response = requests.get(url, timeout=10)
    except requests.exceptions.ConnectionError:
        raise ConnectionError("Не удалось подключиться к серверу")
    except requests.exceptions.Timeout:
        raise TimeoutError("Превышено время ожидания ответа от сервера")
    except requests.exceptions.RequestException as e:
        raise Exception(f"Ошибка при запросе: {e}")
    
    if response.status_code == 200:
        try:
            data = response.json()
            return data
        except ValueError:
            print("❌ Ошибка: Получен невалидный JSON-ответ от сервера")
            return None
    elif response.status_code == 401:
        print("❌ Ошибка: Невалидный API ключ. Проверьте правильность ключа в файле .env")
        return None
    elif response.status_code == 404:
        print("❌ Данные о погоде для указанных координат не найдены")
        return None
    elif response.status_code == 429:
        raise Exception("Rate limit exceeded")
    else:
        raise Exception(f"Server error: {response.status_code}")


def get_weather_by_coordinates_with_retry(latitude: float, longitude: float) -> dict:
    """Получает погоду с повторными попытками"""
    for attempt in range(MAX_RETRIES):
        try:
            return get_weather_by_coordinates(latitude, longitude)
        except Exception as e:
            error_msg = str(e)
            
            if "Rate limit exceeded" in error_msg or "Server error" in error_msg or \
               "Не удалось подключиться" in error_msg or "Превышено время ожидания" in error_msg:
                if attempt < MAX_RETRIES - 1:
                    delay = 2 ** attempt  # Экспоненциальная задержка: 1, 2, 4 секунды
                    print(f"⏳ Повторная попытка {attempt + 1}/{MAX_RETRIES} через {delay} сек...")
                    time.sleep(delay)
                else:
                    print(f"❌ Ошибка после {MAX_RETRIES} попыток: {error_msg}")
                    return None
            else:
                print(f"❌ Ошибка: {error_msg}")
                return None
    
    return None



def display_weather(weather: dict):
    """Красиво выводит информацию о погоде"""
    if not weather:
        print("❌ Нет данных для отображения")
        return
    
    try:
        city_name = weather.get('name', 'Неизвестно')
        temp = weather.get('main', {}).get('temp', 'N/A')
        feels_like = weather.get('main', {}).get('feels_like', 'N/A')
        description = weather.get('weather', [{}])[0].get('description', 'N/A')
        humidity = weather.get('main', {}).get('humidity', 'N/A')
        wind_speed = weather.get('wind', {}).get('speed', 'N/A')
        pressure = weather.get('main', {}).get('pressure', 'N/A')
        
        print("\n" + "=" * 50)
        print(f"🌍 Город: {city_name}")
        print(f"🌡️  Температура: {temp}°C (ощущается как {feels_like}°C)")
        print(f"☁️  Описание: {description.capitalize()}")
        print(f"💧 Влажность: {humidity}%")
        print(f"💨 Скорость ветра: {wind_speed} м/с")
        print(f"🔽 Давление: {pressure} гПа")
        print("=" * 50 + "\n")
    except (KeyError, IndexError, TypeError) as e:
        print(f"❌ Ошибка при обработке данных о погоде: некорректный формат ответа")


def show_menu():
    """Отображает главное меню"""
    print("\n" + "=" * 50)
    print("🌤️  ПРИЛОЖЕНИЕ ПОГОДЫ")
    print("=" * 50)
    print("1 - Получить погоду по городу")
    print("2 - Получить погоду по координатам")
    print("0 - Выход")
    print("=" * 50)


def get_weather_by_city():
    """Режим получения погоды по городу"""
    city = input("\nВведите название города: ").strip()
    if not city:
        print("❌ Название города не может быть пустым")
        return
    
    weather = get_current_weather(city=city)
    display_weather(weather)


def get_weather_by_coords():
    """Режим получения погоды по координатам"""
    try:
        lat_input = input("\nВведите широту (latitude): ").strip()
        lon_input = input("Введите долготу (longitude): ").strip()
        
        latitude = float(lat_input)
        longitude = float(lon_input)
        
        if not (-90 <= latitude <= 90):
            print("❌ Широта должна быть в диапазоне от -90 до 90")
            return
        
        if not (-180 <= longitude <= 180):
            print("❌ Долгота должна быть в диапазоне от -180 до 180")
            return
        
        weather = get_current_weather(latitude=latitude, longitude=longitude)
        display_weather(weather)
        
    except ValueError:
        print("❌ Ошибка: Координаты должны быть числами")


def main():
    """Главная функция CLI"""
    print("\n👋 Добро пожаловать в приложение погоды!")
    
    while True:
        show_menu()
        
        choice = input("Выберите действие (0-2): ").strip()
        
        if choice == "1":
            get_weather_by_city()
        elif choice == "2":
            get_weather_by_coords()
        elif choice == "0":
            print("\n👋 До свидания!")
            break
        else:
            print("❌ Неверный выбор. Пожалуйста, выберите 0, 1 или 2")


if __name__ == "__main__":
    main()
    