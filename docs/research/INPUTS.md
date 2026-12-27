# PrepPilot test case guide | Version 1

**One test case represents one student preparing for a set of exams.** The student uploads documents and fills in a form. As the researcher, you record those choices and prepare an answer key so you can check the system later.

Start with [TC001](TC001/). It contains a complete example you can copy. The [evaluation guide](EVALUATION.md) explains how to run your cases and interpret the results.

## 1. What files does the student upload?

| Input | Quantity | Required? | Structure |
|---|---|---|---|
| Datesheet | 1 for all selected courses | Yes | Flexible |
| Course outline | 1 per course | Yes | Flexible |
| Past papers | 0 or more per course | No | Flexible |

**File types for Version 1** include PDF, PPTX, PNG and JPEG (.jpg or .jpeg). Start with readable PDFs. For a multi-page scan, combine the pages into one PDF per document.

- **Datesheet.** Include the course name, exam date and start time if known. For example, “Operating Systems, 12 January 2027, 9 AM” works in a table or a sentence. Other courses may appear on the same sheet.
- **Course outline.** Include at least one identifiable topic. A weekly plan, bullet list or syllabus table works. For example, “Week 3 — Paging” identifies Paging as a topic.
- **Past papers.** Include questions and the marks for each question. For the first cases, choose compulsory questions that clearly belong to one topic each.

Use synthetic documents or remove personal details. For a straightforward first case, use consistent course names and spell out the month and year.

## 2. What does the student type or select?

| Input | Data type | Allowed values | Required? |
|---|---|---|---|
| Course tag for each outline or paper | Text | Name of the course it belongs to | Yes |
| Usual daily study hours | Number | 0–24 | Yes |
| Study hours on a particular date | Number | 0–24 | No |
| Weakness rating for each topic | Whole number | 1–5 | Yes |
| Latest quiz score for each topic | Percentage | 0–100 | No |
| Edited study hours for a topic | Number | Greater than 0 | No |
| Corrected exam date or time | Date or time | Valid date or time | If the reader made a mistake |
| Corrected or missing topic | Text | Nonempty topic name | If the list is wrong or incomplete |

**How to interpret the values**

- **Weakness** ranges from 1 (strongest) to 5 (weakest).
- **Quiz score** can be blank if the student has no score. A score of 0 means the student took the quiz and scored zero.
- **Daily hours** give the total time available. If the student usually studies 4 hours but enters 5.5 for Sunday, Sunday has 5 hours and 30 minutes in total. Enter 0 for a day off.
- **Topic hours** give the time a student wants to spend on one topic. Leave this blank to use PrepPilot's estimate. Students do not enter study start or end times.

## 3. What is flexible and what is strict?

| Responsibility | Handled by | What this means for your cases |
|---|---|---|
| Reading document layouts | Language model (LLM) | Headings, column order and wording may vary. |
| Recognizing courses and topics | LLM | Topics can appear in lists, tables or paragraphs. |
| Interpreting exam dates and times | LLM | “9 AM” and “09:00” can mean the same thing. |
| Matching questions to topics | LLM | The question need not contain the exact topic name. |
| Reading scanned text | Optical character recognition (OCR) | A scan can test how well the system reads an image. |
| Validating numerical ranges | Python | A weakness rating of 6 must be rejected. |
| Checking required inputs | Python | A missing outline must block setup. Missing past papers are allowed. |
| Calculating priorities | Python | The same verified inputs and rules should give the same ranking. |
| Generating study schedules | LLM | Several different schedules may be valid. |
| Checking scheduling constraints | Python | Check deadlines, topic coverage and daily hours for every plan. |

**Keep the JSON field names fixed even when the documents look different.** For example, a datesheet can say “12 Jan 2027” or “January 12, 2027”. Record both as `2027-01-12` in the answer key.

## 4. How to prepare your first case

### Step 1. Copy the example folder

Copy [TC001](TC001/) and rename the copy `TC002`. Give each new case a unique ID. Keep TC001 unchanged so you can refer back to it.

| What to open | What to put there |
|---|---|
| [files/](TC001/files/) | The documents the student would upload |
| [case.json](TC001/case.json) | The student's setup, including file locations and available hours |
| [verified.json](TC001/verified.json) | The correct answers from the documents, plus the student's ratings and optional edits |

Only the researcher prepares these two JSON files. Click either filename above to see the full example.

### Step 2. Fill in case.json

Replace the sample documents in your copy. Then edit the following fields.

| Field | What to enter | Example from TC001 |
|---|---|---|
| `format_version` | Keep this at 1 | `1` |
| `case_id` | Match the folder name | `"TC001"` |
| `scenario` | Briefly describe what you want to test | Two courses, only one with a past paper |
| `as_of` | The day the student starts planning | `"2027-01-07"` |
| `usual_hours` | Hours available on a normal day | `4` |
| `overrides` | Dates with different hours. Use `{}` if none. | `{"2027-01-08": 0, "2027-01-10": 5.5}` |
| `datesheet` | Path from the case folder to the datesheet | `"files/datesheet.pdf"` |
| `courses` | One entry per selected course | Operating Systems and Database Systems |

