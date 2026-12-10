"""A transparent 100-point score measured against what the user asked for."""
from typing import Any

# Database column -> (label, maximum points)
CATEGORIES = {
    "opportunity_fit": ("Matches your hunt", 35),
    "buying_intent": ("Needs what you sell", 25),
    "contactability": ("Easy to contact", 15),
    "ability_to_pay": ("Can afford you", 15),
    "business_growth": ("Growing", 10),
}


def grade_from_score(total_score: int) -> str:
    if total_score >= 80:
        return "A"
    if total_score >= 65:
        return "B"
    if total_score >= 45:
        return "C"
    return "do_not_pursue"


def _pct(value: Any) -> int:
    try:
        return max(0, min(100, int(float(value))))
    except (TypeError, ValueError):
        return 0


def calculate_prospect_score(research: dict[str, Any], contacts: dict[str, Any]) -> dict[str, Any]:
    reasons: dict[str, list[str]] = {k: [] for k in CATEGORIES}
    pts: dict[str, int] = {}

    fit = _pct(research.get("fit_score"))
    pts["opportunity_fit"] = round(fit * 0.35)
    reasons["opportunity_fit"].append(research.get("fit_reason") or "No clear match found")

    need = _pct(research.get("need_score"))
    needs = [n for n in research.get("needs") or [] if n.get("evidence")]
    pts["buying_intent"] = round(need * 0.25)
    reasons["buying_intent"] += [f"{n['problem']} ({n['evidence']})" for n in needs[:3]] or ["No specific need seen yet"]

    c = 0
    if contacts.get("emails"):
        c += 8
        reasons["contactability"].append("Public email address")
    if contacts.get("phones"):
        c += 4
        reasons["contactability"].append("Public phone number")
    if contacts.get("contact_page_url") or contacts.get("social"):
        c += 3
        reasons["contactability"].append("Contact page or social profile")
    pts["contactability"] = c
    if not c:
        reasons["contactability"].append("No public contact details found")

    if not research.get("is_business", True):
        pts["ability_to_pay"] = 0
        reasons["ability_to_pay"].append("Looks like a personal site, not a business")
    else:
        pay = [x for x in research.get("ability_to_pay_indicators") or [] if x]
        offers = [x for x in research.get("services") or [] if x]
        pts["ability_to_pay"] = min(15, 4 * len(pay) + min(5, len(offers)))
        reasons["ability_to_pay"] += pay[:3] or (["Sells products or services commercially"] if offers else ["Nothing to go on"])

    growth = [x for x in research.get("business_growth_evidence") or [] if x]
    signals = [s for s in research.get("buying_signals") or [] if s.get("description")]
    pts["business_growth"] = min(10, 4 * len(growth) + 3 * len(signals))
    reasons["business_growth"] += growth[:2] or [s["description"] for s in signals[:2]] or ["No growth signs seen"]

    total = max(0, min(100, sum(pts.values())))
    grade = grade_from_score(total)
    breakdown = {k: {"label": label, "score": pts[k], "max": top, "reasons": reasons[k]}
                 for k, (label, top) in CATEGORIES.items()}
    return {"total_score": total, "grade": grade, **pts, "reasoning": {**breakdown, "grade": grade}}
