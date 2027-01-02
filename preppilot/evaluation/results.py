"""Persist each attempt as it finishes. Never merge separate experiment batches."""
from collections import defaultdict
from csv import DictWriter
from io import StringIO
import json
from statistics import mean
from uuid import uuid4

from preppilot.evaluation.experiment import evaluate
from preppilot.storage import Store


def run_batch(store: Store, selected, configs, repeats, judge, notify=lambda *args: None,
              run=evaluate):
    batches(store)
    batch = uuid4().hex
    jobs = [(case, config, trial) for trial in range(1, repeats + 1)
            for case in selected for config in configs]
    for index, (case, config, trial) in enumerate(jobs):
        notify(index, len(jobs), f"{case.name} / {config} / repeat {trial}")
        row = run(case, config, repeat=trial, judge=judge)
        row["batch"] = batch
        with store.connection() as db:
            db.execute("INSERT INTO evaluations(batch,payload) VALUES (?,?)",
                       (batch, json.dumps(row)))
    return batch


def batches(store: Store):
    with store.connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS evaluations (
            id INTEGER PRIMARY KEY, batch TEXT NOT NULL, payload TEXT NOT NULL,
            created TEXT DEFAULT CURRENT_TIMESTAMP)""")
        rows = db.execute("""SELECT batch, min(created), count(*) FROM evaluations
                           GROUP BY batch ORDER BY max(id) DESC""")
        return {b: f"{time} UTC / {n} attempts / {b[:6]}" for b, time, n in rows}


def load_batch(store: Store, batch):
    with store.connection() as db:
        rows = db.execute("SELECT payload FROM evaluations WHERE batch=? ORDER BY id", (batch,))
        return [json.loads(row[0]) for row in rows]


def summary(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["category"], row["config"]].append(row)
    output = []
    for (category, config), group in sorted(groups.items()):
        def average(field, factor=1):
            values = [r[field] for r in group if r.get(field) is not None]
            return round(mean(values) * factor, 2) if values else None

        graded = [r for r in group if r.get("score") is not None]
        output.append({
            "Group": category, "Setup": config, "Runs": len(group),
            "Errors": sum(r["status"] == "error" for r in group),
            "Success %": average("success", 100),
            "Violations": average("violations"), "Seconds": average("latency_ms", .001),
            "Tokens": average("tokens"), "Graded": len(graded), "Judge / 5": average("score"),
            "Pass %": round(mean(r["score"] >= 4 for r in graded)*100, 2) if graded else None,
            "Hallucination %": average("hallucination", 100),
        })
    return output


def export_csv(rows):
    fields = ("batch timestamp protocol case input_id category scenario config model repeat "
              "status success extraction_exact coverage violations quality_warnings latency_ms tokens calls rounds "
              "judge_model score hallucination judge_tokens judge_ms judge_error judge_reason error").split()
    output = StringIO(newline="")
    writer = DictWriter(output, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                         else v for k, v in row.items() if k in fields})
    return output.getvalue()
