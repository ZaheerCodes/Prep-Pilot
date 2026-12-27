"""Run the ranking step with student-verified JSON input."""

import argparse
import json
from pathlib import Path

from preppilot.agents.priority import rank_topics
from preppilot.models import RankingRequest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Verified course data in JSON format")
    args = parser.parse_args()
    try:
        request = RankingRequest.model_validate_json(args.input.read_bytes())
        results = rank_topics(request)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    # Round only for display, after sorting at full precision.
    rows = [item.model_dump() for item in results]
    for row in rows:
        for field in ("weightage", "priority"):
            row[field] = round(row[field], 10)
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
