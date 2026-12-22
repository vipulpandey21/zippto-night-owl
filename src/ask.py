"""'Ask the data': turns a plain-English question into one SQL query on the clean orders.

No LLM and no API key. Every word must be understood: known phrases are crossed out as they are
used, and if any meaningful word is left over, the box says so instead of answering a different question.
"""
import re

METRICS = {  # name: (words that trigger it, SQL). First match wins, so specific names come first.
    "Net GMV (Rs)": (r"net (gmv|sales)", "sum(gmv) - sum(refund_gmv)"),
    "Repeat rate %": (r"repeat\w*", "100.0 * count(DISTINCT CASE WHEN cust_n >= 2 THEN customer_id END) / count(DISTINCT customer_id)"),
    "Refund rate %": (r"refund\w*", "100.0 * sum(refund_gmv) / sum(gmv)"),
    "On-time %": (r"on.?time|punctual\w*", "100.0 * avg((delivered_minutes <= promised_minutes)::INT)"),
    "Late %": (r"\blate\b", "100.0 * avg((delivered_minutes > promised_minutes)::INT)"),
    "Avg delivery minutes": (r"minutes|how fast|delivery (time|speed)|speed", "avg(delivered_minutes)"),
    "Night share %": (r"night share|share of night( orders)?|share of orders at night", "100.0 * avg(is_night::INT)"),
    "Orders per customer": (r"orders per (customer|user)", "count(*) / count(DISTINCT customer_id)"),
    "AOV (Rs)": (r"\baov\b|(average )?order value|average gmv|gmv per order|basket( size)?", "avg(gmv)"),
    "Total margin (Rs)": (r"total (contribution )?(margin|profit|loss)|(how much )?money (did|do|does|have) \w+ (lose|lost|make|made)|(loses?|makes?) the most money|most money", "sum(cm)"),
    "Margin per order (Rs)": (r"(contribution )?margin( per order)?|profit\w*|\bloss\w*|losing( money)?|\bcm\b", "sum(cm) / count(*)"),
    "GMV (Rs)": (r"\bgmv\b|sales|revenue", "sum(gmv)"),
    "Avg discount (Rs)": (r"discounts?", "avg(discount)"),
    "Customers": (r"(how many |number of )(customers|users|people)|^\W*(customers|users)", "count(DISTINCT customer_id)"),
    "Orders": (r"busiest|orders|order volume|demand", "count(*)"),
}
WORST_IS_HIGH = {"Refund rate %", "Late %", "Avg delivery minutes"}
BY = r"(by|per|each|which|every|across|worst|best|busiest|and|top \d+)"
DAYPART = "CASE WHEN is_night THEN 'Night' ELSE 'Day' END"
GROUPS = {  # label: (trigger, SQL column)
    "City": (BY + r" (city|cities)|cities", "city"),
    "Store": (BY + r" stores?", "store_id"),
    "Hour (IST)": (BY + r" hours?|hourly", "hour_ist"),
    "Week": (BY + r" weeks?\b(?! \d)|weekly|trend|over time", "week_no"),
    "Date": (r"(by|per|each|which|every) (date|day)\b|daily", "order_date"),
    "Group": (r"(by|per|each|which) (experiment )?group|(free delivery|control)( group)? (vs|versus|and|or) (free delivery|control)( group)?", "experiment_group"),
    "Day or night": (r"nights? (vs|versus|and|or|than|compared to) (the )?days?|days? (vs|versus|and|or|than|compared to) (the )?nights?", DAYPART),
}
CITIES = {"Bengaluru": r"bengaluru|bangalore|\bblr\b", "Mumbai": r"mumbai|bombay",
          "Gurugram": r"gurugram|gurgaon", "Hyderabad": r"hyderabad|\bhyd\b"}
MONTHS = {8: r"aug(ust)?", 9: r"sept?(ember)?", 10: r"oct(ober)?", 11: r"nov(ember)?"}
FILTERS = [  # (trigger, SQL condition, how it is read back to the user)
    (r"mornings?", "hour_ist BETWEEN 6 AND 11", "06:00-12:00"),
    (r"afternoons?", "hour_ist BETWEEN 12 AND 16", "12:00-17:00"),
    (r"evenings?", "hour_ist BETWEEN 17 AND 21", "17:00-22:00"),
    (r"weekends?", "isodow(order_date) >= 6", "Saturday and Sunday"),
    (r"weekdays?", "isodow(order_date) <= 5", "Monday to Friday"),
    (r"nights?|midnight", "is_night", "night"),
    (r"daytime|days?", "NOT is_night", "day"),
    (r"free.delivery( group| users)?", "experiment_group = 'free_delivery'", "free-delivery group"),
    (r"control( group| users)?", "experiment_group = 'control'", "control group"),
]
IGNORE = set("""a an the of in on at for to from with by per is are was were be do does did has have had we our us i me my it its
show tell give list get find what whats which who how many much number count total average avg mean rate percent percentage order orders
and or vs versus than compared compare during delivery deliveries delivered placed there please can you zippto customers customer
users user people when that made make makes money any group value ordered bought""".split())
EXAMPLES = ["Which city has the worst night margin?", "Night orders by week, free delivery vs control",
            "On-time % night vs day", "Total night margin by city", "Repeat rate at night in Mumbai",
            "Day AOV in October", "Top 3 stores by night GMV"]


