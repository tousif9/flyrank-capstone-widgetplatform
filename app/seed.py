"""Demo data: two tenants (to show isolation), three widgets with fixed ids, two weeks of submissions.

Run: python -m app.seed   (safe to run again: it updates instead of duplicating)
The two API keys come from SEED_KEY_ALPHA / SEED_KEY_BETA and are printed at the end.
"""
import random
from datetime import datetime, timedelta, timezone

from app.config import get_settings
from app.db import close_pool, transaction
from app.migrate import migrate
from app.repositories import submissions as submissions_repo
from app.repositories import tenants as tenants_repo
from app.repositories import widgets as widgets_repo
from app.schemas import WidgetCreate
from app.security import hash_api_key
from app.services.geo import MOCK_PLACES

WIDGETS = {
    "alpha": [
        ("wgt_demo_signup", {"type": "signup", "title": "Get the weekly roast notes",
                             "description": "One short email every Friday. Unsubscribe any time.",
                             "button_text": "Subscribe",
                             "display": {"success_message": "You're in! Check your inbox on Friday."}}),
        ("wgt_demo_contact", {"type": "contact", "title": "Ask us anything",
                              "description": "Wholesale, events or a question about our beans.",
                              "button_text": "Contact us",
                              "display": {"mode": "popover", "theme_color": "#9a3412",
                                          "success_message": "Thanks! We reply within one working day."}}),
    ],
    "beta": [
        ("wgt_beta_waitlist", {"type": "cta", "title": "Join the Beta Ltd waitlist",
                               "button_text": "Request access"}),
    ],
}

NAMES = ["Aisha", "Ben", "Chen", "Dina", "Eli", "Farah", "Gabriel", "Hana", "Ivan", "Jia", "Karim", "Lina"]


def _data(widget_type: str, i: int, rng: random.Random) -> dict:
    name = NAMES[i % len(NAMES)]
    email = f"{name.lower()}{i}@example.com"
    if widget_type == "contact":
        return {"name": name, "email": email, "message": rng.choice(
            ["Do you do wholesale?", "Can I book a cupping session?", "Is the Sarawak Liberica back in stock?"])}
    if widget_type == "signup":
        return {"email": email, "name": name}
    return {"email": email}


def seed() -> dict[str, str]:
    s = get_settings()
    rng = random.Random(42)  # same demo data every run
    now = datetime.now(timezone.utc)
    keys = {"alpha": s.seed_key_alpha, "beta": s.seed_key_beta}
    with transaction() as conn:
        tenants = {
            "alpha": tenants_repo.upsert(conn, "Alpha Coffee Roasters", "owner@alpha.test", hash_api_key(keys["alpha"])),
            "beta": tenants_repo.upsert(conn, "Beta Ltd", "owner@beta.test", hash_api_key(keys["beta"])),
        }
        for tenant_key, widgets in WIDGETS.items():
            for widget_id, spec in widgets:
                w = WidgetCreate(**spec).model_dump()
                widgets_repo.upsert_fixed(conn, tenants[tenant_key]["id"], widget_id, w)
                count = 28 if tenant_key == "alpha" else 9
                for i in range(count):
                    created = now - timedelta(days=rng.randint(0, 13), hours=rng.randint(0, 23), minutes=rng.randint(0, 59))
                    place = None if rng.random() < 0.1 else rng.choice(MOCK_PLACES)  # some rows without geo, like real life
                    submissions_repo.insert_seed(conn, widget_id=widget_id, tenant_id=tenants[tenant_key]["id"],
                                                 data=_data(w["type"], i, rng), key=f"seed-{i:04d}", place=place,
                                                 created_at=created)
    return keys


if __name__ == "__main__":
    migrate()
    try:
        keys = seed()
    finally:
        close_pool()
    print("Seeded 2 tenants, 3 widgets, demo submissions.")
    print(f"  Alpha Coffee Roasters  API key: {keys['alpha']}  widgets: wgt_demo_signup, wgt_demo_contact")
    print(f"  Beta Ltd               API key: {keys['beta']}  widget:  wgt_beta_waitlist")
