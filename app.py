"""WeatherMate AI — Daily Weather & News Briefing (Streamlit UI)."""

from __future__ import annotations

import html
import os
import streamlit as st
from dotenv import load_dotenv
from streamlit_js_eval import get_geolocation

from email_service import send_daily_briefing, validate_email
from news import NewsSectionResult, fetch_daily_news
from weather import (
    LocationResult,
    WeatherData,
    fetch_weather,
    geocode_city,
    reverse_geocode,
)

load_dotenv()

st.set_page_config(
    page_title="WeatherMate AI",
    page_icon="🌤️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    .block-container {
        padding-top: 2rem;
        padding-bottom: 2.5rem;
        max-width: 1100px;
    }
    .wm-card {
        background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
        color: #f8fafc;
        border-radius: 14px;
        padding: 1.4rem 1.6rem;
        margin-bottom: 1rem;
        border: 1px solid #334155;
    }
    .wm-card-sub {
        color: #cbd5e1;
        font-size: 0.92rem;
        margin-top: 0.25rem;
    }
    .wm-forecast-box {
        background: #eff6ff;
        border-left: 4px solid #2563eb;
        border-radius: 8px;
        padding: 0.85rem 1.1rem;
        color: #1e3a8a;
        margin-top: 0.75rem;
    }
    .wm-news-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 10px;
        padding: 0.95rem 1.1rem;
        margin-bottom: 0.75rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _init_state() -> None:
    defaults = {
        "detect_active": True,
        "geo_nonce": 0,
        "geo_error": None,
        "location": None,
        "city_matches": [],
        "weather": None,
        "intl_news": None,
        "indian_news": None,
        "last_error": None,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _load_weather_and_news(location: LocationResult) -> None:
    """Fetch Open-Meteo weather/forecast and latest RSS news."""
    st.session_state.last_error = None
    st.session_state.location = location
    try:
        with st.spinner(f"Fetching real-time weather for {location.display_name()}..."):
            weather = fetch_weather(location)
        st.session_state.weather = weather
    except Exception as exc:
        st.session_state.weather = None
        st.session_state.last_error = f"Could not fetch weather data: {exc}"
        return

    if st.session_state.intl_news is None or st.session_state.indian_news is None:
        with st.spinner("Fetching latest International and Indian news..."):
            intl_news, indian_news = fetch_daily_news(limit_per_category=2)
        st.session_state.intl_news = intl_news
        st.session_state.indian_news = indian_news


def _handle_browser_geolocation() -> None:
    """Poll browser geolocation when active and resolve coordinates safely."""
    if not st.session_state.detect_active:
        return

    geo_data = get_geolocation(component_key=f"wm_geo_{st.session_state.geo_nonce}")
    if geo_data is None:
        return

    st.session_state.detect_active = False

    if isinstance(geo_data, dict) and "coords" in geo_data:
        coords = geo_data["coords"]
        lat = float(coords["latitude"])
        lon = float(coords["longitude"])
        st.session_state.geo_error = None
        st.session_state.city_matches = []
        loc = reverse_geocode(lat, lon)
        _load_weather_and_news(loc)
    else:
        err = geo_data.get("error", {}) if isinstance(geo_data, dict) else {}
        code = err.get("code")
        if code == 1:
            st.session_state.geo_error = (
                "Location permission was denied in the browser. "
                "Please enter your city manually above."
            )
        elif code == 2:
            st.session_state.geo_error = (
                "Browser location is currently unavailable. "
                "Please enter your city manually above."
            )
        elif code == 3:
            st.session_state.geo_error = (
                "Location request timed out. "
                "Please try again or enter your city manually above."
            )
        else:
            st.session_state.geo_error = (
                "Could not detect browser location. "
                "Please enter your city manually above."
            )


def _render_weather_card(weather: WeatherData) -> None:
    st.markdown(
        f"""
        <div class="wm-card">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;">
                <div>
                    <div style="font-size:1.55rem;font-weight:700;">
                        {html.escape(weather.condition_icon)} {html.escape(weather.location_name)}
                    </div>
                    <div class="wm-card-sub">
                        {html.escape(weather.condition)} &bull; Observed {html.escape(weather.observed_at)} ({html.escape(weather.timezone)})
                    </div>
                </div>
                <div style="text-align:right;">
                    <div style="font-size:2.3rem;font-weight:700;line-height:1.1;">
                        {weather.temperature_c}°C
                    </div>
                    <div class="wm-card-sub">Feels like {weather.feels_like_c}°C</div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Humidity", f"{weather.humidity_pct}%")
    c2.metric("Wind Speed", f"{weather.wind_speed_kmh} km/h")
    rain_display = (
        f"{weather.rain_probability_pct}%"
        if weather.rain_probability_pct is not None
        else "N/A"
    )
    c3.metric("Rain Probability", rain_display)
    uv_display = f"{weather.uv_index}" if weather.uv_index is not None else "N/A"
    c4.metric("UV Index", uv_display)

    forecast_text = weather.forecast_summary or weather.condition
    st.markdown(
        f"""
        <div class="wm-forecast-box">
            <strong>📅 Today's Forecast:</strong> {html.escape(forecast_text)}
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_news_column(title: str, section: NewsSectionResult) -> None:
    st.markdown(f"#### {title}")
    if section.notice:
        st.warning(section.notice)
    if not section.articles:
        st.info("No stories available.")
        return

    for art in section.articles:
        summary_html = (
            f"<p style='margin:6px 0;color:#334155;font-size:0.93rem;'>{html.escape(art.summary)}</p>"
            if art.summary
            else "<p style='margin:6px 0;color:#64748b;font-size:0.88rem;font-style:italic;'>Summary not provided by source.</p>"
        )
        safe_url = html.escape(art.url, quote=True)
        st.markdown(
            f"""
            <div class="wm-news-card">
                <div style="font-weight:600;font-size:1rem;">
                    <a href="{safe_url}" target="_blank" rel="noopener noreferrer" style="color:#1d4ed8;text-decoration:none;">
                        {html.escape(art.headline)}
                    </a>
                </div>
                {summary_html}
                <div style="font-size:0.82rem;color:#64748b;">
                    <strong>{html.escape(art.source)}</strong> &bull; {html.escape(art.published_at)}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def _render_news_section(
    intl_news: NewsSectionResult,
    indian_news: NewsSectionResult,
) -> None:
    header_col, btn_col = st.columns([3.5, 1.0])
    with header_col:
        st.subheader("📰 Daily News Headlines")
    with btn_col:
        if st.button("🔄 Refresh News", use_container_width=True):
            with st.spinner("Refreshing International and Indian news..."):
                intl_fresh, indian_fresh = fetch_daily_news(limit_per_category=2)
            st.session_state.intl_news = intl_fresh
            st.session_state.indian_news = indian_fresh
            st.rerun()

    col1, col2 = st.columns(2)
    with col1:
        _render_news_column("🌍 International News (Top 2)", intl_news)
    with col2:
        _render_news_column("🇮🇳 Indian News (Top 2)", indian_news)


def _render_email_section(
    weather: WeatherData,
    intl_news: NewsSectionResult,
    indian_news: NewsSectionResult,
) -> None:
    st.divider()
    st.subheader("📧 Send Daily Briefing via Gmail")

    smtp_configured = bool(
        (os.getenv("GMAIL_SENDER_EMAIL") or "").strip()
        and (os.getenv("GMAIL_APP_PASSWORD") or "").strip()
        and os.getenv("GMAIL_SENDER_EMAIL") != "your_gmail_address@gmail.com"
        and os.getenv("GMAIL_APP_PASSWORD") != "your_16_char_gmail_app_password"
    )
    if not smtp_configured:
        st.info(
            "Configure `GMAIL_SENDER_EMAIL` and `GMAIL_APP_PASSWORD` in `.env` to enable sending briefings."
        )

    default_recipient = (os.getenv("RECIPIENT_EMAIL") or "").strip()
    with st.form("email_report_form", clear_on_submit=False):
        col_input, col_btn = st.columns([3, 1])
        with col_input:
            recipient = st.text_input(
                "Recipient Email Address",
                value=default_recipient,
                placeholder="you@example.com",
                label_visibility="collapsed",
            )
        with col_btn:
            submitted = st.form_submit_button("Send Briefing", use_container_width=True, type="primary")

    if submitted:
        try:
            clean_recipient = validate_email(recipient)
            with st.spinner("Sending Daily Briefing via Gmail SMTP..."):
                send_daily_briefing(clean_recipient, weather, intl_news, indian_news)
            st.success(f"Daily Weather & News Briefing sent to {clean_recipient}!")
        except Exception as exc:
            st.error(f"Email could not be sent: {exc}")


def main() -> None:
    _init_state()

    st.title("🌤️ WeatherMate AI")
    st.caption("Daily Weather & News Briefing • Open-Meteo + RSS Feeds + Gmail SMTP")

    # Location controls
    st.subheader("📍 Location")
    loc_col1, loc_col2 = st.columns([1.2, 3.3])

    with loc_col1:
        if st.button("📡 Detect My Location", use_container_width=True):
            st.session_state.detect_active = True
            st.session_state.geo_nonce += 1
            st.session_state.geo_error = None
            st.session_state.city_matches = []
            st.rerun()

    with loc_col2:
        with st.form("city_search_form", border=False):
            in_col, btn_col = st.columns([2.3, 1.0])
            with in_col:
                city_input = st.text_input(
                    "Manual City / Location",
                    placeholder="Or enter a city (e.g., Bengaluru, London, Tokyo)",
                    label_visibility="collapsed",
                )
            with btn_col:
                search_clicked = st.form_submit_button("🔍 Search City", use_container_width=True)

    if search_clicked:
        st.session_state.detect_active = False
        st.session_state.geo_error = None
        try:
            matches = geocode_city(city_input)
            st.session_state.city_matches = matches
            _load_weather_and_news(matches[0])
        except Exception as exc:
            st.session_state.city_matches = []
            st.error(str(exc))

    if len(st.session_state.city_matches) > 1:
        labels = [m.display_name() for m in st.session_state.city_matches]
        current_loc: LocationResult | None = st.session_state.location
        default_idx = 0
        if current_loc and current_loc.display_name() in labels:
            default_idx = labels.index(current_loc.display_name())

        selected_label = st.selectbox(
            "Multiple matching locations found — select one:",
            options=labels,
            index=default_idx,
        )
        selected_loc = st.session_state.city_matches[labels.index(selected_label)]
        if current_loc is None or (
            selected_loc.latitude != current_loc.latitude
            or selected_loc.longitude != current_loc.longitude
        ):
            _load_weather_and_news(selected_loc)

    _handle_browser_geolocation()

    if st.session_state.geo_error:
        st.info(f"ℹ️ {st.session_state.geo_error}")
    elif st.session_state.detect_active and st.session_state.location is None:
        st.info(
            "Waiting for browser location permission... or enter a city above to start immediately."
        )

    if st.session_state.last_error:
        st.error(st.session_state.last_error)

    weather: WeatherData | None = st.session_state.weather
    if weather is not None:
        st.divider()
        st.subheader("🌡️ Today's Weather")
        _render_weather_card(weather)

        if st.session_state.intl_news is None or st.session_state.indian_news is None:
            intl_news, indian_news = fetch_daily_news(limit_per_category=2)
            st.session_state.intl_news = intl_news
            st.session_state.indian_news = indian_news

        st.divider()
        _render_news_section(st.session_state.intl_news, st.session_state.indian_news)
        _render_email_section(
            weather,
            st.session_state.intl_news,
            st.session_state.indian_news,
        )


if __name__ == "__main__":
    main()
