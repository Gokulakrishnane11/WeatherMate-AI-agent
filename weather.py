"""Location resolution and real-time weather retrieval via Open-Meteo."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import requests

OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
NOMINATIM_REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"
BIGDATACLOUD_REVERSE_URL = "https://api.bigdatacloud.net/data/reverse-geocode-client"

REQUEST_TIMEOUT = 10

WMO_WEATHER_CODES: dict[int, tuple[str, str]] = {
    0: ("Clear sky", "☀️"),
    1: ("Mainly clear", "🌤️"),
    2: ("Partly cloudy", "⛅"),
    3: ("Overcast", "☁️"),
    45: ("Fog", "🌫️"),
    48: ("Depositing rime fog", "🌫️"),
    51: ("Light drizzle", "🌦️"),
    53: ("Moderate drizzle", "🌦️"),
    55: ("Dense drizzle", "🌧️"),
    56: ("Light freezing drizzle", "🌧️"),
    57: ("Dense freezing drizzle", "🌧️"),
    61: ("Slight rain", "🌦️"),
    63: ("Moderate rain", "🌧️"),
    65: ("Heavy rain", "🌧️"),
    66: ("Light freezing rain", "🌨️"),
    67: ("Heavy freezing rain", "🌨️"),
    71: ("Slight snowfall", "🌨️"),
    73: ("Moderate snowfall", "❄️"),
    75: ("Heavy snowfall", "❄️"),
    77: ("Snow grains", "❄️"),
    80: ("Slight rain showers", "🌦️"),
    81: ("Moderate rain showers", "🌧️"),
    82: ("Violent rain showers", "⛈️"),
    85: ("Slight snow showers", "🌨️"),
    86: ("Heavy snow showers", "❄️"),
    95: ("Thunderstorm", "⛈️"),
    96: ("Thunderstorm with slight hail", "⛈️"),
    99: ("Thunderstorm with heavy hail", "⛈️"),
}


@dataclass
class LocationResult:
    """Resolved geographic location."""

    name: str
    latitude: float
    longitude: float
    country: str = ""
    admin1: str = ""
    source: str = "manual"

    def display_name(self) -> str:
        parts = [p for p in (self.name, self.admin1, self.country) if p]
        # Deduplicate adjacent identical parts (e.g., Singapore, Singapore)
        deduped: list[str] = []
        for part in parts:
            if not deduped or deduped[-1].lower() != part.lower():
                deduped.append(part)
        return ", ".join(deduped) if deduped else f"{self.latitude:.4f}, {self.longitude:.4f}"


@dataclass
class WeatherData:
    """Normalized current weather snapshot from Open-Meteo."""

    location_name: str
    latitude: float
    longitude: float
    temperature_c: float
    feels_like_c: float
    condition: str
    condition_icon: str
    weather_code: int
    humidity_pct: int
    wind_speed_kmh: float
    rain_probability_pct: int | None
    uv_index: float | None
    precipitation_mm: float
    is_day: bool
    observed_at: str
    timezone: str
    forecast_condition: str = ""
    temp_max_c: float | None = None
    temp_min_c: float | None = None
    rain_probability_max_pct: int | None = None
    uv_index_max: float | None = None
    forecast_summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def geocode_city(city_query: str) -> list[LocationResult]:
    """Search for matching cities using Open-Meteo Geocoding API."""
    query = city_query.strip()
    if not query:
        raise ValueError("Please enter a city or location name.")

    resp = requests.get(
        OPEN_METEO_GEOCODE_URL,
        params={"name": query, "count": 5, "language": "en", "format": "json"},
        timeout=REQUEST_TIMEOUT,
    )
    resp.raise_for_status()
    payload = resp.json()
    results = payload.get("results") or []
    if not results:
        raise LookupError(f"No locations found matching '{query}'.")

    locations: list[LocationResult] = []
    for item in results:
        locations.append(
            LocationResult(
                name=item.get("name", query),
                latitude=float(item["latitude"]),
                longitude=float(item["longitude"]),
                country=item.get("country", "") or "",
                admin1=item.get("admin1", "") or "",
                source="manual",
            )
        )
    return locations


def reverse_geocode(latitude: float, longitude: float) -> LocationResult:
    """Convert latitude/longitude into a readable location name."""
    # Primary: OpenStreetMap Nominatim
    try:
        resp = requests.get(
            NOMINATIM_REVERSE_URL,
            params={
                "lat": latitude,
                "lon": longitude,
                "format": "jsonv2",
                "accept-language": "en",
            },
            headers={"User-Agent": "WeatherMate-AI/1.0 (personal-weather-assistant)"},
            timeout=REQUEST_TIMEOUT,
        )
        if resp.ok:
            data = resp.json()
            addr = data.get("address") or {}
            city = (
                addr.get("city")
                or addr.get("town")
                or addr.get("village")
                or addr.get("suburb")
                or addr.get("municipality")
                or addr.get("county")
                or ""
            )
            state = addr.get("state") or addr.get("region") or ""
            country = addr.get("country") or ""
            if city or state or country:
                return LocationResult(
                    name=city or state or country,
                    latitude=latitude,
                    longitude=longitude,
                    admin1=state if city else "",
                    country=country,
                    source="browser",
                )
    except requests.RequestException:
        pass

    # Fallback: BigDataCloud free client reverse-geocode endpoint
    try:
        resp = requests.get(
            BIGDATACLOUD_REVERSE_URL,
            params={
                "latitude": latitude,
                "longitude": longitude,
                "localityLanguage": "en",
            },
            timeout=REQUEST_TIMEOUT,
        )
        if resp.ok:
            data = resp.json()
            city = data.get("city") or data.get("locality") or ""
            state = data.get("principalSubdivision") or ""
            country = data.get("countryName") or ""
            if city or state or country:
                return LocationResult(
                    name=city or state or country,
                    latitude=latitude,
                    longitude=longitude,
                    admin1=state if city else "",
                    country=country,
                    source="browser",
                )
    except requests.RequestException:
        pass

    # Final fallback: formatted coordinates
    return LocationResult(
        name=f"{latitude:.4f}, {longitude:.4f}",
        latitude=latitude,
        longitude=longitude,
        source="browser",
    )


def _extract_current_hourly_value(
    hourly: dict[str, Any],
    field: str,
    current_time: str,
) -> float | int | None:
    """Match the current hour timestamp in Open-Meteo hourly arrays."""
    times = hourly.get("time") or []
    values = hourly.get(field) or []
    if not times or not values or len(times) != len(values):
        return None

    target_hour = current_time[:13] + ":00" if len(current_time) >= 13 else current_time
    if target_hour in times:
        idx = times.index(target_hour)
        return values[idx]

    # Fallback to first non-null value in today's hourly array
    for val in values:
        if val is not None:
            return val
    return None


def fetch_weather(location: LocationResult) -> WeatherData:
    """Fetch current weather conditions from Open-Meteo API."""
    params = {
        "latitude": location.latitude,
        "longitude": location.longitude,
        "current": ",".join(
            [
                "temperature_2m",
                "relative_humidity_2m",
                "apparent_temperature",
                "is_day",
                "precipitation",
                "weather_code",
                "wind_speed_10m",
            ]
        ),
        "hourly": "precipitation_probability,uv_index",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,uv_index_max,precipitation_probability_max",
        "timezone": "auto",
        "forecast_days": 1,
    }
    resp = requests.get(OPEN_METEO_FORECAST_URL, params=params, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    payload = resp.json()

    current = payload.get("current")
    if not current:
        raise RuntimeError("Open-Meteo response did not contain current weather data.")

    hourly = payload.get("hourly") or {}
    daily = payload.get("daily") or {}
    current_time = str(current.get("time", ""))

    weather_code = int(current.get("weather_code", 0))
    condition, icon = WMO_WEATHER_CODES.get(weather_code, (f"Weather code {weather_code}", "🌡️"))

    rain_prob_raw = _extract_current_hourly_value(hourly, "precipitation_probability", current_time)
    if rain_prob_raw is None:
        daily_probs = daily.get("precipitation_probability_max") or []
        rain_prob_raw = daily_probs[0] if daily_probs else None
    rain_probability_pct = int(round(float(rain_prob_raw))) if rain_prob_raw is not None else None

    uv_raw = _extract_current_hourly_value(hourly, "uv_index", current_time)
    if uv_raw is None:
        daily_uv = daily.get("uv_index_max") or []
        uv_raw = daily_uv[0] if daily_uv else None
    uv_index = round(float(uv_raw), 1) if uv_raw is not None else None

    daily_codes = daily.get("weather_code") or []
    daily_code = int(daily_codes[0]) if daily_codes and daily_codes[0] is not None else weather_code
    forecast_condition, _ = WMO_WEATHER_CODES.get(daily_code, (condition, icon))

    daily_tmax = daily.get("temperature_2m_max") or []
    temp_max_c = round(float(daily_tmax[0]), 1) if daily_tmax and daily_tmax[0] is not None else None

    daily_tmin = daily.get("temperature_2m_min") or []
    temp_min_c = round(float(daily_tmin[0]), 1) if daily_tmin and daily_tmin[0] is not None else None

    daily_rain_max = daily.get("precipitation_probability_max") or []
    rain_probability_max_pct = (
        int(round(float(daily_rain_max[0])))
        if daily_rain_max and daily_rain_max[0] is not None
        else None
    )

    daily_uv_max = daily.get("uv_index_max") or []
    uv_index_max = (
        round(float(daily_uv_max[0]), 1)
        if daily_uv_max and daily_uv_max[0] is not None
        else None
    )

    summary_parts: list[str] = [forecast_condition]
    if temp_max_c is not None and temp_min_c is not None:
        summary_parts.append(f"High {temp_max_c}°C / Low {temp_min_c}°C")
    if rain_probability_max_pct is not None:
        summary_parts.append(f"Max rain chance {rain_probability_max_pct}%")
    if uv_index_max is not None:
        summary_parts.append(f"Max UV {uv_index_max}")
    forecast_summary = " • ".join(summary_parts)

    return WeatherData(
        location_name=location.display_name(),
        latitude=float(payload.get("latitude", location.latitude)),
        longitude=float(payload.get("longitude", location.longitude)),
        temperature_c=round(float(current["temperature_2m"]), 1),
        feels_like_c=round(float(current["apparent_temperature"]), 1),
        condition=condition,
        condition_icon=icon,
        weather_code=weather_code,
        humidity_pct=int(round(float(current["relative_humidity_2m"]))),
        wind_speed_kmh=round(float(current["wind_speed_10m"]), 1),
        rain_probability_pct=rain_probability_pct,
        uv_index=uv_index,
        precipitation_mm=round(float(current.get("precipitation", 0.0)), 2),
        is_day=bool(current.get("is_day", 1)),
        observed_at=current_time,
        timezone=str(payload.get("timezone", "UTC")),
        forecast_condition=forecast_condition,
        temp_max_c=temp_max_c,
        temp_min_c=temp_min_c,
        rain_probability_max_pct=rain_probability_max_pct,
        uv_index_max=uv_index_max,
        forecast_summary=forecast_summary,
    )
