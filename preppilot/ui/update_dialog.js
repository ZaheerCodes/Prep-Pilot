function updateDialog(data, busy = null, failure = "") {
  const {changes, blockers, clear} = data;
  const message = failure ? "Your current schedule is still active. Your changes are pending."
    : clear ? "Updating clears the schedule. Check-ins stay in Schedule History."
    : "Your current schedule stays active during review.";
  let body = changes.map(change => `<div class="change">
      <span class="task-icon ${change.icon}">${icon(change.icon)}</span>
      <div><strong>${esc(change.title)}</strong>
        <span>${change.before ? `${esc(change.before)}${icon("arrow")}<b>${esc(change.after)}</b>` : esc(change.after)}</span>
      </div>
    </div>`).join("");
  if (failure || blockers.length) {
    body = `<p class="warning" role="alert">${esc(failure || blockers.join(" "))}</p>` + body;
  }
  if (busy) {
    const message = busy === "discard" ? "Discarding changes…" : clear ? "Clearing schedule…" : "Updating and reviewing your schedule…";
    body = `<div class="busy" role="status">${icon("refresh")}${message}</div>`;
  }
  return `<dialog aria-labelledby="review-title">
    <div class="dialog-head mint">${landscape}
      <h2 id="review-title">Update Schedule</h2><p>${count(changes.length,"pending change")}</p>
      <button data-action="close" aria-label="Close dialog" autofocus ${busy ? "disabled" : ""}>${icon("missed")}</button>
    </div>
    <div class="change-list" tabindex="0">${body}</div>
    <footer><p>${message}</p><div>
      ${failure ? '<button class="btn" data-action="close">Keep changes</button>' :
        `<button class="btn" data-decision="discard" ${busy ? "disabled" : ""}
          title="Restore the active schedule's inputs and keep your check-ins">Discard changes</button>`}
      <button class="btn primary" data-decision="apply" ${busy || blockers.length ? "disabled" : ""}>
        ${icon("refresh")}${failure ? "Try again" : clear ? "Clear schedule" : "Update Schedule"}</button>
    </div></footer>
  </dialog>`;
}
