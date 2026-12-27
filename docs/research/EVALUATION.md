# PrepPilot evaluation guide

## Start here

Open **Evaluation**. The recorded S01 pilot is available offline. Each row is one configuration in one group. Select an attempt below the table to inspect the extraction, schedule, rule violations and judge explanation. Download the CSV for analysis and keep the JSON for auditing.

For a live comparison, choose cases, configurations and repeats, then click **Run tests**. Start with S01 and one repeat. A full batch can take time and use substantial Gemini quota. All completed attempts are saved to the local SQLite database as they finish. Keep the app open. A stopped batch can be incomplete, so check its row count before comparing results.

## Which cases are included?

[The starter set](../../examples/scenarios.json) uses the synthetic TC001 files. S01 adds one early hour. The original TC001 has insufficient time for all required early study. These 15 variations exercise the software. They share documents and are unsuitable as 15 independent examples of extraction accuracy.

| Group | Cases | Question |
|---|---|---|
| Standard | S01 to S05 | Can the system produce a valid schedule under ordinary conditions? |
| Boundary | TC001 and B02 to B05 | What happens when study days or hours are constrained? |
| Invalid | I01 to I05 | Do shared input checks reject invalid entries before any model call? |

For additional cases, follow [the input guide](INPUTS.md). Copy one complete folder per case to `data/cases/<case_id>/` and refresh the app. Include case.json, verified.json and the referenced files. Only use anonymized, approved test documents. Keep a frozen copy of each input folder alongside the results. Custom folders appear in a separate group.

Before the paper experiment, use independently prepared cases covering different courses, layouts and ambiguous or unavailable information. The five invalid cases test shared input validation. They provide no evidence about an LLM's hallucination resistance. For that research question include in-scope documents with missing or contradictory facts and manually check the responses. A human must determine the correct answer when a source is ambiguous.

## What changes between configurations?

| Setup | Model calls and feedback |
|---|---|
| A | One Gemini call returns both extracted facts and a schedule. |
| B | A Reader extracts facts, then a Scheduler produces one draft in input topic order. |
| C | B plus up to three total scheduling attempts with Reviewer feedback. |
| D | The full initial planning workflow adds Priority Analyst scoring and ordering before scheduling and review. |

All configurations use the same files, case date, availability and simulated student responses. They use a common time-estimation rule. The baseline receives the named student tasks and their hours with the source documents in one prompt. B to D see the documents first and join student responses by exact course and topic names. This makes topic recall easier for A. B and C use the same scheduler prompt as D with course-outline order substituted for priority order. No configuration receives the reference dates or marks as answers during generation.

The initial planning trial stops before approval. It does not measure progress tracking, re-planning or Calendar. Those require separate event sequences. The original Study Support feature was removed from the application scope. Do not claim results for it.

## How to interpret the numbers

- **Success** means the final schedule passes an independent code check against the verified reference. A and B get no feedback from this check. For invalid cases, success means the shared validator rejected the input. Keep these categories separate.
- **Extraction exact** compares course names, dates, local times, topic names and normalized marks. Unknown marks default to zero in the ranking model. A topic mismatch or unusable exam date needs human confirmation. No automatic correction is applied in this trial.
- **Violations** counts Reviewer issue messages, excluding spare-capacity hints. One underlying mistake can cause several messages. **Coverage** counts topics with exactly the required study hours.
- **Seconds** measures loading through model execution and any internal review. The final independent check, judge and database write are outside the timer. **Tokens** counts usage reported for planning and extraction. Missing usage is unavailable. Partial runs may report only some calls.
- **Judge / 5** is the mean grade from a separate Gemini call at temperature zero. **Pass %** is the percentage of graded attempts with a score of 4 or 5. **Hallucination %** is the share marked as containing invented facts. These are model judgments. Read the explanations and check a sample by hand. A separate call with the same model can share its biases.
- **Errors** counts execution failures. A failed call or missing confirmation cannot produce a successful plan. Missing scores are excluded from judge averages. No judge is called for invalid inputs or absent drafts. Report the graded count and inspect missing results before comparing models.

The configuration order is fixed for a given selection. Repeat the comparison in different orders to check time-of-day or quota effects. Repeats of one case are repeated measurements. Do not count them as new students. Save the commit, model, protocol version, input folders and batch export together.

## Fixed rules for this version

Each topic gets at least 10% of the equal share for its course. No usable marks means equal weights. A quiz below 60% multiplies weakness by 1.2. Estimated study hours equal the rating unless the student edits them. Rank by weight times weakness divided by days remaining, with a minimum divisor of one.

A valid plan covers the requested study hours, two 15-minute revisions on separate days after study and one hour of practice per course. Every session must occur before its own exam and fit daily and total capacity. No clock times are assigned. A feasible-looking total alone does not guarantee a feasible schedule.

These choices define the prototype experiment. Establish the final research protocol before collecting scored runs. This software evaluates plan quality and does not measure exam improvement.
