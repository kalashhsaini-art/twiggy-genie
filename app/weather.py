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
    """Fetch current weather directly for supported cities, avoiding a slow geocoding round-trip."""
    city = str(city or "").strip()
    if not city:
        return None

    locations = {
        "Bengaluru": (12.9716, 77.5946),
        "Chennai": (13.0827, 80.2707),
        "Delhi": (28.6139, 77.2090),
        "Hyderabad": (17.3850, 78.4867),
        "Mumbai": (19.0760, 72.8777),
        "Pune": (18.5204, 73.8567),
    }
    match = next((name for name in locations if name.lower() == city.lower()), None)
    if not match:
        return None
    latitude, longitude = locations[match]
    timeout = httpx.Timeout(3.5, connect=1.5)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": latitude,
                    "longitude": longitude,
                    "current": "temperature_2m,weather_code",
                    "timezone": "auto",
                },
            )
            response.raise_for_status()
            current = (response.json() or {}).get("current") or {}
            temperature = current.get("temperature_2m")
            code = current.get("weather_code")
            if temperature is None or code is None:
                return None
            return {
                "city": match,
                "temperature_c": float(temperature),
                "weather_code": int(code),
                "suggestions": suggestions_for_weather(float(temperature), int(code)),
                "source": "Open-Meteo",
            }
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return None
