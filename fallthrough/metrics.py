METRICS = (
    ("requests_total", "Attempts by model and status", 2),
    ("input_tokens_total", "Input tokens", 3),
    ("output_tokens_total", "Output tokens", 4),
    ("cost_usd_total", "Estimated spend in USD", 5),
    ("seconds_total", "Time spent waiting for providers", 6),
)


def label(value):
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def render(ledger):
    rows = ledger.totals()
    lines = []
    for name, description, column in METRICS:
        lines.append(f"# HELP fallthrough_{name} {description}")
        lines.append(f"# TYPE fallthrough_{name} counter")
        for row in rows:
            lines.append(f'fallthrough_{name}{{model="{label(row[0])}",status="{label(row[1])}"}} {row[column]}')
    lines.append("# HELP fallthrough_spent_today_usd Estimated spend since midnight UTC")
    lines.append("# TYPE fallthrough_spent_today_usd gauge")
    lines.append(f"fallthrough_spent_today_usd {ledger.spent_today()}")
    return "\n".join(lines) + "\n"
