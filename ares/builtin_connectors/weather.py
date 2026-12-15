"""Weather from Open-Meteo: free, no account, no key. Sends only the place name you said."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

CONNECTOR = {
    "name": "weather",
    "title": "Weather",
    "description": "Current weather and today's forecast for any town or city.",
    "note": "Uses Open-Meteo (free, no sign-in). The place name you say is sent to it.",
}
_CODES = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy", 48: "foggy",
          51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
          71: "light snow", 73: "snow", 75: "heavy snow", 80: "rain showers", 81: "rain showers",
          82: "violent rain showers", 95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with hail"}


def _get(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "ARES-assistant"})
    with urllib.request.urlopen(request, timeout=10) as reply:
        return json.loads(reply.read().decode("utf-8"))


def describe(place: dict, data: dict) -> str:
    now, day = data.get("current") or {}, data.get("daily") or {}
    sky = _CODES.get(int(now.get("weather_code", -1)), "")
    high, low = (day.get("temperature_2m_max") or [None])[0], (day.get("temperature_2m_min") or [None])[0]
    rain = (day.get("precipitation_probability_max") or [None])[0]
    text = f"In {place['name']} it's {round(now.get('temperature_2m', 0))} degrees and {sky}."
    if high is not None and low is not None:
        text += f" Today: high {round(high)}, low {round(low)}."
    if rain is not None:
        text += f" {rain}% chance of rain."
    return text


class WeatherError(Exception):
    pass


def today(city: str) -> str:
    """One or two spoken sentences on the weather in `city`. Raises WeatherError with a message to say."""
    city = city.strip()
    try:
        found = _get("https://geocoding-api.open-meteo.com/v1/search?count=1&name=" + urllib.parse.quote(city))
        if not found.get("results"):
            raise WeatherError(f"I couldn't find a place called {city}.")
        place = found["results"][0]
        data = _get("https://api.open-meteo.com/v1/forecast?timezone=auto&forecast_days=1"
                    f"&latitude={place['latitude']}&longitude={place['longitude']}"
                    "&current=temperature_2m,weather_code&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max")
    except OSError:
        raise WeatherError("I couldn't reach the weather service. Check the internet connection.") from None
    return describe(place, data)


def register(api) -> None:
    def run(args, ctx):
        try:
            return api.ok(today(args["place"]))
        except WeatherError as e:
            raise api.fail(str(e)) from None

    api.tool(name="weather_now", description="Current weather and today's forecast for a place",
             risk="read_only", permission="browser", run=run, preview=lambda a: f"Check the weather in {a.get('place')}?",
             params={"place": {"type": "string", "maxLength": 80}}, required=("place",),
             examples=("what's the weather in Hyderabad", "will it rain in Mumbai today", "Delhi ka mausam"))
