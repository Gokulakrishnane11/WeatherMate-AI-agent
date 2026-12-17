# WeatherMate AI – Daily Weather & News Briefing

A beginner-friendly Python project that fetches real-time weather and today's forecast from Open-Meteo, collects the top 2 International and top 2 Indian news headlines from reliable RSS feeds, displays them in a clean Streamlit app, and sends a daily HTML email briefing automatically via GitHub Actions and Gmail SMTP.

## Project Structure

```text
WeatherMate-AI/
├── app.py                              # Interactive Streamlit UI (location, weather, news, manual email send)
├── weather.py                          # Open-Meteo geocoding, reverse-geocoding, current weather & today's forecast
├── news.py                             # RSS news retrieval, recency sorting & duplicate filtering (Top 2 Intl + Top 2 India)
├── email_service.py                    # HTML + plain-text Daily Briefing builder and Gmail SMTP STARTTLS sender
├── daily_report.py                     # Standalone entry point for GitHub Actions / CLI automation
├── requirements.txt                    # Python dependencies
├── .env.example                        # Environment variable template
├── .gitignore
├── tests/
│   └── test_daily_briefing.py          # Automated unit & integration tests (mocked SMTP)
└── .github/
    └── workflows/
        └── daily-weather-news.yml      # Daily 15:50 IST (Asia/Kolkata) GitHub Actions workflow
```

## Features

- **Today's Weather (`weather.py`)**: Location name, current temperature, feels-like temperature, condition, humidity, wind speed, rain probability, UV index (when available), and today's forecast (`high/low`, max rain chance, max UV).
- **International News – Top 2 (`news.py`)**: Recent headlines, short RSS summaries (never fabricated), source names, publication dates in IST, and original article URLs from BBC World News, Al Jazeera, and NPR World with duplicate detection.
- **Indian News – Top 2 (`news.py`)**: Recent national developments from The Hindu, NDTV India, and Indian Express with duplicate detection and clear notices if fewer than 2 stories are available.
- **HTML Email Briefing (`email_service.py`)**: Clean 3-section email (`WeatherMate AI – Daily Briefing`) delivered via Gmail SMTP (`smtp.gmail.com:587` with STARTTLS).
- **Independent Cloud Automation (`.github/workflows/daily-weather-news.yml`)**: Runs `daily_report.py` daily at `15:50` `Asia/Kolkata` via GitHub Actions (no local laptop or Streamlit server needed).

## Local Setup

1. Create and activate a virtual environment inside `WeatherMate-AI/`:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in your values:
   ```powershell
   Copy-Item .env.example .env
   ```
3. Run the Streamlit UI:
   ```powershell
   streamlit run app.py
   ```
4. Or run the standalone daily report script locally:
   ```powershell
   python daily_report.py
   ```

## GitHub Secrets Setup

In your GitHub repository, go to **Settings → Secrets and variables → Actions → New repository secret** and add:

| Secret Name | Required | Description |
| --- | --- | --- |
| `GMAIL_SENDER_EMAIL` | Yes | Gmail address used to send the daily briefing. |
| `GMAIL_APP_PASSWORD` | Yes | 16-character Google App Password (never use your main Gmail password). |
| `WEATHER_LOCATION` | Yes | Default city or display name for scheduled runs (e.g., `Bengaluru` or `Bengaluru, Karnataka, India`). Coordinates are geocoded automatically if latitude/longitude secrets are omitted. |
| `WEATHER_LATITUDE` | Optional | Fixed latitude coordinate (optional when `WEATHER_LOCATION` is provided; ignored during manual city runs). |
| `WEATHER_LONGITUDE` | Optional | Fixed longitude coordinate (optional when `WEATHER_LOCATION` is provided; ignored during manual city runs). |
| `RECIPIENT_EMAIL` | Optional | Recipient address (defaults to `GMAIL_SENDER_EMAIL` if omitted). |
| `GROQ_API_KEY` | Not needed | Not required in this version because RSS summaries are used directly without LLM rewriting or hallucination risk. |

## Manual Workflow Testing in GitHub Actions

1. Push `WeatherMate-AI` to your GitHub repository.
2. Add the GitHub Secrets listed above.
3. Open the **Actions** tab → select **Daily Weather and News Briefing** → click **Run workflow** (`workflow_dispatch`).
4. Enter a `city` (defaults to `Chennai`) and run the workflow; `daily_report.py` automatically geocodes the entered city.
5. Inspect the workflow logs (no credentials are logged) and verify receipt of the email.

## Running Tests

Tests mock SMTP so no real emails are sent during test runs:

```powershell
python -m unittest discover -s tests -v
```
