# PrepPilot v1 manual test checklist

Start at [the local app](http://127.0.0.1:8512). Record the case, steps, expected behaviour and actual result for each issue. For a model-related issue, keep the report and round number. Remove personal data before sharing screenshots.

## First pass without API calls

- [ ] Open **Setup** and click **Read my files** with empty inputs. Check for messages about the datesheet, course name, outline and hours.
- [ ] Choose **Open practice draft**. A saved practice plan should start today. Check that the review passed, then approve it. Calendar sync should be unavailable for this practice plan.
- [ ] In **Today**, mark a session **Studied**. Refresh and return to **Saved work**. The status should persist.
- [ ] Change the same session to **Not studied**. Look for the missed-work notice and the re-planning inputs. Stop before requesting a replacement if you want to stay offline.
- [ ] In **Try sample data**, change the Deadlocks rating to 5 and its quiz to 50. Confirm and rank. Deadlocks should move ahead of Transactions.
- [ ] Open **Recorded plans**. Compare the original TC001 with the extra-hour version. Inspect the missed-session example and its three review rounds.
- [ ] In **Evaluation**, inspect the recorded S01 pilot and download the CSV. Compare the four rows with the summaries. **Run tests** starts a new experiment and can call Gemini.

## Live pass with Gemini

- [ ] Upload the [TC001 documents](research/TC001/files/) or your own anonymized files. TC001 has a January 2027 datesheet. Use future exam dates for ordinary tests. The live app starts planning today, while the recorded comparison uses January 7, 2027.
- [ ] Add two courses, one with no papers. Set a day off and a fractional override. Verify the text preview, then request extraction.
- [ ] Change an exam date, add a topic, enter ratings and include a blank quiz, 0 and 60. Confirm, edit one hour estimate and verify the saved setup.
- [ ] Generate a plan. Check every topic's study hours, later revisions on two distinct days and one practice per course. Check daily limits and each course deadline.
- [ ] Request a change in the comment box. Check the replacement and review report before approval. A failing draft should have approval disabled.
- [ ] Mark work as completed or missed. Request a re-plan. Check that completed work stays in place. Try **Keep current**, then approve a replacement that passes review.
- [ ] Run a small live evaluation on one case. Compare the saved JSON with the exported CSV and reopen the result after refreshing.

## Optional Calendar check

Use a test Google account and an approved non-practice plan. Follow [Calendar setup](calendar.md). Preview event dates and topics before syncing. Sync twice and check for duplicates. After approving a changed plan, sync again and check that the affected upcoming dates changed while unrelated events stayed intact.
