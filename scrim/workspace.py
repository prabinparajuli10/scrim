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
