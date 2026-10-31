"""Rule-based expert system: facts, IF-THEN rules, forward + backward chaining, explanation traces.

Rule JSON:
  {"id": "r1", "name": "...", "source": "where in the policy this comes from",
   "if": [{"fact": "service_months", "op": ">=", "value": 6}, {"fact": "wfh_allowed", "op": "==", "value": true}],
   "then": {"fact": "wfh_eligible", "value": true}}
Ops: == != >= <= > < exists missing.  No rules or thresholds are built in: they come from the user's policy.
"""
UNKNOWN = object()
OPS = {"==", "!=", ">=", "<=", ">", "<", "exists", "missing"}


def validate_rule(rule):
    for k in ("id", "if", "then"):
        if k not in rule:
            raise ValueError(f"Rule missing '{k}'.")
    if not isinstance(rule["if"], list) or not rule["if"]:
        raise ValueError("Rule 'if' must be a non-empty list of conditions.")
    for c in rule["if"]:
        if "fact" not in c or c.get("op", "==") not in OPS:
            raise ValueError(f"Bad condition: {c}")
    if "fact" not in rule["then"] or "value" not in rule["then"]:
        raise ValueError("Rule 'then' needs 'fact' and 'value'.")
    return rule


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def eval_cond(cond, facts):
    """Returns True / False / UNKNOWN."""
    key, op = cond["fact"], cond.get("op", "==")
    present = key in facts
    if op == "exists":
        return True if present else UNKNOWN
    if op == "missing":
        return False if present else UNKNOWN
    if not present:
        return UNKNOWN
    a, b = facts[key], cond.get("value")
    if op == "==":
        return a == b
    if op == "!=":
        return a != b
    if _num(a) and _num(b):
        return {">=": a >= b, "<=": a <= b, ">": a > b, "<": a < b}[op]
    return False


def describe(cond):
    op = cond.get("op", "==")
    return f"{cond['fact']} {op}" + ("" if op in ("exists", "missing") else f" {cond.get('value')!r}")


def forward_chain(known, rules):
    facts = dict(known)
    derived, trace, fired = {}, [], set()
    rules = [r for r in rules if r.get("enabled", True)]
    changed = True
    while changed:
        changed = False
        for r in rules:
            if r["id"] in fired:
                continue
            res = [eval_cond(c, facts) for c in r["if"]]
            if all(x is True for x in res):
                t = r["then"]
                fired.add(r["id"])
                if t["fact"] in facts and facts[t["fact"]] != t["value"]:
                    trace.append({"rule": r["id"], "name": r.get("name"), "source": r.get("source"),
                                  "result": "conflict", "note": f"{t['fact']} already {facts[t['fact']]!r}"})
                    continue
                if t["fact"] not in facts:
                    facts[t["fact"]] = t["value"]
                    derived[t["fact"]] = t["value"]
                    changed = True
                trace.append({"rule": r["id"], "name": r.get("name"), "source": r.get("source"), "result": "fired",
                              "because": [{"cond": describe(c), "value": facts.get(c["fact"])} for c in r["if"]],
                              "concluded": {t["fact"]: t["value"]}})
    unresolved, blocked = [], []
    for r in rules:
        if r["id"] in fired:
            continue
        res = [eval_cond(c, facts) for c in r["if"]]
        if any(x is False for x in res):
            blocked.append({"rule": r["id"], "name": r.get("name"),
                            "failed": [describe(c) for c, x in zip(r["if"], res) if x is False]})
        else:
            unresolved.append({"rule": r["id"], "name": r.get("name"),
                               "missing_facts": sorted({c["fact"] for c, x in zip(r["if"], res) if x is UNKNOWN})})
    return {"known_facts": dict(known), "inferred_facts": derived, "trace": trace,
            "unresolved_rules": unresolved, "blocked_rules": blocked,
            "missing_information": sorted({m for u in unresolved for m in u["missing_facts"]})}


def backward_chain(goal, known, rules, _stack=None):
    """Prove goal={'fact':..,'value':..}. Returns status proved|disproved|unknown with a nested trace."""
    stack = _stack or frozenset()
    key, want = goal["fact"], goal["value"]
    if key in known:
        ok = known[key] == want
        return {"goal": goal, "status": "proved" if ok else "disproved", "via": "known fact",
                "detail": f"{key} = {known[key]!r}", "missing": []}
    if key in stack:
        return {"goal": goal, "status": "unknown", "via": "cycle", "detail": "circular dependency", "missing": []}
    cands = [r for r in rules if r.get("enabled", True) and r["then"]["fact"] == key and r["then"]["value"] == want]
    if not cands:
        return {"goal": goal, "status": "unknown", "via": "no rule", "detail": f"No rule concludes {key}={want!r} and "
                f"{key} is not a known fact.", "missing": [key]}
    attempts, missing, any_unknown = [], set(), False
    for r in cands:
        subs = []
        status = "proved"
        for c in r["if"]:
            if c.get("op", "==") == "==":
                s = backward_chain({"fact": c["fact"], "value": c.get("value")}, known, rules, stack | {key})
            else:
                v = eval_cond(c, known)
                if v is UNKNOWN:
                    inner = [x for x in rules if x["then"]["fact"] == c["fact"]]
                    s = {"goal": c, "status": "unknown", "via": "needs value", "detail": describe(c),
                         "missing": [c["fact"]]}
                    if inner:  # derive via forward result if possible
                        fc = forward_chain(known, rules)
                        v = eval_cond(c, {**known, **fc["inferred_facts"]})
                        if v is not UNKNOWN:
                            s = {"goal": c, "status": "proved" if v else "disproved", "via": "derived",
                                 "detail": describe(c), "missing": []}
                else:
                    s = {"goal": c, "status": "proved" if v else "disproved", "via": "known fact",
                         "detail": f"{describe(c)} (actual {known.get(c['fact'])!r})", "missing": []}
            subs.append(s)
            missing.update(s["missing"])
            if s["status"] == "disproved":
                status = "disproved"
                break
            if s["status"] == "unknown":
                status = "unknown" if status != "disproved" else status
        attempts.append({"rule": r["id"], "name": r.get("name"), "source": r.get("source"), "status": status,
                         "conditions": subs})
        if status == "proved":
            return {"goal": goal, "status": "proved", "via": "rule", "attempts": attempts, "missing": []}
        if status == "unknown":
            any_unknown = True
    return {"goal": goal, "status": "unknown" if any_unknown else "disproved", "via": "rules",
            "attempts": attempts, "missing": sorted(missing)}