For each course, enter its `name`, the path to its `outline` and a list of `past_papers`. Use `[]` when the student has no papers for that course. Include at least one course.

### Step 3. Prepare verified.json by hand

**Do this before seeing any system output.** Copy the same `as_of` date and course names from case.json. For each course, read the datesheet and record `exam_date` and, if known, `exam_time`. Then list the outline topics under `topics`.

Each topic combines two kinds of information.

| Field | Where it comes from | What to record |
|---|---|---|
| `name` | Course outline | The topic name |
| `marks` | Past papers | Add up the marks for that topic across all supplied papers. Use raw marks, not percentages. |
| `rating` | Simulated student | Choose a weakness rating for every topic. |
| `quiz_score` | Simulated student | Enter the latest percentage or omit the field. |
| `hours_override` | Simulated student | Enter the student's preferred hours for this topic or omit the field. |

**Worked example from TC001.** The [Operating Systems outline](TC001/files/os-outline.pdf) lists Paging. Question 2 of the [past paper](TC001/files/os-paper.pdf) asks about page tables and carries 20 marks. You decide that the student rates Paging 3 and scored 55% on a quiz.

```json
{"name": "Paging", "marks": 20, "rating": 3, "quiz_score": 55}
```

When scoring extraction, check whether the reader found **Paging and 20 marks**. The rating and quiz score come from the student.

**What if something is missing?**

- No past papers for the course → omit `marks` for all its topics, as in Database Systems.
- Papers exist but a topic never appears → enter `"marks": 0` for that topic.
- The exam time is unknown → omit `exam_time`. Never guess a time.
- A question covers multiple topics with no clear mark split → describe the ambiguity in `notes.md`. Keep it as a separate challenge case and exclude the disputed value from exact scoring.

### Step 4. Check the case before sharing it

- [ ] The folder name matches `case_id`. Every listed file opens.
- [ ] Both JSON files use the same planning date and course names.
- [ ] Dates use `YYYY-MM-DD` and times use 24-hour `HH:MM`. For ordinary cases, exams come after the planning date.
- [ ] Each course appears once. Each topic appears once within its course. Capitalization alone does not make a name unique.
- [ ] Every topic has a rating. Marks agree with the papers.
- [ ] Numbers have no quotation marks. There are no comments or trailing commas in the JSON.

## 5. Which cases should you prepare next?

Start with one ordinary case. Copy it and change one factor at a time. Update the answer key whenever the underlying facts change.

| Change | What to check |
|---|---|
| Remove all past papers and omit the marks | Topics within each course receive equal weight. |
| Leave one outline topic out of the paper | The topic still receives a positive weight. |
| Try a blank quiz, 0, 59.9 and 60 in separate cases | Only scores below 60 trigger a priority increase. |
| Replace a text datesheet with a scan of the same sheet | Compare extraction using the same answer key. |
| Set one day to 0 hours and another to 2.5 | The plan respects both limits. |
| Leave too few hours to cover everything | The planner reports what cannot fit. |
| Remove a required outline | Setup stops and explains what is missing. |

For a deliberately invalid case, describe the error and expected response in `notes.md`. If setup should stop immediately, you can skip verified.json. A student with too little study time still has a valid input case.

## 6. How to use the cases in the paper

| Research question | What to give the system | What to record |
|---|---|---|
| Did the reader understand the documents? | Only uploads and course tags. Keep the answer key hidden. | Save the raw extraction before corrections. Compare it with the document facts in verified.json. |
| Can the system produce a valid plan? | Give every configuration the same verified data and availability. Skip extraction for all of them. | Record coverage, missed deadlines and hours above capacity. |
| How well does the full workflow perform? | Start each configuration with the same documents and student inputs. Apply the same correction policy. | Record corrections and final plan quality separately. |

Keep the original inputs unchanged once testing starts. For each run, save the case ID, configuration, software version, model and settings, run number and actual output. Running TC001 five times is still one case with five runs.

**Run a case.** Put the complete case folder under `data/cases/` and refresh Evaluation. The app loads case.json and verified.json. In Setup, upload the source documents directly to test the student workflow.

**Decide before scoring.** Agree on the minimum topic weight, quiz adjustment, hour estimates, revision lengths, handling of ambiguous marks, success criteria and case count. Keep predicted scores and schedules out of the answer key. These experiments measure plan quality, not changes in exam performance.

**Later re-planning cases.** For now, describe events such as a missed session, an edited plan or a changed exam date in plain language. Keep them separate from the initial inputs. The [recorded re-planning example](../../examples/TC001-replan.json) shows the original schedule, changes and reviewed replacement.
