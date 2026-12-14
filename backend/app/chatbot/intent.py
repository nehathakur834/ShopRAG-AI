"""Independent rule-based intent detection with confidence and entities.

This module has no dependency on FastAPI or the database, so it can be unit
tested in isolation (see backend/tests/test_intent.py).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.models.enums import Intent

ORDER_NUMBER_RE = re.compile(r"\bORD-\d{6}\b", re.IGNORECASE)
RETURN_NUMBER_RE = re.compile(r"\bRMA-\d{6}\b", re.IGNORECASE)
REFUND_NUMBER_RE = re.compile(r"\bRFD-\d{6}\b", re.IGNORECASE)
TICKET_NUMBER_RE = re.compile(r"\bTKT-\d{6}\b", re.IGNORECASE)

CATEGORIES = {
    "shoes": "Shoes",
    "footwear": "Shoes",
    "apparel": "Apparel",
    "clothing": "Apparel",
    "shirts": "Apparel",
    "shirt": "Apparel",
    "t-shirt": "Apparel",
    "t-shirts": "Apparel",
    "tshirt": "Apparel",
    "tshirts": "Apparel",
    "tee": "Apparel",
    "tees": "Apparel",
    "electronics": "Electronics",
    "gadgets": "Electronics",
    "home": "Home & Kitchen",
    "kitchen": "Home & Kitchen",
    "beauty": "Beauty",
    "cosmetics": "Beauty",
    "accessories": "Accessories",
}

COLORS = [
    "black",
    "white",
    "blue",
    "red",
    "green",
    "grey",
    "gray",
    "brown",
    "navy",
    "pink",
    "olive",
    "beige",
    "silver",
    "gold",
    "maroon",
    "teal",
]

STOPWORDS = {
    "a", "an", "the", "all", "is", "are", "was", "were", "do", "does", "did", "i", "my",
    "me", "you", "your", "it", "its", "of", "for", "to", "in", "on", "at", "and",
    "or", "with", "any", "some", "please", "show", "find", "search", "browse",
    "looking", "look", "want", "need", "would", "like", "can", "could", "have",
    "has", "get", "buy", "product", "products", "item", "items", "available",
    "availability", "stock", "price", "cost", "how", "much", "what", "which",
    "under", "below", "less", "than", "above", "over", "more", "between", "upto",
    "up", "max", "min", "rs", "inr", "rupees", "rupee", "₹", "there", "here",
    "that", "this", "these", "those", "size", "color", "colour", "is", "am",
    "cheap", "cheapest", "best", "good", "new", "tell", "about", "list", "all",
}


@dataclass
class Rule:
    intent: str
    priority: int
    regexes: list[str]
    keywords: list[str]
    order_related: bool = False


RULES: list[Rule] = [
    Rule(
        Intent.TODAY_DATE.value,
        110,
        [
            r"\b(today'?s? date|date today|current date)\b",
            r"\bwhat(?:'s| is)\s+(?:the\s+)?date\b",
            r"\bwhat date is it\b",
        ],
        ["today date", "today's date", "current date"],
    ),
    Rule(
        Intent.CREATE_SUPPORT_TICKET.value,
        100,
        [
            r"\b(human|real person|agent|representative|support team|support ticket|raise (a )?ticket|create (a )?ticket|file (a )?complaint|talk to (someone|a person)|escalate)\b",
        ],
        ["human", "agent", "ticket", "escalate", "representative"],
    ),
    Rule(
        Intent.CANCEL_ORDER.value,
        95,
        [r"\bcancel\b.*\b(order|it|purchase|item)\b", r"\bcancel (my|the) order\b"],
        ["cancel"],
        order_related=True,
    ),
    Rule(
        Intent.CANCELLATION_POLICY.value,
        93,
        [
            r"\bcancellation (policy|rules|terms|window|charges?)\b",
            r"\bwhat happens if i cancel\b",
            r"\bcan i cancel after (ordering|placing)\b",
            r"\bhow (do|can) i cancel\b.*\b(order|purchase)\b",
        ],
        ["cancellation policy", "cancellation charges"],
    ),
    Rule(
        Intent.RETURN_STATUS.value,
        92,
        [
            r"\b(return|rma)\s*(status|request|number|progress)\b",
            r"\bwhere is my return\b",
            r"\bRMA-\d{6}\b",
        ],
        ["return status", "rma"],
        order_related=True,
    ),
    Rule(
        Intent.REFUND_STATUS.value,
        86,
        [
            r"\brefund\b",
            r"\b(my|the)\s+refund\b",
            r"\brefund status\b",
            r"\bwhere is my refund\b",
            r"\bwhen (will|do|should) i (get|receive).*refund\b",
            r"\bRFD-\d{6}\b",
            r"\brefund (for|of) (order|ORD)\b",
            r"\bhave(n'?t| not) (received|got).*refund\b",
        ],
        ["refund status", "my refund", "refund reference"],
        order_related=True,
    ),
    Rule(
        Intent.RETURN_POLICY.value,
        88,
        [
            r"\breturns? policy\b",
            r"\breturns? window\b",
            r"\bcan i return\b",
            r"\bhow many days.*(return|exchange)\b",
            r"\b(return|exchange) (rules|terms|process)\b",
        ],
        ["return policy", "return window", "exchange policy"],
    ),
    Rule(
        Intent.REFUND_POLICY.value,
        87,
        [
            r"\brefund policy\b",
            r"\brefund process\b",
            r"\bhow (long|much).*refund\b",
            r"\brefund (rules|terms|timeline|eligibility)\b",
            r"\bcan i get a refund\b",
        ],
        ["refund policy", "refund timeline", "refund process"],
    ),
    Rule(
        Intent.RETURN_ELIGIBILITY.value,
        86,
        [
            r"\b(am i|is my|is this|is the) .{0,20}\beligib(le|ility)\b",
            r"\beligib(le|ility)\b.*\b(return|exchange)\b",
            r"\b(return|exchange)\b.*\beligib(le|ility)\b",
            r"\bcan i (still )?(return|exchange) (my|this) order\b",
            r"\bmy order (is )?eligible\b",
        ],
        ["eligible for return", "return eligibility", "exchange eligibility"],
        order_related=True,
    ),
    Rule(
        Intent.RETURN_REQUEST.value,
        84,
        [r"\b(return|exchange|send (it )?back)\b"],
        ["return", "exchange"],
        order_related=True,
    ),
    Rule(
        Intent.TRACK_SHIPMENT.value,
        80,
        [
            r"\btrack\b",
            r"\btracking\b",
            r"\bwhere('?s| is) (my|the|order) .{0,25}(order|shipment|package|parcel|delivery)\b",
            r"\bwhere('?s| is) order\b",
            r"\bwhere is it\b",
            r"\bwhere('?s| is) it\b",
            r"\bcarrier\b",
        ],
        ["track", "tracking", "package", "parcel"],
        order_related=True,
    ),
    Rule(
        Intent.DELIVERY_DELAY.value,
        79,
        [
            r"\b(delay|delayed|delaying)\b",
            r"\bwhy is (it|my order|my delivery|my package) (so )?late\b",
            r"\b(late|stuck|held up)\b.*\b(order|delivery|shipment|package|parcel)\b",
            r"\b(order|delivery|shipment|package|parcel)\b.*\b(late|stuck|delayed)\b",
            r"\bnot (yet )?(arrived|delivered|received)\b",
        ],
        ["delay", "delayed", "late", "stuck"],
        order_related=True,
    ),
    Rule(
        Intent.DELIVERY_ESTIMATE.value,
        78,
        [
            r"\bwhen (will|does|is|should).*(arrive|arriving|deliver|delivered|reach|come)\b",
            r"\beta\b",
            r"\bdelivery date\b",
            r"\bhow long.*(deliver|delivery|arrive)\b",
            r"\bwhen.*get (it|my order)\b",
        ],
        ["eta", "arrive", "arriving", "delivery date"],
        order_related=True,
    ),
    Rule(
        Intent.PAYMENT_STATUS.value,
        75,
        [
            r"\bpayment status\b",
            r"\bmy payment\b",
            r"\b(payment|paid|pay).*(status|success|successful|fail|failed|pending|done|received|through|duplicate|twice)\b",
            r"\b(did|has|have).*(payment|paid)\b",
            r"\b(cash on delivery|cod)\b",
            r"\bcharged twice\b",
            r"\bdouble charged\b",
        ],
        ["payment", "paid", "cod", "transaction", "invoice"],
        order_related=True,
    ),
    Rule(
        Intent.ORDER_STATUS.value,
        70,
        [
            r"\border status\b",
            r"\bstatus of (my|the) order\b",
            r"\bwhat('?s| is) (the )?status of\b",
            r"\bmy order\b",
            r"\bORD-\d{6}\b",
        ],
        ["order status", "order"],
        order_related=True,
    ),
    Rule(
        Intent.ORDER_DETAILS.value,
        71,
        [
            r"\border details\b",
            r"\bdetails? of (my|the) order\b",
            r"\bwhat (did|have) i order(ed)?\b",
            r"\b(items|products) in (my|the) order\b",
            r"\border summary\b",
        ],
        ["order details", "order summary"],
        order_related=True,
    ),
    Rule(
        Intent.ORDER_HISTORY.value,
        68,
        [
            r"\b(my|all my|recent|previous|past) orders\b",
            r"\border history\b",
            r"\blist.*orders\b",
            r"\bshow.*orders\b",
        ],
        ["order history", "my orders", "recent orders"],
        order_related=True,
    ),
    Rule(
        Intent.PRODUCT_AVAILABILITY.value,
        63,
        [
            r"\b(in stock|out of stock|in-stock|out-of-stock)\b",
            r"\bavailability\b",
            r"\bavailable in\b",
            r"\bdo you have\b",
        ],
        ["available", "stock", "availability"],
    ),
    Rule(
        Intent.SHIPPING_POLICY.value,
        62,
        [
            r"\bshipping policy\b",
            r"\b(shipping|delivery)\s+(policy|charges?|fees?|cost|costs|time|times|areas?)\b",
            r"\bhow much (is|are|does|for) (shipping|delivery)\b",
            r"\bdo you (deliver|ship)\b",
            r"\bfree shipping\b",
            r"\bdelivery (available|estimate policy)\b",
        ],
        ["shipping", "delivery charges", "free shipping", "deliver to"],
    ),
    Rule(
        Intent.PRODUCT_PRICE.value,
        60,
        [r"\b(price|cost) of\b", r"\bhow much (is|are|does)\b", r"\bprice\b", r"\bpriced?\b"],
        ["price", "cost"],
    ),
    Rule(
        Intent.PRODUCT_SEARCH.value,
        55,
        [
            r"\b(show|find|search|browse|looking for)\b",
            r"\b(?:i(?:'m| am) looking for|i need|i want)\b.{0,80}\b(?:something|product|item|shoes?|sneakers?|shirt|dress|headphones?|earbuds?|speaker|watch|bag|backpack|mug|lamp|serum|sunscreen)\b",
            r"\b(?:recommend|suggest)(?: me)?\b",
            r"\bproducts? (under|below|above|between|in)\b",
            r"\bunder\s*(₹|rs\.?|inr)?\s*\d",
            r"\b(cheap|cheapest|best).*(shoes|shirt|product|headphone|watch|bag)\b",
        ],
        ["products", "show me", "looking for", "recommend", "suggest"],
    ),
    Rule(
        Intent.WARRANTY_POLICY.value,
        48,
        [r"\bwarranty\b", r"\bguarantee\b", r"\bguaranteed\b"],
        ["warranty", "guarantee"],
    ),
    Rule(
        Intent.GENERAL_POLICY.value,
        45,
        [
            r"\bterms (and|&) conditions\b",
            r"\bterms of (service|use|sale)\b",
            r"\bprivacy policy\b",
            r"\b(general|store|shopping) policy\b",
            r"\b(faq|faqs|frequently asked questions)\b",
        ],
        ["terms", "privacy", "faq", "general policy"],
    ),
    Rule(
        Intent.GREETING.value,
        40,
        [r"^(hi|hello|hey|namaste|yo|good (morning|afternoon|evening))\b"],
        ["hello", "hi", "hey"],
    ),
]

COMPILED_RULES = [
    (rule, [re.compile(pattern, re.IGNORECASE) for pattern in rule.regexes])
    for rule in RULES
]

YES_WORDS = {"yes", "y", "yeah", "yep", "confirm", "confirmed", "sure", "ok", "okay"}
NO_WORDS = {"no", "n", "nope", "cancel", "stop", "don't", "dont"}


@dataclass
class IntentResult:
    intent: str
    confidence: float
    entities: dict = field(default_factory=dict)
    matched_rule: str | None = None


def _parse_amount(raw: str) -> int | None:
    cleaned = re.sub(r"[^\d.]", "", raw or "")
    if not cleaned:
        return None
    try:
        value = float(cleaned)
    except ValueError:
        return None
    if value <= 0 or value > 100_000_000:
        return None
    return int(round(value * 100))


def extract_entities(text: str) -> dict:
    lower = text.lower()
    entities: dict = {}

    order = ORDER_NUMBER_RE.search(text)
    if order:
        entities["order_number"] = order.group(0).upper()
    ret = RETURN_NUMBER_RE.search(text)
    if ret:
        entities["return_number"] = ret.group(0).upper()
    refund = REFUND_NUMBER_RE.search(text)
    if refund:
        entities["refund_number"] = refund.group(0).upper()
    ticket = TICKET_NUMBER_RE.search(text)
    if ticket:
        entities["ticket_number"] = ticket.group(0).upper()

    # Price filters
    price = r"(?:₹|rs\.?|inr)?\s*([\d][\d,]*(?:\.\d{1,2})?)"
    between = re.search(rf"\bbetween\s+{price}\s*(?:and|to|-)\s*{price}", lower)
    if between:
        low = _parse_amount(between.group(1))
        high = _parse_amount(between.group(2))
        if low and high:
            entities["min_price_minor"], entities["max_price_minor"] = low, high
    if "max_price_minor" not in entities:
        upper = re.search(
            rf"\b(?:under|below|less than|upto|up to|max(?:imum)?|within)\s+{price}", lower
        )
        if upper:
            amount = _parse_amount(upper.group(1))
            if amount:
                entities["max_price_minor"] = amount
        lower_bound = re.search(rf"\b(?:above|over|more than|min(?:imum)?)\s+{price}", lower)
        if lower_bound:
            amount = _parse_amount(lower_bound.group(1))
            if amount:
                entities["min_price_minor"] = amount

    for word, category in CATEGORIES.items():
        if re.search(rf"\b{re.escape(word)}\b", lower):
            entities["category"] = category
            break

    # Keep specific product types as hard retrieval constraints. Semantic
    # similarity alone can otherwise rank blue shoes for a blue T-shirt query.
    if re.search(r"\bt[\s-]*shirts?\b|\btees?\b", lower):
        entities["product_type"] = "tshirt"
    elif re.search(r"\bshirts?\b", lower):
        entities["product_type"] = "shirt"

    size = re.search(r"\bsize\s+(xs|s|m|l|xl|xxl|xxxl|\d{1,2}(?:\.\d)?)\b", lower)
    if not size:
        size = re.search(r"\b(XS|S|M|L|XL|XXL|XXXL)\b", text)
    if size:
        entities["size"] = size.group(1).upper()

    for color in COLORS:
        if re.search(rf"\b{color}\b", lower):
            entities["color"] = "grey" if color == "gray" else color
            break

    quoted = re.search(r"[\"“']([^\"”']{2,60})[\"”']", text)
    if quoted:
        entities["product_query"] = quoted.group(1).strip()
    else:
        words = [
            w
            for w in re.findall(r"[A-Za-z][A-Za-z0-9-]+", text)
            if w.lower() not in STOPWORDS and len(w) > 1
        ]
        if entities.get("category"):
            words = [w for w in words if w.lower() not in CATEGORIES]
        cleaned = " ".join(words)
        if cleaned and len(cleaned) <= 80:
            entities["product_query"] = cleaned

    return entities


def detect(text: str) -> IntentResult:
    cleaned = (text or "").strip()
    if not cleaned:
        return IntentResult(Intent.UNKNOWN.value, 0.0, {})

    lower = cleaned.lower()
    entities = extract_entities(cleaned)
    best: tuple[float, int, Rule] | None = None

    for rule, patterns in COMPILED_RULES:
        regex_hit = any(p.search(lower) for p in patterns)
        if regex_hit:
            score = 0.9
            # A bare single keyword is weaker evidence than a phrase match.
            if rule.intent == Intent.PRODUCT_SEARCH.value and len(cleaned.split()) <= 2:
                score = 0.7
        else:
            hits = sum(1 for k in rule.keywords if k in lower)
            score = 0.75 if hits >= 2 else (0.62 if hits == 1 else 0.0)
        if score <= 0:
            continue
        candidate = (score, rule.priority, rule)
        if best is None or candidate[:2] > best[:2]:
            best = candidate

    if best is None or best[0] < 0.5:
        # A message containing just an order number still implies a status query.
        if entities.get("order_number"):
            return IntentResult(Intent.ORDER_STATUS.value, 0.7, entities, "entity:order_number")
        return IntentResult(Intent.UNKNOWN.value, 0.2, entities)

    score, _priority, rule = best
    # Contextual boost: an order reference strengthens order-specific intents.
    if rule.order_related and entities.get("order_number"):
        score = min(0.97, score + 0.05)
    return IntentResult(rule.intent, round(score, 2), entities, rule.intent)


def is_yes(text: str) -> bool:
    words = re.findall(r"[a-z']+", (text or "").lower())
    return bool(words) and len(words) <= 3 and bool(set(words) & YES_WORDS)


def is_no(text: str) -> bool:
    words = re.findall(r"[a-z']+", (text or "").lower())
    return bool(words) and len(words) <= 3 and bool(set(words) & NO_WORDS)
