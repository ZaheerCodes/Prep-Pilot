"""Deterministic Priority Analyst. No file access, clock or model calls."""

from preppilot.models import RankedTopic, RankingRequest, VerifiedCourse

# Provisional design choices for the prototype.
MIN_SHARE_OF_EQUAL_WEIGHT = 0.10
LOW_QUIZ_MULTIPLIER = 1.20
HOURS_PER_RATING_POINT = 1.0


def topic_weights(course: VerifiedCourse) -> list[float]:
    """Reserve a minimum for underrepresented topics, preserving other ratios."""
    marks = [topic.marks for topic in course.topics]
    count = len(marks)
    if not any(marks):
        return [1 / count] * count

    floor = MIN_SHARE_OF_EQUAL_WEIGHT / count
    weights = [floor] * count
    remaining = [i for i, value in enumerate(marks) if value > 0]
    while remaining:
        budget = 1 - floor * (count - len(remaining))
        total = sum(marks[i] for i in remaining)
        shares = {i: budget * marks[i] / total for i in remaining}
        above_floor = [i for i in remaining if shares[i] >= floor]
        if len(above_floor) == len(remaining):
            for i in remaining:
                weights[i] = shares[i]
            break
        remaining = above_floor
    return weights


def rank_topics(request: RankingRequest) -> list[RankedTopic]:
    ranked = []
    for course in request.courses:
        days = (course.exam_date - request.as_of).days
        if days < 0:
            raise ValueError(f"{course.name} exam is before the planning date")

        for topic, weight in zip(course.topics, topic_weights(course), strict=True):
            low_quiz = topic.quiz_score is not None and topic.quiz_score < 60
            weakness = round(topic.rating * LOW_QUIZ_MULTIPLIER, 2) if low_quiz else topic.rating
            urgency_days = max(1, days)
            reason = f"{weight:.2%} weight, rating {topic.rating}"
            if low_quiz:
                reason += f", quiz below 60% (x{LOW_QUIZ_MULTIPLIER})"
            reason += f", divided by {urgency_days} day(s)"

            ranked.append(RankedTopic(
                course=course.name,
                topic=topic.name,
                weightage=weight,
                weakness=weakness,
                days_left=days,
                priority=weight * weakness / urgency_days,
                hours=topic.hours_override or topic.rating * HOURS_PER_RATING_POINT,
                reason=reason,
            ))
    return sorted(ranked, key=lambda item: item.priority, reverse=True)
