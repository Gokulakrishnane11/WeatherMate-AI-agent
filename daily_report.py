"""Standalone daily weather and news briefing entry point for GitHub Actions."""

from __future__ import annotations

import logging
import os
import sys
from typing import Callable

from dotenv import load_dotenv

from email_service import send_daily_briefing, validate_email
from news import NewsSectionResult, fetch_daily_news
from weather import LocationResult, WeatherData, fetch_weather, geocode_city, reverse_geocode

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("weathermate.daily_report")


def resolve_configured_location(city_override: str | None = None) -> LocationResult:
    """Resolve target location using city override, WEATHER_LOCATION, or coordinates."""
    override_city = (
        city_override if city_override is not None else (os.getenv("WEATHER_CITY_OVERRIDE") or "")
    ).strip()
    if override_city:
        logger.info("Using workflow city override: %s", override_city)
        matches = geocode_city(override_city)
        return matches[0]

    location_name = (os.getenv("WEATHER_LOCATION") or "").strip()
    lat_raw = (os.getenv("WEATHER_LATITUDE") or "").strip()
    lon_raw = (os.getenv("WEATHER_LONGITUDE") or "").strip()

    if lat_raw and lon_raw:
        try:
            lat = float(lat_raw)
            lon = float(lon_raw)
        except ValueError as exc:
            raise ValueError(
                "WEATHER_LATITUDE and WEATHER_LONGITUDE must be valid numbers."
            ) from exc

        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            raise ValueError("WEATHER_LATITUDE or WEATHER_LONGITUDE is out of valid range.")

        if location_name:
            return LocationResult(
                name=location_name,
                latitude=lat,
                longitude=lon,
                source="env",
            )
        return reverse_geocode(lat, lon)

    if location_name:
        matches = geocode_city(location_name)
        return matches[0]

    raise EnvironmentError(
        "Location is not configured. Set WEATHER_LOCATION (or WEATHER_LATITUDE and "
        "WEATHER_LONGITUDE) in environment variables."
    )


def resolve_recipient_email() -> str:
    """Resolve recipient email from RECIPIENT_EMAIL or GMAIL_SENDER_EMAIL."""
    recipient_raw = (
        os.getenv("RECIPIENT_EMAIL") or os.getenv("GMAIL_SENDER_EMAIL") or ""
    ).strip()
    return validate_email(recipient_raw)


def run_daily_report(
    *,
    location_resolver: Callable[[], LocationResult] = resolve_configured_location,
    recipient_resolver: Callable[[], str] = resolve_recipient_email,
    weather_fetcher: Callable[[LocationResult], WeatherData] = fetch_weather,
    news_fetcher: Callable[[int], tuple[NewsSectionResult, NewsSectionResult]] = fetch_daily_news,
    email_sender: Callable[
        [str, WeatherData, NewsSectionResult, NewsSectionResult], None
    ] = send_daily_briefing,
) -> dict[str, object]:
    """Execute the complete WeatherMate AI daily weather and news briefing workflow."""
    load_dotenv()

    logger.info("Loading location and recipient configuration...")
    location = location_resolver()
    recipient = recipient_resolver()
    logger.info(
        "Target location resolved: %s (%.4f, %.4f)",
        location.display_name(),
        location.latitude,
        location.longitude,
    )

    logger.info("Fetching weather data from Open-Meteo...")
    weather = weather_fetcher(location)
    logger.info(
        "Weather retrieved: %s, %.1f°C (%s)",
        weather.location_name,
        weather.temperature_c,
        weather.condition,
    )

    logger.info("Fetching top 2 International and top 2 Indian news stories...")
    intl_news, indian_news = news_fetcher(2)
    logger.info(
        "News retrieved: %d international, %d Indian stories.",
        len(intl_news.articles),
        len(indian_news.articles),
    )
    if intl_news.notice:
        logger.warning("International news notice: %s", intl_news.notice)
    if indian_news.notice:
        logger.warning("Indian news notice: %s", indian_news.notice)

    logger.info("Sending Daily Briefing email via Gmail SMTP...")
    email_sender(recipient, weather, intl_news, indian_news)
    logger.info("Daily Briefing sent successfully to %s.", recipient)

    return {
        "location": weather.location_name,
        "temperature_c": weather.temperature_c,
        "international_count": len(intl_news.articles),
        "indian_count": len(indian_news.articles),
        "recipient": recipient,
    }


def main() -> int:
    try:
        run_daily_report()
        return 0
    except Exception as exc:
        logger.error("Daily Briefing failed (%s): %s", type(exc).__name__, exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
