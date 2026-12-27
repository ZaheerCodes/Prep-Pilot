# PrepPilot

A multi-agent exam preparation planner, built for an Agent-Based Modelling course project.

> **Status:** In development. The features below are planned, not all working yet.

## What it does

PrepPilot reads an exam datesheet, course outlines and past papers, ranks every topic, and builds a day-by-day preparation plan that fits your study hours. Nothing changes until you approve it. If you miss a topic, it proposes a new plan.

## Agents

| Agent | Job |
|---|---|
| Coordinator | Runs the agents in order and controls re-planning |
| Document Reader | Extracts exam dates, topics and past paper marks |
| Priority Analyst | Ranks topics and estimates study hours |
| Scheduler | Drafts the plan using a language model |
| Reviewer | Checks the plan with code and sends it back if needed |
| Progress Monitor | Tracks what was studied |

Topic priority = Weightage × Weakness × Urgency.

## Tech stack

Python, LangGraph, Gemini API, Streamlit, SQLite, Pydantic, PyMuPDF, python-pptx.

## Setup (Windows, Git Bash)

```bash
git clone https://github.com/ZaheerCodes/Prep-Pilot.git
cd Prep-Pilot
python -m venv .venv
source .venv/Scripts/activate
pip install -r requirements.txt
```

Create a `.env` file with your own key:

```
GEMINI_API_KEY=your_key_here
```

Then run:

```bash
streamlit run app.py
```

## Authors

Mian Muhammad Zaheer and Minahil Mehmood
