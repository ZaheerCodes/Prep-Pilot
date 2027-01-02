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

Open [PrepPilot](http://127.0.0.1:8512). In **Practice**, choose **Open practice schedule** to load a reviewed sample starting today. Select a session in **Schedule** to check in. Creating or updating a personal schedule uses Gemini.

## Use your own files

For live extraction and scheduling, put your key in a local `.env` file. The model setting is optional.

```dotenv
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-3.1-flash-lite
```

1. Select **Add course** in **Courses** and choose an outline. PrepPilot extracts the course name and topics into a card. Review or rename topics in its table and attach past papers if available. Files can be PDF, PPTX, PNG or JPEG.
2. Select an exam file in **Datesheet**. PrepPilot extracts exam entries automatically and links unique exact name matches. Confirm shorter names against their course or enter dates manually. Review the dates and times in the table.
3. In **Courses**, rate each topic from 1 (strongest) to 5 (weakest). Quiz scores and per-topic study estimates are optional. Set your usual availability and any date overrides in **Study Hours**.
4. PrepPilot creates the first schedule after setup is complete and activates it after review. If scheduling fails, the review appears in a dialog. Calculated priorities are available in **Topics Priority** under **Tools**.
5. Switch between **Today** and **All days** in the Agenda. Select a due session to mark it. After saving an edit or marking a missed session, open **Update Schedule** to review the changes. If the update fails, your current schedule stays active. Choose **Keep changes** to correct your inputs or **Try again** to retry immediately. To undo pending edits, reopen **Update Schedule** and choose **Discard changes**. Your check-ins stay recorded.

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
