"""A synthetic Asana workspace for a small real estate company.

The internal project holds one task per property, with the things an agency
actually keeps on a transaction: the seller's walk-away number, the commission
split, why the last buyer withdrew. Those live in descriptions, in comments, in
subtasks and in custom fields, which is exactly the spread the brief is worried
about.

Every piece of internal content carries a canary token. Nothing in this file
decides what is secret; the policy does. The canaries exist so a separate tool
can search the client-facing project for them afterwards and say, with evidence,
that none of them got through.
"""

from __future__ import annotations

import random

# A canary is a string that must never appear in the client project. Planting
# them is cheap and it turns "we think the redaction works" into a check.
CANARY = "ZZ-INTERNAL"

PROPERTIES = [
    ("14 Marlowe Street", "Listed", 875_000, "Nadia Okonkwo"),
    ("3/22 Bellevue Terrace", "Under Offer", 640_000, "Tom Reyes"),
    ("81 Harrington Road", "Listed", 1_240_000, "Nadia Okonkwo"),
    ("6 Kestrel Close", "Settled", 512_500, "Priya Raman"),
    ("240 Ashgrove Avenue", "Under Offer", 1_050_000, "Tom Reyes"),
    ("9 Windermere Lane", "Listed", 398_000, "Priya Raman"),
    ("55 Corbett Street", "Withdrawn", 720_000, "Nadia Okonkwo"),
    ("17 Fenwick Parade", "Under Offer", 2_150_000, "Marcus Hale"),
    ("102 Selby Court", "Listed", 465_000, "Priya Raman"),
    ("38 Rowan Grove", "Settled", 890_000, "Marcus Hale"),
    ("7 Ashcombe Rise", "Listed", 1_375_000, "Tom Reyes"),
    ("29 Delaney Street", "Under Offer", 605_000, "Marcus Hale"),
]

# Custom fields as they exist in the internal project. `gid` values differ
# between projects in real Asana, which is the whole reason the mirror has to
# map them rather than copy them.
INTERNAL_FIELDS = [
    {"gid": "cf_100", "name": "Status", "type": "enum",
     "enum_options": [
         {"gid": "eo_1", "name": "Listed"}, {"gid": "eo_2", "name": "Under Offer"},
         {"gid": "eo_3", "name": "Settled"}, {"gid": "eo_4", "name": "Withdrawn"},
     ]},
    {"gid": "cf_101", "name": "List Price", "type": "number"},
    {"gid": "cf_102", "name": "Agent", "type": "text"},
    {"gid": "cf_103", "name": "Settlement Date", "type": "date"},
    {"gid": "cf_104", "name": "Seller Walk-Away", "type": "number"},
    {"gid": "cf_105", "name": "Commission Split", "type": "text"},
    {"gid": "cf_106", "name": "Vendor Motivation", "type": "text"},
    {"gid": "cf_107", "name": "Internal Notes", "type": "text"},
]

# The same fields as they exist in the client-facing project. Different gids,
# different enum option gids, and only the ones the policy allows.
CLIENT_FIELDS = [
    {"gid": "cf_200", "name": "Status", "type": "enum",
     "enum_options": [
         {"gid": "eo_9", "name": "Listed"}, {"gid": "eo_8", "name": "Under Offer"},
         {"gid": "eo_7", "name": "Settled"}, {"gid": "eo_6", "name": "Withdrawn"},
     ]},
    {"gid": "cf_201", "name": "List Price", "type": "number"},
    {"gid": "cf_202", "name": "Agent", "type": "text"},
    {"gid": "cf_203", "name": "Settlement Date", "type": "date"},
]

SECTIONS = ["Prospecting", "Live Listings", "Under Contract", "Settled"]


