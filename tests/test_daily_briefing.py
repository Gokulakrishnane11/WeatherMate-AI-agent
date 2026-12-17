"""Unit and integration tests for WeatherMate AI Daily Weather & News Briefing."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import daily_report
import email_service
import news
import weather


SAMPLE_INTL_RSS_1 = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>World Feed 1</title>
    <item>
      <title>Global Summit Reaches Clean Energy Accord</title>
      <link>https://example.com/world/clean-energy?utm_source=rss</link>
      <description>&lt;p&gt;Leaders agreed on new grid investments for 2030.&lt;/p&gt;</description>
      <pubDate>Thu, 17 Dec 2026 05:00:00 GMT</pubDate>
    </item>
    <item>
      <title>Pacific Trade Talks Resume in Singapore</title>
      <link>https://example.com/world/trade-talks</link>
      <description>Delegates resumed tariff negotiations today.</description>
      <pubDate>Thu, 17 Dec 2026 04:00:00 GMT</pubDate>
    </item>
  </channel>
</rss>
"""

SAMPLE_INTL_RSS_2 = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>World Feed 2</title>
    <item>
      <title>Global Summit Reaches Clean Energy Accord Today</title>
      <link>https://other.example.org/clean-energy-accord</link>
      <description>Duplicate headline variant from another outlet.</description>
      <pubDate>Thu, 17 Dec 2026 05:10:00 GMT</pubDate>
    </item>
    <item>
      <title>Arctic Ocean Ice Survey Releases Annual Data</title>
      <link>https://other.example.org/arctic-survey</link>
      <description>Scientists published winter sea ice measurements.</description>
      <pubDate>Thu, 17 Dec 2026 04:30:00 GMT</pubDate>
    </item>
  </channel>
</rss>
"""

SAMPLE_INDIAN_RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>India National Feed</title>
    <item>
      <title>Parliament Passes Digital Infrastructure Bill</title>
      <link>https://example.in/national/digital-bill</link>
      <description>The legislation updates national data corridor standards.</description>
      <pubDate>Thu, 17 Dec 2026 10:15:00 +0530</pubDate>
    </item>
    <item>
      <title>ISRO Schedules Next Polar Satellite Launch</title>
      <link>https://example.in/national/isro-launch</link>
      <description>Engineers completed final pre-launch checks at Sriharikota.</description>
      <pubDate>Thu, 17 Dec 2026 09:45:00 +0530</pubDate>
    </item>
    <item>
      <title>Older National Story</title>
      <link>https://example.in/national/older</link>
      <description>Should not be selected when 2 newer stories exist.</description>
      <pubDate>Wed, 16 Dec 2026 12:00:00 +0530</pubDate>
    </item>
  </channel>
</rss>
"""


def _mock_response(content: bytes | dict, status_code: int = 200) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.raise_for_status = MagicMock()
    if isinstance(content, bytes):
        resp.content = content
    else:
        resp.json.return_value = content
    return resp


