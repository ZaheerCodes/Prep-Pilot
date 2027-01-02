# PrepPilot v1 manual test checklist

Start at [the local app](http://127.0.0.1:8512). Record the case, steps, expected behaviour and actual result for each issue. For a model-related issue, keep the report and round number. Remove personal data before sharing screenshots.

## First pass without API calls

- [ ] Check the fixed sidebar width, top-left logo, full-width icon buttons and bottom **Tools** group. Tab through all eight buttons and check that each destination highlights its button.
- [ ] Open the empty Agenda in **Schedule** and check the setup guidance. Open **Courses** and **Datesheet** and check their illustrated empty states.
- [ ] In **Practice**, choose **Open practice schedule**. The reviewed sample should open as the active schedule.
- [ ] Select a session in **Schedule** and mark it **Studied**. Switch to **All days**, then back to **Today**. Check that the selection and status persist.
- [ ] Mark the same session **Not studied**. Check the **Update Schedule** count and open the dialog. Discard the changes and check that the badge clears while the check-in remains recorded.
- [ ] In **Practice**, compare the original TC001 with the extra-hour version. Inspect the missed-session example and its review rounds. Open **Topics Priority** under **Tools** and check that its table is read-only.
- [ ] In **Evaluation**, inspect the recorded S01 pilot and export the CSV. Compare the four rows with the summary. Running a new batch can call Gemini.

## Live pass with Gemini

- [ ] Upload the [TC001 documents](research/TC001/files/) or your own anonymized files. TC001 has a January 2027 datesheet. Use future exam dates for ordinary tests. The live app starts planning today, while the recorded comparison uses January 7, 2027.
- [ ] Add two cards in **Courses** from their outlines, one with no papers. Rename a topic in the card table. Confirm an abbreviated datesheet entry in **Datesheet**. Save usual hours and a day off in **Study Hours**.
- [ ] Preview the datesheet and check that the dialog displays the filename and read status. Upload an unreadable replacement and check for a red preview button. A valid replacement or exam edit should show up in **Update Schedule** once a schedule is active.
- [ ] Use the trash button in **Datesheet**. Check that the file and exam details clear, the illustrated empty state replaces the table, and the Agenda has no active schedule. Select a new datesheet and verify that complete dates can create a fresh schedule.
- [ ] Edit an exam date in **Datesheet** and confirm it saves without a separate action. Enter ratings and include a blank quiz, 0 and 60 in **Courses**. Change one study estimate during setup.
- [ ] After finishing setup, check that scheduling starts automatically. Verify every topic's study hours, revisions on two distinct days, practice per course, daily limits and exam deadlines.
- [ ] Mark work as completed or missed and rename a course or topic. Open **Update Schedule** and check the count and before-and-after values. Apply the changes and verify completed sessions carry over. Delete a course and verify that its old check-ins are available in **Schedule History** after applying the update.
- [ ] Try an infeasible update. Check that the failure dialog shows the pending edits and offers **Keep changes** and **Try again**. Choose **Keep changes**, refresh, and verify the active schedule, pending edits, and missed sessions are unchanged. Correct the problem and retry. Confirm the changes clear only after the replacement is active. Check **Schedule History** under **Tools**.
- [ ] Run a small live evaluation on one case. Compare the saved JSON with the exported CSV and reopen the result after refreshing.

## Optional Calendar check

Use a test Google account and an approved non-practice plan. Follow [Calendar setup](calendar.md). Preview event dates and topics before syncing. Sync twice and check for duplicates. After approving a changed plan, sync again and check that the affected upcoming dates changed while unrelated events stayed intact.
