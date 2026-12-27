"""Optional weather-aware meal suggestions backed by Open-Meteo (no API key)."""
import httpx


def suggestions_for_weather(temperature_c: float, weather_code: int) -> list[str]:
    """Map Open-Meteo WMO codes and temperature to broad meal ideas."""
    if weather_code >= 51 or weather_code in (45, 48):
        return ["hot soup", "khichdi", "warm dal and rice"]
    if temperature_c >= 33:
        return ["curd rice", "fresh fruit bowl", "light vegetable wrap"]
    if temperature_c <= 15:
        return ["warm soup", "dal khichdi", "hot vegetable pulao"]
    return ["balanced thali", "vegetable rice bowl", "fresh sandwich"]


async def get_weather_suggestion(city: str) -> dict | None:
    """Resolve a city and fetch current weather; fail closed to caller fallback."""
    city = str(city or "").strip()
    if not city:
        return None

    timeout = httpx.Timeout(4.0, connect=2.0)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            geo = await client.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": city, "count": 1, "language": "en", "format": "json"},
            )
            geo.raise_for_status()
            places = (geo.json() or {}).get("results") or []
            if not places:
                return None
            place = places[0]
            forecast = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": place["latitude"],
                    "longitude": place["longitude"],
                    "current": "temperature_2m,weather_code",
                    "timezone": "auto",
                },
            )
            forecast.raise_for_status()
            current = (forecast.json() or {}).get("current") or {}
            temperature = current.get("temperature_2m")
            code = current.get("weather_code")
            if temperature is None or code is None:
                return None
            return {
                "city": place.get("name", city),
                "country": place.get("country"),
                "temperature_c": float(temperature),
                "weather_code": int(code),
                "suggestions": suggestions_for_weather(float(temperature), int(code)),
                "source": "Open-Meteo",
            }
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return None
