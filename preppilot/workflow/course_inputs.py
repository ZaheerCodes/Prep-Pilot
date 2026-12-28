"""Keep working courses separate from schedulable, verified inputs."""
from preppilot.agents.priority import rank_topics
from preppilot.models import RankingRequest


def save_course_entries(work, entries, **changes):
    entries = tuple(entries)
    update = changes | {"pending_courses": entries}
    if entries and all(course.exam_date and course.topics and
                       all(topic.rating is not None for topic in course.topics) for course in entries):
        verified = RankingRequest.model_validate({
            "as_of": work.verified.as_of,
            "courses": [course.model_dump() for course in entries],
        })
        update.update(verified=verified, ranking=tuple(rank_topics(verified)), pending_courses=None)
    return work.model_copy(update=update)
