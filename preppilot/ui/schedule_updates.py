"""Describe saved changes against the inputs used by the active schedule."""
from preppilot.agents.progress import description


def schedule_changes(active_work, saved_work, missed):
    rows = []

    def compare(label, previous, current, display):
        if previous != current:
            rows.append((label, display(previous), display(current)))

    if active_work.datesheet != saved_work.datesheet:
        rows.append(("Datesheet file", "Attached" if active_work.datesheet else "None",
                     "Replaced" if active_work.datesheet and saved_work.datesheet else
                     "Attached" if saved_work.datesheet else "Cleared"))

    before_ids = active_work.resolved_task_ids() if saved_work.task_ids else None
    after_ids = saved_work.task_ids
    before = {before_ids.courses[course.name] if before_ids else course.name: course
              for course in active_work.course_entries}
    saved_exams = saved_work.exam_details
    for course in saved_work.course_entries:
        previous = before.pop(after_ids.courses[course.name] if after_ids else course.name, None)
        if previous is None:
            rows.append((course.name, "None", "Course added"))
            continue
        compare("Course name", previous.name, course.name, str)
        day, start = saved_exams.get(course.name, (None, None))
        compare(f"{course.name} exam date", previous.exam_date, day,
                lambda value: value.strftime("%d %b %Y") if value else "Cleared")
        compare(f"{course.name} exam time", previous.exam_time, start,
                lambda value: value.strftime("%H:%M") if value else "Unknown")
        for role, label in (("outline", "outline"), ("past_paper", "past papers")):
            original = tuple((source.name, source.text) for source in active_work.sources
                             if source.role == role and source.course == previous.name)
            current = tuple((source.name, source.text) for source in saved_work.sources
                            if source.role == role and source.course == course.name)
            if original != current:
                old_names = ", ".join(name for name, _ in original)
                new_names = ", ".join(name for name, _ in current)
                rows.append((f"{course.name} {label}", old_names or "None",
                             "Replaced" if new_names == old_names else new_names or "Removed"))
        previous_topics = {before_ids.topics[previous.name][topic.name] if before_ids else topic.name: topic
                           for topic in previous.topics}
        for topic in course.topics:
            key = after_ids.topics[course.name][topic.name] if after_ids else topic.name
            original = previous_topics.pop(key, None)
            label = f"{course.name} / {topic.name}"
            if original is None:
                rows.append((label, "None", "Topic added"))
                continue
            compare(f"{course.name} topic name", original.name, topic.name, str)
            compare(f"{label} marks", original.marks, topic.marks, str)
            compare(f"{label} weakness", original.rating, topic.rating, str)
            compare(f"{label} quiz", original.quiz_score, topic.quiz_score,
                    lambda value: f"{value:g}%" if value is not None else "Unrecorded")
            compare(f"{label} study estimate", original.hours_override, topic.hours_override,
                    lambda value: f"{value:g} h" if value is not None else "Automatic")
        for topic in previous_topics.values():
            rows.append((f"{course.name} / {topic.name}", "Topic", "Removed"))
    for course in before.values():
        rows.append((course.name, "Course", "Removed"))

    compare("Usual study hours", active_work.usual_hours, saved_work.usual_hours,
            lambda value: f"{value:g} h")
    for day in sorted(active_work.overrides.keys() | saved_work.overrides.keys()):
        compare(f"Study hours on {day:%d %b %Y}", active_work.overrides.get(day), saved_work.overrides.get(day),
                lambda value: f"{value:g} h" if value is not None else "Usual hours")
    for session in missed:
        rows.append((f"{session.day:%d %b %Y} / {description(active_work, session)}", "Scheduled", "Not studied"))
    return rows
