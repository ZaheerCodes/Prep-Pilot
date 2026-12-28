# PrepPilot v1 manual test checklist

Start at [the local app](http://127.0.0.1:8512). Record the case, steps, expected behaviour and actual result for each issue. For a model-related issue, keep the report and round number. Remove personal data before sharing screenshots.

## First pass without API calls

- [ ] Open the empty agenda in **Schedule**. Follow the link to **Datesheet** and confirm extraction is disabled until the required sources are ready.
- [ ] In **Practice**, choose **Open practice plan**. Check that the review passed, then approve the plan. Calendar sync should be unavailable for the practice workspace.
- [ ] Select a session in **Schedule** and mark it **Studied**. Switch to **All dates**, then back to **Today**. Check that the selection and status persist.
- [ ] Change the same session to **Not studied**. Look for the missed-work notice and **Generate replacement**. Stop before generating if you want to stay offline.
- [ ] In **Practice**, compare the original TC001 with the extra-hour version. Inspect the missed-session example and its review rounds. Open **Topics** and check that the recorded workspace is read-only.
- [ ] In **Evaluation**, inspect the recorded S01 pilot and export the CSV. Compare the four rows with the summary. Running a new batch can call Gemini.

## Live pass with Gemini

- [ ] Upload the [TC001 documents](research/TC001/files/) or your own anonymized files. TC001 has a January 2027 datesheet. Use future exam dates for ordinary tests. The live app starts planning today, while the recorded comparison uses January 7, 2027.
- [ ] Add two courses in **Materials & hours**, one with no papers. Set a day off and a fractional override. Verify the text preview, save availability, then request extraction in **Datesheet**.
- [ ] Change and save an exam date in **Datesheet**. Add a topic, enter ratings and include a blank quiz, 0 and 60 in **Topics**. Change one study estimate and save.
- [ ] Generate a plan. Check every topic's study hours, later revisions on two distinct days and one practice per course. Check daily limits and each course deadline.
- [ ] Request a change in the comment box. Check the replacement and review report before approval. A failing draft should have approval disabled.
- [ ] Mark work as completed or missed. Request a re-plan. Check that completed work stays in place. Try **Keep current**, then approve a replacement that passes review.
- [ ] Run a small live evaluation on one case. Compare the saved JSON with the exported CSV and reopen the result after refreshing.

## Optional Calendar check

Use a test Google account and an approved non-practice plan. Follow [Calendar setup](calendar.md). Preview event dates and topics before syncing. Sync twice and check for duplicates. After approving a changed plan, sync again and check that the affected upcoming dates changed while unrelated events stayed intact.
