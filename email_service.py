"""Gmail SMTP service for sending the WeatherMate AI Daily Briefing."""

from __future__ import annotations

import html
import os
import re
import smtplib
from email.message import EmailMessage

from dotenv import load_dotenv

from news import NewsArticle, NewsSectionResult
from weather import WeatherData

GMAIL_SMTP_HOST = "smtp.gmail.com"
GMAIL_SMTP_PORT = 587
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_email(address: str) -> str:
    """Validate and return a cleaned email address."""
    cleaned = address.strip()
    if not cleaned or not EMAIL_REGEX.match(cleaned):
        raise ValueError("Please enter a valid recipient email address.")
    return cleaned


def _format_news_plain(title: str, section: NewsSectionResult) -> str:
    lines = [title, "-" * len(title)]
    if section.notice:
        lines.append(f"Note: {section.notice}")
    if not section.articles:
        lines.append("  No stories available.")
    else:
        for idx, art in enumerate(section.articles, start=1):
            lines.append(f"{idx}. {art.headline}")
            if art.summary:
                lines.append(f"   Summary: {art.summary}")
            lines.append(f"   Source: {art.source} | Published: {art.published_at}")
            lines.append(f"   Link: {art.url}")
    return "\n".join(lines)


def _format_news_html(title: str, section: NewsSectionResult) -> str:
    notice_html = ""
    if section.notice:
        notice_html = (
            "<p style='margin:6px 0 10px 0;padding:8px 10px;background:#fffbeb;"
            "border-left:3px solid #d97706;color:#92400e;font-size:13px;'>"
            f"{html.escape(section.notice)}</p>"
        )

    cards: list[str] = []
    for art in section.articles:
        summary_html = (
            f"<p style='margin:6px 0;color:#334155;font-size:14px;line-height:1.45;'>"
            f"{html.escape(art.summary)}</p>"
            if art.summary
            else "<p style='margin:6px 0;color:#64748b;font-size:13px;font-style:italic;'>Summary not provided by source.</p>"
        )
        safe_url = html.escape(art.url, quote=True)
        cards.append(
            "<div style='border:1px solid #e2e8f0;border-radius:8px;padding:12px 14px;margin-bottom:10px;background:#ffffff;'>"
            f"<div style='font-size:15px;font-weight:600;color:#0f172a;'>"
            f"<a href='{safe_url}' style='color:#1d4ed8;text-decoration:none;'>{html.escape(art.headline)}</a>"
            "</div>"
            f"{summary_html}"
            f"<div style='font-size:12px;color:#64748b;margin-top:6px;'>"
            f"<strong>{html.escape(art.source)}</strong> &bull; {html.escape(art.published_at)} &bull; "
            f"<a href='{safe_url}' style='color:#2563eb;'>Read full article</a>"
            "</div>"
            "</div>"
        )

    body_html = "".join(cards) if cards else "<p style='color:#64748b;font-size:14px;'>No stories available.</p>"
    return (
        f"<h3 style='margin:20px 0 8px 0;color:#0f172a;border-bottom:1px solid #e2e8f0;padding-bottom:6px;'>"
        f"{html.escape(title)}</h3>"
        f"{notice_html}"
        f"{body_html}"
    )