def to_sql(question):
    """Return dict(sql, metric, read_as) or dict(unknown=[words]) when something is not understood."""
    q = " " + re.sub(r"[^a-z0-9\s-]", " ", question.lower()) + " "
    q = re.sub(r"\s+", " ", q)

    def take(pattern):
        """Cross the phrase out of the question. Returns the first match."""
        nonlocal q
        m = re.search(pattern, q)
        if m:
            q = re.sub(pattern, " ", q)
            q = re.sub(r"\s+", " ", q)
        return m

    limit = re.search(r"\btop (\d+)\b", q)
    best = re.search(r"\b(best|highest|most|top|largest|biggest|busiest)\b", q)
    worst = re.search(r"\b(worst|lowest|least|smallest|most negative|los(e|es|ing))\b", q)

    # 1. What to group by. 2. The metric. 3. Filters.
    metric = next((m for m, (words, _) in METRICS.items() if re.search(words, q)), None)
    if metric is None:
        return dict(unknown=[])
    groups = {label: col for label, (words, col) in GROUPS.items() if take(words)}
    take(METRICS[metric][0])
    take(r"\b(best|highest|most|top( \d+)?|largest|biggest|busiest|worst|lowest|least|smallest|negative|los(e|es|ing))\b")

    where, read = [], []
    cities = [c for c, words in CITIES.items() if take(words)]
    if cities:
        where.append("city IN (" + ", ".join(f"'{c}'" for c in cities) + ")")
        read.append(" and ".join(cities))
        if len(cities) > 1:
            groups.setdefault("City", "city")

    dated = False
    if take(r"(before|pre)[ -]?launch"):
        where.append("NOT since_launch"); read.append("before launch"); dated = True
    if take(r"(all|16|all 16) weeks|all time|whole period"):
        read.append("all 16 weeks"); dated = True
    take(r"since launch|after launch")
    weeks = take(r"\bweeks? (\d{1,2})( (to|-|and) (\d{1,2}))?\b")
    if weeks:
        lo, hi = int(weeks[1]), int(weeks[4] or weeks[1])
        where.append(f"week_no BETWEEN {lo} AND {hi}"); read.append(f"week {lo}" + (f" to {hi}" if hi != lo else "") + " of 16"); dated = True
    for number, name in MONTHS.items():
        day = take(rf"\b(\d{{1,2}})(st|nd|rd|th)? (of )?({name})\b|\b({name}) (\d{{1,2}})(st|nd|rd|th)?\b")
        if day:
            d = int(day[1] or re.search(r"\d+", day[0])[0])
            where.append(f"month(order_date) = {number} AND day(order_date) = {d}"); read.append(f"{d}/{number}/2026"); dated = True
        elif take(rf"\b({name})\b"):
            where.append(f"month(order_date) = {number}"); read.append(f"month {number} of 2026"); dated = True
    take(r"\b2026\b")
    for words, condition, label in FILTERS:
        if take(rf"\b({words})\b"):
            where.append(condition); read.append(label)
    if not dated:
        where.append("since_launch"); read.append("since launch")

    unknown = [w for w in re.findall(r"[a-z0-9]+", q) if w not in IGNORE]
    if unknown:
        return dict(unknown=unknown)

    select = "".join(f'{col} AS "{label}", ' for label, col in groups.items())
    # "Worst" means the highest refund rate but the lowest margin.
    ascending = bool(worst) != (metric in WORST_IS_HIGH) if (worst or best) else False
    axis = [g for g in ("Week", "Date", "Hour (IST)") if g in groups]
    if axis and not (best or worst):
        order = "ORDER BY " + ", ".join(f'"{g}"' for g in [*axis, *[g for g in groups if g not in axis]])
    else:
        order = f'ORDER BY "{metric}" {"ASC" if ascending else "DESC"}' if groups else ""
    if limit and groups:
        order += f" LIMIT {int(limit[1])}"
    # cust_n = how many of the SELECTED orders each customer placed (needed for repeat rate).
    # Counting inside each group keeps "repeat rate by city" consistent with question 8.
    part = ", ".join(["customer_id", *groups.values()])
    sql = (f'SELECT {select}round({METRICS[metric][1]}, 2) AS "{metric}", count(*) AS "Orders counted"\n'
           f"FROM (\n    SELECT *, count(*) OVER (PARTITION BY {part}) AS cust_n\n    FROM orders\n    WHERE {' AND '.join(where) or 'TRUE'}\n)\n"
           + ("GROUP BY ALL\n" if groups else "") + order).strip()
    read_as = " · ".join([metric, *read, *(["by " + ", ".join(g.lower() for g in groups)] if groups else [])])
    return dict(sql=sql, metric=metric, read_as=read_as)
