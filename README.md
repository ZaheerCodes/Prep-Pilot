# PrepPilot

PrepPilot is a local exam revision planner built for the Agent-Based Modelling course at UET. It reads a datesheet, course outlines and past papers, ranks topics and proposes a day-by-day schedule. Students check the extracted data and approve a plan before tracking progress or syncing with Google Calendar.

**Version 1 is ready for manual testing.** Start with the offline practice draft or follow the [manual test checklist](docs/MANUAL_TESTS.md).

## Run on Windows

Tested with Python 3.13. From the repository root in PowerShell, create the virtual environment once and install the dependencies.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Start the local application.

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8512
```

Open [PrepPilot](http://127.0.0.1:8512). In **Practice**, choose **Open practice plan** to load a reviewed sample starting today. Approve it in **Schedule**, then select a session to check in. Calendar sync is available for approved personal plans. Generating a new draft uses Gemini.

## Use your own files

For live extraction and scheduling, put your key in a local `.env` file. The model setting is optional.

```dotenv
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-3.1-flash-lite
```

1. Upload an exam file in **Datesheet** and one outline per named course in **Materials & hours**. Add past papers if available. Files can be PDF, PPTX, PNG or JPEG. Set usual hours and date overrides in **Materials & hours**, then select **Save availability**. Use zero for a day off.
2. In **Datesheet**, preview the locally extracted text and select **Extract exam data** to send the text to Gemini. Review and save the exam dates and times.
3. In **Topics**, verify the topics and rate each one from 1 (strongest) to 5 (weakest). Review optional quiz scores and study estimates, then select **Save topics**.
4. In **Schedule**, select **Generate draft** and check the agenda and Reviewer report. Approve a passing plan, reject the draft or request changes.
5. Switch between **Today** and **All dates** in the Schedule agenda. Select a due session to mark it. Use **Change plan inputs** to open the relevant editor. Save your edits and generate a replacement in Schedule. The draft review shows the changes and lets you keep the current plan or approve the replacement.
6. In **Calendar sync**, select **Review in Schedule** to see the upcoming study days before syncing. Follow the [connection guide](docs/calendar.md) to configure OAuth.

## How the agents cooperate

| Component | Responsibility |
|---|---|
| Coordinator | Validates workflow state, hands data between steps, limits retries and records timing |
| Document Reader | Uses Gemini to extract exam information, topics and mark allocations |
| Priority Analyst | Calculates topic weights, urgency, weakness and editable time estimates |
| Scheduler | Uses Gemini to propose study, revision and practice sessions |
| Reviewer | Checks coverage, capacity, deadlines and revision spacing in Python. Returns specific feedback for up to three rounds |
| Progress Monitor | Records completed or missed sessions and identifies work to reschedule |

The workflow uses Python, Pydantic, Streamlit and SQLite. PyMuPDF, python-pptx and RapidOCR handle documents. The current ranking rule is `weightage * weakness / max(1, days_left)`. The [evaluation guide](docs/research/EVALUATION.md) explains the assumptions behind the scores and durations.

## Research and tests

- [Input guide and complete synthetic case](docs/research/INPUTS.md)
- [Experiment protocol and metrics](docs/research/EVALUATION.md)
- [Recorded four-configuration pilot](examples/evaluation-pilot.json)

**Practice** opens read-only recordings in Schedule and Topics. **Evaluation** compares four configurations, stores individual results and exports CSV and JSON. The bundled scenarios vary one synthetic source set. Use independently prepared cases for the paper.

Run the automated suite from the repository root. The tests use local fixtures and temporary databases. They do not require live Gemini or Calendar access.

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

## Data and limitations

This is a single-student application for a trusted local machine. Extracted source text, saved inputs, plans, progress and research records are stored in `data/preppilot.sqlite`. Keep `.env`, calendar credentials, personal documents and the database out of Git.

Live actions send relevant data to Google. Extraction includes document text, file names and course tags. Scheduling uses the study inputs and requested changes. Live evaluation may send reference answers to a separate judge. Calendar sync shares approved daily event details. Use only data you have permission to share. Model calls can consume quota and incur charges.

Scans and model output may contain errors. A passing review checks the implemented scheduling rules. It does not establish learning gains or guarantee that the model followed every preference.

## Authors

Mian Muhammad Zaheer and Minahil Mehmood