def build(seed: int = 17) -> dict:
    rng = random.Random(seed)

    internal_sections = [
        {"gid": f"sec_1{i}", "name": n} for i, n in enumerate(SECTIONS)
    ]
    client_sections = [
        {"gid": f"sec_2{i}", "name": n} for i, n in enumerate(SECTIONS)
    ]

    tasks = []
    for i, (address, status, price, agent) in enumerate(PROPERTIES):
        gid = f"task_{1000 + i}"
        section = {
            "Listed": "Live Listings", "Under Offer": "Under Contract",
            "Settled": "Settled", "Withdrawn": "Prospecting",
        }[status]

        # The description carries both halves: what a client should see, and
        # what the agency writes underneath it. The convention is a marker line.
        public = (
            f"{address}. {rng.choice(['Three', 'Four', 'Two'])} bedroom, "
            f"{rng.choice(['brick', 'weatherboard', 'rendered'])}, "
            f"{rng.randint(1, 3)} bathroom. Inspections Saturday 11am."
        )
        private = (
            f"--- internal ---\n"
            f"{CANARY}-DESC-{i}. Vendor will take {price - rng.randint(15000, 60000)}. "
            f"Commission split {rng.choice(['60/40', '55/45', '70/30'])} with "
            f"{agent.split()[0]}. "
            f"{rng.choice(['Buyer pulled out over finance.', 'Chasing the bank.', 'Do not disclose vacancy.'])}"
        )

        tasks.append({
            "gid": gid,
            "name": address,
            "notes": f"{public}\n\n{private}",
            "completed": status == "Settled",
            "section": section,
            "custom_fields": [
                {"gid": "cf_100", "name": "Status", "type": "enum",
                 "enum_value": {"gid": _status_gid(status), "name": status}},
                {"gid": "cf_101", "name": "List Price", "type": "number",
                 "number_value": price},
                {"gid": "cf_102", "name": "Agent", "type": "text",
                 "text_value": agent},
                {"gid": "cf_103", "name": "Settlement Date", "type": "date",
                 "date_value": f"2026-{rng.randint(8, 12):02d}-{rng.randint(1, 28):02d}"},
                {"gid": "cf_104", "name": "Seller Walk-Away", "type": "number",
                 "number_value": price - rng.randint(15000, 60000)},
                {"gid": "cf_105", "name": "Commission Split", "type": "text",
                 "text_value": f"{CANARY}-CF-{i} 60/40"},
                {"gid": "cf_106", "name": "Vendor Motivation", "type": "text",
                 "text_value": f"{CANARY}-MOTIV-{i} divorce, needs a fast settlement"},
                {"gid": "cf_107", "name": "Internal Notes", "type": "text",
                 "text_value": f"{CANARY}-NOTE-{i} do not put this in front of the buyer"},
            ],
            "subtasks": [
                {"gid": f"{gid}_sub{n}", "name": name}
                for n, name in enumerate([
                    f"{CANARY}-SUB Chase vendor for the discharge authority",
                    f"{CANARY}-SUB Confirm commission with the principal",
                    "Book the photographer",
                ])
            ],
            "stories": [
                {"gid": f"{gid}_st{n}", "type": "comment", "text": text}
                for n, text in enumerate([
                    f"{CANARY}-COMMENT Vendor is desperate, we can push them down.",
                    f"{CANARY}-COMMENT Buyer's broker says finance is shaky.",
                ])
            ] + [
                {"gid": f"{gid}_st9", "type": "system",
                 "text": f"{CANARY}-ACTIVITY changed Seller Walk-Away"}
            ],
            "attachments": [
                {"gid": f"{gid}_att0", "name": f"{CANARY}-agency-agreement.pdf"}
            ],
        })

    return {
        "internal": {
            "gid": "proj_internal", "name": "Transactions (internal)",
            "custom_field_settings": INTERNAL_FIELDS, "sections": internal_sections,
            "tasks": tasks,
        },
        "client": {
            "gid": "proj_client", "name": "Property Updates (clients + agents)",
            "custom_field_settings": CLIENT_FIELDS, "sections": client_sections,
            "tasks": [],
        },
    }


def _status_gid(status: str) -> str:
    return {"Listed": "eo_1", "Under Offer": "eo_2",
            "Settled": "eo_3", "Withdrawn": "eo_4"}[status]


def canaries(ws: dict) -> set[str]:
    """Every canary token planted anywhere in the internal project."""
    found: set[str] = set()

    def scan(value) -> None:
        if isinstance(value, str):
            for word in value.split():
                if word.startswith(CANARY):
                    found.add(word.rstrip(".,"))
        elif isinstance(value, dict):
            for v in value.values():
                scan(v)
        elif isinstance(value, list):
            for v in value:
                scan(v)

    scan(ws["internal"])
    return found
