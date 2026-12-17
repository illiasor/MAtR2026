import time
import httpx
from loguru import logger

_rates_cache: dict[str, float] = {"UAH": 1.0, "USD": 41.5, "EUR": 45.0}
_last_fetch_time: float = 0.0
CACHE_TTL_SECONDS: float = 3600.0

async def get_exchange_rates() -> dict[str, float]:
    global _rates_cache, _last_fetch_time
    now = time.time()
    if now - _last_fetch_time < CACHE_TTL_SECONDS and len(_rates_cache) > 1:
        return _rates_cache

    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get("https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?json")
            if resp.status_code == 200:
                data = resp.json()
                new_rates = {"UAH": 1.0}
                for item in data:
                    cc = item.get("cc")
                    rate = item.get("rate")
                    if cc in ["USD", "EUR", "GBP", "PLN"]:
                        new_rates[cc] = float(rate)
                _rates_cache.update(new_rates)
                _last_fetch_time = now
                logger.info("NBU currency rates updated: {}", _rates_cache)
            else:
                _last_fetch_time = now - CACHE_TTL_SECONDS + 300.0
    except Exception as e:
        _last_fetch_time = now - CACHE_TTL_SECONDS + 300.0
        logger.warning(f"Failed to fetch NBU exchange rates, using fallback: {e}")

    return _rates_cache

async def convert_to_uah(amount: float, currency: str) -> float:
    rates = await get_exchange_rates()
    rate = rates.get(currency.upper(), 1.0)
    return round(amount * rate, 2)