class TestWeatherAndNews(unittest.TestCase):
    def test_fetch_weather_includes_current_and_today_forecast(self) -> None:
        payload = {
            "latitude": 12.9719,
            "longitude": 77.5937,
            "timezone": "Asia/Kolkata",
            "current": {
                "time": "2026-12-17T10:45",
                "temperature_2m": 25.4,
                "apparent_temperature": 24.9,
                "relative_humidity_2m": 48,
                "wind_speed_10m": 12.3,
                "weather_code": 1,
                "precipitation": 0.0,
                "is_day": 1,
            },
            "hourly": {
                "time": ["2026-12-17T10:00"],
                "precipitation_probability": [15],
                "uv_index": [4.8],
            },
            "daily": {
                "weather_code": [2],
                "temperature_2m_max": [28.6],
                "temperature_2m_min": [16.2],
                "precipitation_probability_max": [20],
                "uv_index_max": [6.4],
            },
        }
        loc = weather.LocationResult(
            name="Bengaluru", admin1="Karnataka", country="India", latitude=12.9719, longitude=77.5937
        )
        with patch("weather.requests.get", return_value=_mock_response(payload)):
            w = weather.fetch_weather(loc)

        self.assertEqual(w.location_name, "Bengaluru, Karnataka, India")
        self.assertEqual(w.temperature_c, 25.4)
        self.assertEqual(w.feels_like_c, 24.9)
        self.assertEqual(w.condition, "Mainly clear")
        self.assertEqual(w.humidity_pct, 48)
        self.assertEqual(w.wind_speed_kmh, 12.3)
        self.assertEqual(w.rain_probability_pct, 15)
        self.assertEqual(w.uv_index, 4.8)
        self.assertEqual(w.forecast_condition, "Partly cloudy")
        self.assertEqual(w.temp_max_c, 28.6)
        self.assertEqual(w.temp_min_c, 16.2)
        self.assertIn("Partly cloudy", w.forecast_summary)
        self.assertIn("High 28.6°C / Low 16.2°C", w.forecast_summary)

    def test_international_news_dedup_and_top_2(self) -> None:
        responses = {
            news.INTERNATIONAL_FEEDS[0][1]: _mock_response(SAMPLE_INTL_RSS_1),
            news.INTERNATIONAL_FEEDS[1][1]: _mock_response(SAMPLE_INTL_RSS_2),
            news.INTERNATIONAL_FEEDS[2][1]: _mock_response(b"<rss><channel></channel></rss>"),
        }
        with patch("news.requests.get", side_effect=lambda url, **kw: responses[url]):
            res = news.fetch_international_news(limit=2)

        self.assertEqual(len(res.articles), 2)
        self.assertEqual(res.notice, "")
        headlines = [a.headline for a in res.articles]
        # Only the newer version of the duplicated Clean Energy story should survive
        clean_energy_count = sum(1 for h in headlines if "Clean Energy Accord" in h)
        self.assertEqual(clean_energy_count, 1)
        self.assertIn("Arctic Ocean Ice Survey Releases Annual Data", headlines)

    def test_indian_news_top_2_and_shortage_notice(self) -> None:
        responses = {
            news.INDIAN_FEEDS[0][1]: _mock_response(SAMPLE_INDIAN_RSS),
            news.INDIAN_FEEDS[1][1]: _mock_response(b"<rss><channel></channel></rss>"),
            news.INDIAN_FEEDS[2][1]: _mock_response(b"<rss><channel></channel></rss>"),
        }
        with patch("news.requests.get", side_effect=lambda url, **kw: responses[url]):
            res = news.fetch_indian_news(limit=2)

        self.assertEqual(len(res.articles), 2)
        self.assertEqual(res.notice, "")
        self.assertEqual(res.articles[0].headline, "Parliament Passes Digital Infrastructure Bill")
        self.assertEqual(res.articles[1].headline, "ISRO Schedules Next Polar Satellite Launch")

        # Fewer than 2 stories must report a clear notice
        one_item_rss = b"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item>
            <title>Single National Story</title>
            <link>https://example.in/single</link>
            <description>Only one valid story available.</description>
            <pubDate>Thu, 17 Dec 2026 10:00:00 +0530</pubDate>
          </item>
        </channel></rss>"""
        with patch("news.requests.get", return_value=_mock_response(one_item_rss)):
            short_res = news.fetch_indian_news(limit=2)
        self.assertEqual(len(short_res.articles), 1)
        self.assertIn("Only 1 valid Indian news story was available", short_res.notice)

    def test_email_html_generation_and_mocked_smtp_delivery(self) -> None:
        w = weather.WeatherData(
            location_name="Bengaluru, Karnataka, India",
            latitude=12.9719,
            longitude=77.5937,
            temperature_c=25.4,
            feels_like_c=24.9,
            condition="Mainly clear",
            condition_icon="🌤️",
            weather_code=1,
            humidity_pct=48,
            wind_speed_kmh=12.3,
            rain_probability_pct=15,
            uv_index=4.8,
            precipitation_mm=0.0,
            is_day=True,
            observed_at="2026-12-17T10:45",
            timezone="Asia/Kolkata",
            forecast_condition="Partly cloudy",
            temp_max_c=28.6,
            temp_min_c=16.2,
            rain_probability_max_pct=20,
            uv_index_max=6.4,
            forecast_summary="Partly cloudy • High 28.6°C / Low 16.2°C • Max rain chance 20% • Max UV 6.4",
        )
        intl = news.NewsSectionResult(
            category="international",
            articles=[
                news.NewsArticle(
                    headline="Global Summit Reaches Clean Energy Accord",
                    summary="Leaders agreed on new grid investments for 2030.",
                    source="BBC World News",
                    published_at="2026-12-17 10:30 IST",
                    url="https://example.com/world/clean-energy",
                    category="international",
                )
            ],
            notice="Only 1 valid international news story was available (requested 2).",
        )
        indian = news.NewsSectionResult(
            category="indian",
            articles=[
                news.NewsArticle(
                    headline="Parliament Passes Digital Infrastructure Bill",
                    summary="Updates national data corridor standards.",
                    source="The Hindu",
                    published_at="2026-12-17 10:15 IST",
                    url="https://example.in/national/digital-bill",
                    category="indian",
                )
            ],
        )

        subject, plain, html_body = email_service.build_daily_briefing(w, intl, indian)
        self.assertIn("WeatherMate AI – Daily Briefing", subject)
        self.assertIn("Section 1: Today's Weather", html_body)
        self.assertIn("Section 2: International News", html_body)
        self.assertIn("Section 3: Indian News", html_body)
        self.assertIn("https://example.com/world/clean-energy", html_body)
        self.assertIn("https://example.in/national/digital-bill", html_body)
        self.assertIn("Partly cloudy • High 28.6°C", plain)

        env = {
            "GMAIL_SENDER_EMAIL": "sender@gmail.com",
            "GMAIL_APP_PASSWORD": "abcd efgh ijkl mnop",
        }
        with patch.dict(os.environ, env, clear=False), patch(
            "email_service.smtplib.SMTP"
        ) as mock_smtp:
            smtp_inst = mock_smtp.return_value.__enter__.return_value
            email_service.send_daily_briefing("reader@example.com", w, intl, indian)
            smtp_inst.starttls.assert_called_once()
            smtp_inst.login.assert_called_once_with("sender@gmail.com", "abcdefghijklmnop")
            smtp_inst.send_message.assert_called_once()

    def test_daily_report_execution_with_mocked_smtp(self) -> None:
        env = {
            "WEATHER_LOCATION": "Bengaluru, Karnataka, India",
            "WEATHER_LATITUDE": "12.9719",
            "WEATHER_LONGITUDE": "77.5937",
            "GMAIL_SENDER_EMAIL": "sender@gmail.com",
            "GMAIL_APP_PASSWORD": "abcdefghijklmnop",
            "RECIPIENT_EMAIL": "recipient@example.com",
        }
        fake_weather = weather.WeatherData(
            location_name="Bengaluru, Karnataka, India",
            latitude=12.9719,
            longitude=77.5937,
            temperature_c=26.0,
            feels_like_c=25.5,
            condition="Clear sky",
            condition_icon="☀️",
            weather_code=0,
            humidity_pct=40,
            wind_speed_kmh=9.0,
            rain_probability_pct=5,
            uv_index=5.0,
            precipitation_mm=0.0,
            is_day=True,
            observed_at="2026-12-17T15:50",
            timezone="Asia/Kolkata",
            forecast_summary="Clear sky • High 28.0°C / Low 16.0°C",
        )
        fake_intl = news.NewsSectionResult(category="international", articles=[])
        fake_indian = news.NewsSectionResult(category="indian", articles=[])
        mock_sender = MagicMock()

        with patch.dict(os.environ, env, clear=False):
            summary = daily_report.run_daily_report(
                weather_fetcher=MagicMock(return_value=fake_weather),
                news_fetcher=MagicMock(return_value=(fake_intl, fake_indian)),
                email_sender=mock_sender,
            )

        self.assertEqual(summary["location"], "Bengaluru, Karnataka, India")
        self.assertEqual(summary["recipient"], "recipient@example.com")
        mock_sender.assert_called_once()

    def test_manual_city_override_geocodes_and_ignores_fixed_coords(self) -> None:
        env = {
            "WEATHER_CITY_OVERRIDE": "Chennai",
            "WEATHER_LOCATION": "Bengaluru, Karnataka, India",
            "WEATHER_LATITUDE": "12.9719",
            "WEATHER_LONGITUDE": "77.5937",
        }
        chennai_loc = weather.LocationResult(
            name="Chennai",
            admin1="Tamil Nadu",
            country="India",
            latitude=13.08784,
            longitude=80.27847,
            source="manual",
        )
        with patch.dict(os.environ, env, clear=False), patch(
            "daily_report.geocode_city", return_value=[chennai_loc]
        ) as mock_geocode:
            resolved = daily_report.resolve_configured_location()

        mock_geocode.assert_called_once_with("Chennai")
        self.assertEqual(resolved.display_name(), "Chennai, Tamil Nadu, India")
        self.assertAlmostEqual(resolved.latitude, 13.08784)
        self.assertAlmostEqual(resolved.longitude, 80.27847)

    def test_scheduled_default_city_geocodes_without_fixed_coords(self) -> None:
        env = {
            "WEATHER_CITY_OVERRIDE": "",
            "WEATHER_LOCATION": "Bengaluru",
            "WEATHER_LATITUDE": "",
            "WEATHER_LONGITUDE": "",
        }
        blr_loc = weather.LocationResult(
            name="Bengaluru",
            admin1="Karnataka",
            country="India",
            latitude=12.97194,
            longitude=77.59369,
            source="manual",
        )
        with patch.dict(os.environ, env, clear=False), patch(
            "daily_report.geocode_city", return_value=[blr_loc]
        ) as mock_geocode:
            resolved = daily_report.resolve_configured_location()

        mock_geocode.assert_called_once_with("Bengaluru")
        self.assertEqual(resolved.display_name(), "Bengaluru, Karnataka, India")
        self.assertAlmostEqual(resolved.latitude, 12.97194)

    def test_github_actions_workflow_yaml_valid(self) -> None:
        workflow_path = PROJECT_ROOT / ".github" / "workflows" / "daily-weather-news.yml"
        self.assertTrue(workflow_path.exists(), "GitHub Actions workflow YAML is missing.")
        content = workflow_path.read_text(encoding="utf-8")

        # Validate required triggers, schedule, timezone, manual input, runner, script, and secrets
        self.assertIn("cron: '50 15 * * *'", content)
        self.assertIn("timezone: 'Asia/Kolkata'", content)
        self.assertIn("workflow_dispatch:", content)
        self.assertIn("description: 'Enter the city for the weather report'", content)
        self.assertIn("default: 'Chennai'", content)
        self.assertIn("WEATHER_CITY_OVERRIDE: ${{ github.event.inputs.city }}", content)
        self.assertIn("runs-on: ubuntu-latest", content)
        self.assertIn("python daily_report.py", content)
        for secret in (
            "GMAIL_SENDER_EMAIL",
            "GMAIL_APP_PASSWORD",
            "WEATHER_LOCATION",
            "WEATHER_LATITUDE",
            "WEATHER_LONGITUDE",
        ):
            self.assertIn(f"secrets.{secret}", content)

        try:
            import yaml  # type: ignore

            parsed = yaml.safe_load(content)
            self.assertIsInstance(parsed, dict)
            on_block = parsed.get("on") or parsed.get(True)
            self.assertIn("schedule", on_block)
            self.assertIn("workflow_dispatch", on_block)
            self.assertEqual(on_block["schedule"][0]["cron"], "50 15 * * *")
            self.assertEqual(on_block["schedule"][0]["timezone"], "Asia/Kolkata")
            city_input = on_block["workflow_dispatch"]["inputs"]["city"]
            self.assertEqual(city_input["description"], "Enter the city for the weather report")
            self.assertTrue(city_input["required"])
            self.assertEqual(city_input["type"], "string")
            self.assertEqual(city_input["default"], "Chennai")
        except ImportError:
            pass


if __name__ == "__main__":
    unittest.main()