def build_daily_briefing(
    weather: WeatherData,
    international_news: NewsSectionResult,
    indian_news: NewsSectionResult,
) -> tuple[str, str, str]:
    """Generate email subject, plain-text body, and HTML body for the Daily Briefing."""
    subject = (
        f"WeatherMate AI – Daily Briefing: {weather.location_name} "
        f"({weather.temperature_c}°C, {weather.condition})"
    )

    rain_str = (
        f"{weather.rain_probability_pct}%"
        if weather.rain_probability_pct is not None
        else "Unavailable"
    )
    uv_str = f"{weather.uv_index}" if weather.uv_index is not None else "Unavailable"
    temp_range = (
        f"High {weather.temp_max_c}°C / Low {weather.temp_min_c}°C"
        if weather.temp_max_c is not None and weather.temp_min_c is not None
        else "Unavailable"
    )
    forecast_line = weather.forecast_summary or weather.condition

    plain_body = "\n".join(
        [
            "WeatherMate AI – Daily Briefing",
            "================================",
            "",
            "Section 1: Today's Weather",
            "--------------------------",
            f"Location:         {weather.location_name}",
            f"Observed:         {weather.observed_at} ({weather.timezone})",
            f"Condition:        {weather.condition}",
            f"Temperature:      {weather.temperature_c}°C (Feels like {weather.feels_like_c}°C)",
            f"Humidity:         {weather.humidity_pct}%",
            f"Wind Speed:       {weather.wind_speed_kmh} km/h",
            f"Rain Probability: {rain_str}",
            f"UV Index:         {uv_str}",
            f"Today's Range:    {temp_range}",
            f"Today's Forecast: {forecast_line}",
            "",
            _format_news_plain("Section 2: International News", international_news),
            "",
            _format_news_plain("Section 3: Indian News", indian_news),
            "",
            "--",
            "Generated by WeatherMate AI • Weather: Open-Meteo • News: RSS Feeds",
        ]
    )

    intl_html = _format_news_html("Section 2: International News", international_news)
    indian_html = _format_news_html("Section 3: Indian News", indian_news)

    html_body = f"""<!DOCTYPE html>
<html>
<body style="font-family:Segoe UI,Arial,sans-serif;color:#1e293b;background:#f8fafc;padding:20px;margin:0;">
  <div style="max-width:650px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;border-radius:12px;padding:24px;">
    <h2 style="margin:0 0 4px 0;color:#0f172a;">{html.escape(weather.condition_icon)} WeatherMate AI – Daily Briefing</h2>
    <p style="margin:0 0 18px 0;color:#475569;font-size:14px;">
      <strong>{html.escape(weather.location_name)}</strong> &bull; Observed {html.escape(weather.observed_at)} ({html.escape(weather.timezone)})
    </p>

    <h3 style="margin:0 0 10px 0;color:#0f172a;border-bottom:1px solid #e2e8f0;padding-bottom:6px;">
      Section 1: Today's Weather
    </h3>
    <table style="width:100%;border-collapse:collapse;background:#f1f5f9;border-radius:8px;margin-bottom:10px;font-size:14px;">
      <tr>
        <td style="padding:10px 12px;"><strong>Condition:</strong> {html.escape(weather.condition)}</td>
        <td style="padding:10px 12px;"><strong>Temperature:</strong> {weather.temperature_c}&deg;C (Feels like {weather.feels_like_c}&deg;C)</td>
      </tr>
      <tr>
        <td style="padding:10px 12px;"><strong>Humidity:</strong> {weather.humidity_pct}%</td>
        <td style="padding:10px 12px;"><strong>Wind Speed:</strong> {weather.wind_speed_kmh} km/h</td>
      </tr>
      <tr>
        <td style="padding:10px 12px;"><strong>Rain Probability:</strong> {html.escape(rain_str)}</td>
        <td style="padding:10px 12px;"><strong>UV Index:</strong> {html.escape(uv_str)}</td>
      </tr>
      <tr>
        <td colspan="2" style="padding:10px 12px;border-top:1px solid #e2e8f0;">
          <strong>Today's Forecast:</strong> {html.escape(forecast_line)}
        </td>
      </tr>
    </table>

    {intl_html}
    {indian_html}

    <p style="margin:22px 0 0 0;font-size:12px;color:#94a3b8;text-align:center;">
      WeatherMate AI &bull; Weather data from Open-Meteo &bull; News from verified RSS feeds
    </p>
  </div>
</body>
</html>
"""
    return subject, plain_body, html_body


def send_daily_briefing(
    recipient_email: str,
    weather: WeatherData,
    international_news: NewsSectionResult,
    indian_news: NewsSectionResult,
) -> None:
    """Send the WeatherMate AI Daily Briefing email via Gmail SMTP STARTTLS."""
    recipient = validate_email(recipient_email)

    load_dotenv()
    sender_email = (os.getenv("GMAIL_SENDER_EMAIL") or "").strip()
    app_password = (os.getenv("GMAIL_APP_PASSWORD") or "").replace(" ", "").strip()

    if (
        not sender_email
        or sender_email == "your_gmail_address@gmail.com"
        or not app_password
        or app_password == "your_16_char_gmail_app_password"
    ):
        raise EnvironmentError(
            "Gmail SMTP credentials are not configured. Set GMAIL_SENDER_EMAIL and GMAIL_APP_PASSWORD."
        )

    subject, plain_body, html_body = build_daily_briefing(
        weather, international_news, indian_news
    )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender_email
    msg["To"] = recipient
    msg.set_content(plain_body)
    msg.add_alternative(html_body, subtype="html")

    try:
        with smtplib.SMTP(GMAIL_SMTP_HOST, GMAIL_SMTP_PORT, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(sender_email, app_password)
            server.send_message(msg)
    except smtplib.SMTPAuthenticationError as exc:
        raise PermissionError(
            "Gmail SMTP authentication failed. Verify GMAIL_SENDER_EMAIL and GMAIL_APP_PASSWORD."
        ) from exc
    except smtplib.SMTPException as exc:
        raise RuntimeError(f"Failed to send email via Gmail SMTP: {type(exc).__name__}") from exc
