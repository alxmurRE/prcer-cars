import asyncio
import random
import csv
from loguru import logger
import httpx

# Логирование в файл и консоль
logger.add("autoru_parser.log", rotation="5 MB", level="INFO")

# Список целевых брендов для сбора данных
BRANDS = ["HAVAL", "CHERY", "LADA", "GEELY"]


async def fetch_autoru_page(client: httpx.AsyncClient, brand: str, page: int) -> dict:
    """Делает POST-запрос к внутреннему API Auto.ru для получения JSON с данными"""
    url = "https://auto.ru"

    # query-параметры, определяющие категорию и сортировку
    params = {
        "category": "cars",
        "section": "all",  # all - все, used - б/у, new - новые
        "sort": "fresh_relevance_1-desc",
        "page": page
    }

    # Исправленный JSON-payload (фильтр по марке автомобиля)
    payload = {
        "catalog_filter": [
            {
                "mark": brand.upper()
            }
        ]
    }

    # Имитация реального браузера (Заголовки критически важны для Auto.ru)
    headers = {
        "Accept": "*/*",
        "Accept-Encoding": "gzip, deflate, br",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        "Content-Type": "application/json",
        "Origin": "https://auto.ru",
        "Referer": f"https://auto.ru{brand.lower()}/all/",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "x-client-app-version": "8.7.7",
        "x-client-date": "1710000000000"
    }

    try:
        # Умная задержка, чтобы не перегружать сервер и избегать капчи
        delay = random.uniform(2.0, 4.5)
        logger.info(f"Спим {delay:.2f} сек. Запрос {brand} (Стр. {page})...")
        await asyncio.sleep(delay)

        response = await client.post(url, params=params, json=payload, headers=headers, timeout=15.0)

        if response.status_code == 200:
            return response.json()
        elif response.status_code == 403:
            logger.error(
                f"Блокировка (403 Forbidden) на странице {page}. Требуется обновить Cookies/UA или использовать прокси.")
            return {}
        else:
            logger.warning(f"Нестандартный ответ сервера: {response.status_code} для {brand}")
            return {}

    except Exception as e:
        logger.error(f"Ошибка сети при запросе {brand} [стр. {page}]: {e}")
        return {}


def parse_autoru_json(json_data: dict) -> list:
    """Разбирает чистый JSON-ответ от Auto.ru без использования BeautifulSoup"""
    parsed_cars = []

    if not json_data or "offers" not in json_data:
        return parsed_cars

    offers = json_data.get("offers", [])
    for offer in offers:
        try:
            # Извлечение базовой информации
            car_info = offer.get("vehicle_info", {})
            brand = car_info.get("mark_info", {}).get("code", "")
            model = car_info.get("model_info", {}).get("code", "")
            year = offer.get("documents", {}).get("year", None)

            # Извлечение цены
            price_info = offer.get("price_info", {})
            price = price_info.get("price", None)

            # Дополнительные метрики
            mileage = offer.get("state", {}).get("mileage", 0)
            section = offer.get("section", "unknown")  # used или new

            # Генерация ссылки на объявление
            car_id = offer.get("id", "")
            sale_hash = offer.get("hash", "")
            url = f"https://auto.ru{section}/sale/{brand.lower()}/{model.lower()}/{car_id}-{sale_hash}/"

            if brand and model and year:
                parsed_cars.append({
                    "brand": brand.upper(),
                    "model": model.upper(),
                    "year": int(year),
                    "price_rub": int(price) if price else 0,
                    "mileage": int(mileage),
                    "market_type": "Вторичный" if section == "used" else "Первичный",
                    "url": url
                })
        except Exception as e:
            logger.debug(f"Пропущено объявление из-за неполных данных: {e}")
            continue

    return parsed_cars


async def main():
    all_extracted_data = []
    max_pages_per_brand = 3  # Глубина парсинга (для теста). На Auto.ru лимит до 99 страниц.

    async with httpx.AsyncClient() as client:
        for brand in BRANDS:
            logger.info(f"--- НАЧАЛО СБОРА МАРКИ: {brand} ---")
            for page in range(1, max_pages_per_brand + 1):

                json_response = await fetch_autoru_page(client, brand, page)
                cars = parse_autoru_json(json_response)

                if not cars:
                    logger.info(
                        f"Данные закончились или сработал блок на странице {page}. Переходим к следующей марке.")
                    break

                all_extracted_data.extend(cars)
                logger.info(f"Успешно собрано {len(cars)} авто с {page}-й страницы {brand}")

    # Запись результатов в структурированный CSV
    if all_extracted_data:
        fieldnames = ["brand", "model", "year", "price_rub", "mileage", "market_type", "url"]
        with open("autoru_cars_data.csv", "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(all_extracted_data)
        logger.success(f"Парсинг завершен! Всего сохранено {len(all_extracted_data)} строк в 'autoru_cars_data.csv'.")
    else:
        logger.error("Не удалось собрать данные. Проверьте заголовки/ограничения сайта.")


if __name__ == "__main__":
    asyncio.run(main())
