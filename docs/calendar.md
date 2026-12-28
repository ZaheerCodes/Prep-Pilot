# Connecting Google Calendar to PrepPilot

This integration is for the single-student app running on your own computer.
The dashboard, progress tracking and re-planning also work without Google.

## One-time setup

1. In [Google Cloud Console](https://console.cloud.google.com/), select your project and enable the Google Calendar API.
2. Under Google Auth Platform, configure the consent screen. If your app is in testing mode, add your Google account as a test user.
3. Create an OAuth client of type **Desktop app**. Download the client JSON into the ignored project folder as `data/calendar-client.json`. To use a different location, set `GOOGLE_CALENDAR_CLIENT_FILE` in your local `.env`.
4. Start Streamlit locally and set up a personal schedule. Once the schedule is active, open **Calendar sync** and choose **Connect Google Calendar**.
5. Sign into the intended Google account in the browser. The app requests permission to manage events on calendars you own. For a class demonstration use a dedicated test account.

Google's [Python quickstart](https://developers.google.com/workspace/calendar/api/quickstart/python) covers client creation. Use PrepPilot's connection button for sign-in. The session keeps the resulting credentials in memory. Disconnecting clears the local connection. To withdraw the grant, remove the app from your Google account.

## What sync changes

Select **Review in Schedule** to inspect upcoming study days before choosing **Sync schedule**. This writes to the signed-in account's primary calendar. Each day from today onward has a single all-day event with topics in the title, hours in the description and one popup reminder at the start of the day. The reminder is tied to midnight in the calendar's time zone.

After approving a replacement, sync again. PrepPilot updates its entries for that saved setup and removes obsolete upcoming entries. It leaves past dates and other setups alone. Separate setups can have overlapping study days. A fresh database creates new setup identifiers, so keep the original SQLite database when moving the app.

If a sync stops partway through, retry with the same setup and Google account. A draft or rejected replacement cannot be synced. The previous approved version stays available.
