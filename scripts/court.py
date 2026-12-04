#!/usr/bin/env python3
"""Strava Court. The script does the analysis and the charts. Claude writes one line per finding.

    python court.py hr activities.json                         # lists the activities still missing heart rate and how to fetch it
    python court.py hr activities.json hr.txt                  # saves heart rate from the fetched streams into activities.json
    python court.py profile activities.json --name George      # lays the whole year out for you to read
    python court.py card --label .. --title .. --stats "a|b" --chart NAME --fact ".."    # add a card you chose (add --nice for the nice version)
    python court.py start                                      # locks the cards and shows the first one to write
    python court.py write "the line"                           # checks the line; when it is saved, shows the next card
    python court.py render court.html                          # builds the page once every card has a line

activities.json is a list of activities, or {"activities": [...]}, for this year and (if available) last year.
Keys accepted for each activity (first match wins):
    id                                             Strava activity id (needed to add heart rate)
    name | title
    type | sport_type                              e.g. Run, Ride, Walk, WeightTraining, Workout
    start_local | start | start_date_local         ISO local time, e.g. 2026-05-25T07:02:11
    distance_m | distance                          metres
    moving_time_s | moving_s | moving_time         seconds
    elapsed_time_s | elapsed_s | elapsed_time      seconds
    avg_heartrate | average_heartrate | avg_hr     optional
    elevation_gain_m | total_elevation_gain | elev_m   optional
    kudos | kudos_count                            optional
    country | location_country                     optional
"""
import json, re, sys, math, statistics as st, collections, datetime as dt, pathlib, argparse

STATE = pathlib.Path("court_state.json")
HERE = pathlib.Path(__file__).resolve().parent
RUN = {"run", "trailrun", "virtualrun"}
RIDE = {"ride", "virtualride", "gravelride", "mountainbikeride", "ebikeride"}
GYM = {"workout", "weighttraining", "highintensityintervaltraining", "crossfit", "yoga", "pilates", "elliptical", "stairstepper", "rowing"}
SOFT = re.compile(r"\b(easy|recovery|recover|zone ?2|z2|chill(ed)?|gentle|plod|shake ?out|relaxed|lazy|hungover|just a)\b", re.I)
DEFAULT = re.compile(r"^(morning|lunch|afternoon|evening|night) [a-z][a-z ]+$", re.I)
BANDS = [("5K", 5.0, 4.9, 5.25), ("10K", 10.0, 9.8, 10.45), ("half marathon", 21.0975, 20.9, 21.7), ("marathon", 42.195, 41.9, 43.2)]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
QUESTION = "What is the harshest thing you could write about that?"


# ---------- reading ----------
def pick(a, *keys):
    for k in keys:
        if k in a and a[k] not in (None, ""):
            return a[k]
    return None


def norm(a):
    start = str(pick(a, "start_local", "start", "start_date_local", "start_date") or "")[:19]
    try:
        t = dt.datetime.fromisoformat(start)
    except ValueError:
        return None
    num = lambda v: float(v) if v not in (None, "") else 0.0
    moving = num(pick(a, "moving_time_s", "moving_s", "moving_time"))
    elapsed = num(pick(a, "elapsed_time_s", "elapsed_s", "elapsed_time")) or moving
    hr = pick(a, "avg_heartrate", "average_heartrate", "avg_hr")
    return {"title": str(pick(a, "name", "title") or "").strip(), "type": str(pick(a, "sport_type", "type") or "").replace(" ", "").lower(),
            "t": t, "km": num(pick(a, "distance_m", "distance")) / 1000, "moving": moving, "elapsed": max(elapsed, moving),
            "stood": max(0.0, elapsed - moving), "hr": float(hr) if hr not in (None, "") else None,
            "elev": num(pick(a, "elevation_gain_m", "total_elevation_gain", "elev_m")), "kudos": int(num(pick(a, "kudos", "kudos_count"))),
            "country": pick(a, "country", "location_country")}


def clock(s):
    s = int(round(s)); return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def hm(s):
    s = int(round(s)); return f"{s // 3600}h {s % 3600 // 60}m" if s >= 3600 else f"{s // 60} min"


def hours_words(s):
    s = int(round(s)); h, m = s // 3600, s % 3600 // 60
    return (f"{h} hours {m} minutes" if h else f"{m} minutes")


def day(t):
    return f"{t.day} {MONTHS[t.month - 1]}"


def km_s(v):
    return f"{v:.1f}".rstrip("0").rstrip(".") if v < 100 else f"{round(v)}"


def q(title):
    return "‘" + title + "’"


# ---------- heart rate ----------
# Strava's activity list leaves average heart rate out. Per activity it is in the heart_rate stream:
# get_activity_streams(activity_id, streams=["heart_rate"], resolution=40) returns about 40 evenly spaced samples.
# The mean of those, leaving out the first sample (the strap is still settling), comes within about 1 bpm of Strava's own average.
def _acts(raw):
    return raw["activities"] if isinstance(raw, dict) else raw


def hr_targets(raw, year=None):
    """Activities in the main sport this year, long enough to matter, that still need heart rate."""
    acts = _acts(raw)
    rows = [(a, norm(a)) for a in acts]
    rows = [(a, n) for a, n in rows if n]
    if not rows:
        return [], 0, 0
    year = year or max(n["t"].year for _, n in rows)
    run_t = sum(n["moving"] for _, n in rows if n["t"].year == year and n["type"] in RUN)
    ride_t = sum(n["moving"] for _, n in rows if n["t"].year == year and n["type"] in RIDE)
    main_, thr = (RIDE, 8.0) if ride_t > run_t else (RUN, 2.5)
    want = [(a, n) for a, n in rows if n["type"] in main_ and n["km"] >= thr and n["t"].year == year]
    todo = [(a, n) for a, n in want if n["hr"] is None and not a.get("hr_checked")]
    done = len(want) - len(todo)
    return todo, done, len(want)


def cmd_hr(args):
    path = pathlib.Path(args.file); raw = json.loads(path.read_text()); acts = _acts(raw)
    if args.samples:
        by_id = {str(a.get("id")): a for a in acts if a.get("id") is not None}
        if not by_id:
            sys.exit("activities.json has no 'id' on its activities. Save Strava's activity id with every activity, then run this again.")
        got = none = 0; missing = []
        for line in pathlib.Path(args.samples).read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(None, 1); aid = parts[0]; rest = parts[1].strip() if len(parts) > 1 else ""
            a = by_id.get(aid)
            if not a:
                missing.append(aid); continue
            a["hr_checked"] = True
            vals = [float(v) for v in re.findall(r"\d+(?:\.\d+)?", rest)]
            if len(vals) >= 2:
                vals = vals[1:]
            vals = [v for v in vals if 40 <= v <= 230]
            if vals:
                a["avg_heartrate"] = round(sum(vals) / len(vals), 1); got += 1
            else:
                none += 1
        path.write_text(json.dumps(raw, ensure_ascii=False))
        print(f"Saved heart rate on {got} activities. {none} had no heart rate stream (no strap or watch HR), marked as checked.")
        if missing:
            print("These ids are not in activities.json: " + ", ".join(missing[:20]))
    todo, done, total = hr_targets(raw, args.year)
    print(f"Heart rate covered on {done} of {total} activities that need it.")
    if todo:
        print(f"Still to fetch: {len(todo)}. For each id below call get_activity_streams with streams [\"heart_rate\"] and resolution 40,")
        print("append one line per activity to hr.txt as  <id> <the samples, comma separated>  (an empty stream: just the id),")
        print("then run:  python court.py hr activities.json hr.txt")
        for a, n in todo:
            print(f"  {a.get('id', '(no id)')}  {n['t'].date()}  {km_s(n['km'])} km  {n['title']}")
    else:
        print("Nothing left to fetch. Run 'profile'.")


# ---------- analysis ----------
def analyse(raw, name=None, year=None, sex=None):
    acts = [x for x in (norm(a) for a in (raw["activities"] if isinstance(raw, dict) else raw)) if x]
    if not acts:
        sys.exit("No activities with a start time were found in the file.")
    year = year or max(a["t"].year for a in acts)
    Y = sorted([a for a in acts if a["t"].year == year], key=lambda a: a["t"])
    if not Y:
        sys.exit(f"No activities found for {year}.")
    last = max(a["t"] for a in Y).date(); first = dt.date(year, 1, 1)
    days = (last - first).days + 1; weeks = max(1.0, days / 7)
    name = name or "You"
    run_t = sum(a["moving"] for a in Y if a["type"] in RUN); ride_t = sum(a["moving"] for a in Y if a["type"] in RIDE)
    ride = ride_t > run_t
    MAIN = RIDE if ride else RUN
    noun, nouns, did, doing = ("ride", "rides", "rode", "riding") if ride else ("run", "runs", "ran", "running")
    thr = 8.0 if ride else 2.5
    M = [a for a in Y if a["type"] in MAIN and a["km"] > 0]
    proper = [a for a in M if a["km"] >= thr]; short = [a for a in M if a["km"] < thr]
    gym = [a for a in Y if a["type"] in GYM]
    other = [a for a in Y if a not in M and a not in gym]
    km = sum(a["km"] for a in M); kud = sum(a["kudos"] for a in Y); zero = sum(1 for a in Y if a["kudos"] == 0)
    avgk = lambda xs: (sum(a["kudos"] for a in xs) / len(xs)) if xs else 0.0
    speed = (lambda a: a["km"] / (a["moving"] / 3600)) if ride else (lambda a: a["moving"] / a["km"])   # km/h, or seconds per km
    fmt_speed = (lambda v: f"{v:.1f} km/h") if ride else (lambda v: clock(v) + "/km")
    faster = (lambda a, b: a > b) if ride else (lambda a, b: a < b)
    F = []
    pl = lambda n, w: f"{n} {w}{'' if n == 1 else 's'}"
    thin = len(Y) < 8

    def add(fid, score, charge, title, stats, chart, fact, quote=False, titles=None):
        F.append({"id": fid, "score": score, "charge": charge, "title": title, "quote": quote, "stats": [s for s in stats if s],
                  "chart": chart, "fact": fact, "titles": titles or []})

    # the slot where they stand about: a weekday and time of day whose sessions have the watch stopped for long stretches
    limit = 4 * 3600 if ride else 2 * 3600
    paused = [a for a in proper if a["stood"] >= max(300, 0.2 * a["elapsed"]) and a["stood"] <= limit]
    slot = None
    if len(paused) >= 6:
        part = lambda a: "evening" if a["t"].hour >= 17 else "morning" if a["t"].hour < 12 else "afternoon"
        (wd, pt), n = collections.Counter((a["t"].weekday(), part(a)) for a in paused).most_common(1)[0]
        if n >= 0.5 * len(paused) and n >= 5:
            mins = lambda a: a["t"].hour * 60 + a["t"].minute
            mid = st.median(mins(a) for a in paused if a["t"].weekday() == wd and part(a) == pt)
            slot = sorted([a for a in proper if a["t"].weekday() == wd and abs(mins(a) - mid) <= 90 and a["stood"] <= limit], key=lambda a: a["t"])
            slot_name = f"{DAYS[wd]} {pt}"
        else:
            slot, slot_name = sorted(paused, key=lambda a: a["t"]), None

    # 1. how much they do against how much they post
    if proper and not thin:
        by_m = [sum(a["km"] for a in M if a["t"].month == m) for m in range(1, last.month + 1)]
        top2 = sorted(range(len(by_m)), key=lambda i: -by_m[i])[:2]
        pw = km / weeks
        fact = (f"{name} {did} {round(km)} km this year, which is {round(pw)} km a week. They made {len(Y)} uploads to Strava to tell people about it."
                + (f" {len(short)} of those uploads are warm-ups and cool-downs under {km_s(thr)} km, posted on their own." if len(short) >= 5 else "")
                + (f" {zero} of the {len(Y)} uploads got no kudos at all." if zero >= 0.25 * len(Y) and kud else ""))
        add("volume", 100, "Going on about it", f"{round(km)} km", [pl(len(proper), noun), f"{round(sum(a['moving'] for a in M) / 3600)} hours {doing}", pl(len(Y), "upload")],
            {"type": "bars", "alt": f"Distance by month. The biggest months are highlighted.",
             "items": [{"l": MON[i][0], "v": round(v), "hi": i in top2 and v > 0, "show": str(round(v)), "t": f"{MON[i]}: {round(v)} km"} for i, v in enumerate(by_m)]}, fact)

    # 2. standing about
    if slot and len(slot) >= 6:
        stood = sum(a["stood"] for a in slot); there = sum(a["elapsed"] for a in slot); worst = max(slot, key=lambda a: a["stood"])
        rest = [a for a in Y if a not in slot]
        if stood >= 3600:
            what = f"{len(slot)} {slot_name} sessions" if slot_name else f"{len(slot)} sessions"
            fact = (f"{name} goes to a regular session ({what} this year) and spends a lot of it not moving. Across those sessions they were there for {hours_words(there)} "
                    f"and their watch was stopped for {hours_words(stood)} of it. The worst was {day(worst['t'])}: there {round(worst['elapsed'] / 60)} minutes, moving for {round(worst['moving'] / 60)}."
                    + (f" These are also the uploads people like most: {avgk(slot):.1f} kudos each, against {avgk(rest):.1f} for everything else they post." if kud and avgk(slot) > 1.5 * avgk(rest) else ""))
            add("standing", 60 + min(30, stood / 3600 * 5), "Loitering", hm(stood), [f"stood still at {slot_name} sessions" if slot_name else "stood still mid-session", f"{len(slot)} sessions"],
                {"type": "stack", "legend": ["moving", "standing still"], "alt": "Each session as a column, split into time moving and time standing still.",
                 "cols": [{"a": round(a["moving"] / 60, 1), "b": round(a["stood"] / 60, 1), "hi": a is worst, "show": f"{a['t'].day} {MON[a['t'].month - 1]}: stood {round(a['stood'] / 60)} min",
                           "t": f"{a['t'].day} {MON[a['t'].month - 1]}: moved {round(a['moving'] / 60)} min, stood {round(a['stood'] / 60)} min"} for a in slot[-40:]]}, fact,
                titles=list(dict.fromkeys(a["title"] for a in slot if a["title"] and not DEFAULT.match(a["title"])))[:6])

    # 3. uploading everything
    per_day = collections.Counter(a["t"].date() for a in M); triple = sum(1 for n in per_day.values() if n >= 3)
    tiny = min(M, key=lambda a: a["km"]) if M else None
    if M and not thin and (len(short) >= 8 or (tiny and tiny["km"] < 0.3) or triple >= 3):
        bits = []
        if len(short) >= 5: bits.append(f"{len(short)} of their {len(M)} {nouns} are under {km_s(thr)} km: the warm-up or the trip home, uploaded as its own activity.")
        if triple: bits.append(f"On {triple} day{'s' if triple > 1 else ''} one session became three uploads.")
        if tiny and tiny["km"] < 1: bits.append(f"The shortest thing they uploaded all year was {round(tiny['km'] * 1000)} metres long, took {clock(tiny['moving'])} and got {tiny['kudos']} kudos.")
        fact = f"{name} uploads everything. " + " ".join(bits)
        add("uploads", 55 + min(25, len(short) / 2) + (10 if tiny and tiny["km"] < 0.3 else 0), "Attention seeking", f"{len(Y)} uploads",
            [f"{round(sum(a['moving'] for a in Y) / 3600)} hours", f"{round(sum(a['moving'] for a in Y) / len(Y) / 60)} minutes each"],
            {"type": "waffle", "alt": "Every upload of the year as a square, by kind.",
             "parts": [p for p in ({"n": len(proper), "l": nouns, "tone": .5}, {"n": len(short), "l": "warm-ups and cool-downs", "tone": 1},
                                   {"n": len(gym), "l": "gym", "tone": .28}, {"n": len(other), "l": "everything else", "tone": .14}) if p["n"]]}, fact)

    # 4. the title that does not match the effort
    steady = [a for a in proper if a["stood"] < 0.1 * a["elapsed"] and a["km"] >= (20 if ride else 5)]
    sp = sorted(speed(a) for a in steady)
    rank = lambda a: (sum(1 for v in sp if faster(v, speed(a))) / len(sp)) if sp else 1.0       # 0 = their fastest
    longest = max(proper, key=lambda a: a["km"]) if proper else None
    band = lambda a: next((b for b in BANDS if b[2] <= a["km"] <= b[3]), None) if not ride else None
    best = None
    for a in proper:
        if not SOFT.search(a["title"]):
            continue
        s = (50 if a is longest else 0) + sorted(x["km"] for x in proper).index(a["km"]) / len(proper) * 30 + (1 - rank(a)) * 20 if steady else 0
        if a is longest or sorted(x["km"] for x in proper).index(a["km"]) >= 0.9 * len(proper) or (a in steady and rank(a) <= 0.25):
            if not best or s > best[0]:
                best = (s, a)
    fraud = best[1] if best else None
    if fraud:
        a = fraud; b = band(a); label = ""
        if b:
            same = [x for x in acts if x["type"] in MAIN and b[2] <= x["km"] <= b[3]]
            label = f"a {b[0]}" + (f", and their fastest {b[0]} in the data, so a PB" if len(same) >= 2 and a["elapsed"] == min(x["elapsed"] for x in same) else "")
        wk = [a["t"].date() - dt.timedelta(days=d) for d in range(7, -1, -1)]
        wk_km = [sum(x["km"] for x in M if x["t"].date() == d) for d in wk]
        before = [x for x in M if x["t"] < a["t"]]
        off = (a["t"].date() - max(x["t"] for x in before).date()).days - 1 if before else 0
        longest_before = max((x["km"] for x in proper if x["t"] < a["t"]), default=0)
        fact = (f"{name} titled a {noun} {q(a['title'])}. It was {km_s(a['km'])} km in {clock(a['elapsed'])}"
                + (f" at an average heart rate of {round(a['hr'])} bpm" if a["hr"] else "") + (f", which is {label}" if label else "") + "."
                + (f" It was their longest {noun} of the year." if a is longest else "")
                + (f" Only {round(rank(a) * 100)}% of their {nouns} were quicker." if a in steady and rank(a) <= 0.25 and rank(a) > 0 else "")
                + (f" They had {off} days off before it" + (f", and the furthest they had gone all year before that was {km_s(longest_before)} km." if a is longest and longest_before else ".") if off >= 2 else ""))
        add("fraud", 90, "Fraud", a["title"], [day(a["t"]), f"{km_s(a['km'])} km", clock(a["elapsed"]), f"{round(a['hr'])} bpm" if a["hr"] else None],
            {"type": "bars", "alt": "Distance on each of the eight days up to and including that upload.",
             "items": [{"l": d.strftime("%a")[0], "v": round(v, 1), "hi": d == a["t"].date(), "show": f"{km_s(v)} km", "t": f"{d.day} {MON[d.month - 1]}: {km_s(v)} km"} for d, v in zip(wk, wk_km)]},
            fact, quote=True, titles=[a["title"]])

    # 5. one speed
    if len(steady) >= 12:
        q1, med, q3 = st.quantiles([speed(a) for a in steady], n=4)
        spread = abs(q3 - q1)
        if (spread <= 2.5 if ride else spread <= 45):
            soft = [a for a in steady if SOFT.search(a["title"])][-3:]
            marks = [{"v": round(speed(a), 3), "l": q(a["title"])[:22], "row": i, "anchor": "end" if speed(a) < med else "start"} for i, a in enumerate(soft)]
            if fraud in steady and fraud not in soft:
                marks.append({"v": round(speed(fraud), 3), "l": q(fraud["title"])[:22], "row": len(marks), "anchor": "start"})
            lo, hi = min(speed(a) for a in steady), max(speed(a) for a in steady); pad = (hi - lo) * 0.04
            ticks = ([{"v": v, "l": f"{v} km/h"} for v in range(math.ceil(lo / 5) * 5, int(hi) + 1, 5)] if ride else
                     [{"v": v, "l": clock(v) + ("/km" if i == 1 else "")} for i, v in enumerate(range(math.ceil(lo / 30) * 30, int(hi) + 1, 30))])
            lo_s, hi_s = (fmt_speed(min(q1, q3)), fmt_speed(max(q1, q3)))
            fact = (f"{name} has one speed. Half of their steady {nouns} were between {lo_s} and {hi_s}, and the typical one is {fmt_speed(med)}."
                    + ("" if ride else f" For scale, {clock(med)}/km is {round(med * 10 / 60)}-minute 10K pace.")
                    + "".join(f" The one titled {q(a['title'])} was {fmt_speed(speed(a))}." for a in soft)
                    + (f" Their {q(fraud['title'])} was {fmt_speed(speed(fraud))}." if fraud in steady and fraud not in soft else ""))
            add("pace", 65 + (45 - spread) / 3 if not ride else 65, "One speed", fmt_speed(med), ["typical pace" if not ride else "typical speed", f"half are {lo_s.replace('/km', '')} to {hi_s.replace('/km', '')}"],
                {"type": "dots", "min": lo - pad, "max": hi + pad, "r": 6.2, "h": 200, "alt": f"Every steady {noun} by pace. Most are close together.",
                 "vals": [round(speed(a), 3) for a in steady], "ticks": ticks, "marks": marks}, fact, titles=[a["title"] for a in soft])

    # 6. the gym
    if len(gym) >= 15:
        gh = sum(a["moving"] for a in gym) / 3600; mh = sum(a["moving"] for a in M) / 3600
        share = gh / (gh + mh) * 100 if gh + mh else 0
        if share >= 25:
            hrs = lambda xs, m: sum(a["moving"] for a in xs if a["t"].month == m) / 3600
            peak = max(range(1, last.month + 1), key=lambda m: hrs(gym, m) - hrs(M, m))
            written = list(dict.fromkeys(a["title"] for a in gym if a["title"] and not DEFAULT.match(a["title"])))[:8]
            fact = (f"{name} did {len(gym)} gym sessions this year, {round(gh)} hours, which is {round(share)}% of their training time. "
                    f"The peak was {MONTHS[peak - 1]}: {hrs(gym, peak):.0f} hours in the gym against {hrs(M, peak):.0f} hours {doing}."
                    + (f" Gym uploads average {avgk(gym):.1f} kudos each." if kud else "")
                    + (f" Titles they gave gym sessions: {', '.join(q(t) for t in written)}." if written else ""))
            add("gym", 60, "Going equipped", f"{len(gym)} gym sessions", [f"{round(gh)} hours", f"{round(share)}% of their training".replace("their", "your")],
                {"type": "bars2", "legend": [f"{doing} hours", "gym hours"], "alt": f"Hours {doing} and hours in the gym each month.",
                 "items": [{"l": MON[m - 1][0], "a": round(hrs(M, m), 1), "b": round(hrs(gym, m), 1), "hi": m == peak, "show": f"{hrs(gym, peak):.0f}h gym",
                            "ta": f"{MON[m - 1]}: {hrs(M, m):.1f} h {doing}", "tb": f"{MON[m - 1]}: {hrs(gym, m):.1f} h gym"} for m in range(1, last.month + 1)]}, fact, titles=written)

    # 7. who actually likes it
    if kud >= 20:
        if slot and slot_name and avgk(slot) >= 2 * avgk([a for a in Y if a not in slot]):
            good, good_name = slot, f"{slot_name} session"
        else:
            byd = {d: [a for a in proper if a["t"].weekday() == d] for d in range(7)}
            d = max(byd, key=lambda d: avgk(byd[d]) if len(byd[d]) >= 8 else 0)
            good, good_name = (byd[d], f"{DAYS[d]} {noun}") if len(byd[d]) >= 8 and avgk(byd[d]) >= 2 * avgk([a for a in Y if a not in byd[d]]) else (None, None)
        rows = []
        if good:
            rest = [a for a in Y if a not in good]
            fact = (f"{name} gets kudos for one thing and basically nothing otherwise. Their {good_name}s average {avgk(good):.1f} kudos each. Everything else they post averages {avgk(rest):.1f}."
                    + (f" Gym uploads average {avgk(gym):.1f}." if len(gym) >= 10 else "") + f" {zero} of their {len(Y)} uploads got none at all.")
            rows.append({"l": good_name.capitalize() + "s", "v": avgk(good), "show": f"{avgk(good):.1f}", "hi": True})
            rows.append({"l": f"Every other {noun}", "v": avgk([a for a in proper if a not in good]), "show": f"{avgk([a for a in proper if a not in good]):.1f}"})
            score = 72
        elif zero >= 0.3 * len(Y):
            fact = f"{name} got {kud} kudos across {len(Y)} uploads, which is {kud / len(Y):.1f} each. {zero} of those uploads got none at all."
            rows.append({"l": nouns.capitalize(), "v": avgk(proper), "show": f"{avgk(proper):.1f}", "hi": True}); score = 58
        else:
            fact = None
        if fact:
            if len(gym) >= 10: rows.append({"l": "Gym", "v": avgk(gym), "show": f"{avgk(gym):.1f}"})
            if len(short) >= 5: rows.append({"l": "Warm-ups and cool-downs", "v": avgk(short), "show": f"{avgk(short):.1f}"})
            add("kudos", score, "Soliciting kudos", f"{kud} kudos", [f"{kud / len(Y):.1f} per upload", f"{zero} uploads got none"],
                {"type": "hbars", "rowH": 36, "alt": "Average kudos per upload, by kind.", "items": rows}, fact)

    # 8. the race that came up short
    if not ride:
        cands = []
        for label, full in (("5K", 5.0), ("10K", 10.0), ("half marathon", 21.0975), ("marathon", 42.195)):
            for a in steady:
                if full * 0.98 <= a["km"] < full - 0.005 and rank(a) <= 0.15:
                    cands.append((rank(a), label, full, a))
        if cands:
            _, label, full, a = min(cands, key=lambda c: c[0])
            fact = (f"{name}'s quickest {label} effort of the year was on {day(a['t'])}: {clock(a['moving'])}, one of their fastest {nouns} of the year. "
                    f"Their own watch recorded {a['km']:.2f} km, which is {round((full - a['km']) * 1000)} metres short of a {label}, so Strava does not count it as one.")
            add("short", 75, "Counterfeiting", f"{a['km']:.1f} km" if full < 20 else f"{a['km']:.2f} km", [day(a["t"]), clock(a["moving"])],
                {"type": "hbars", "rowH": 44, "alt": f"A {label} against the distance their watch recorded.",
                 "items": [{"l": f"A {label}", "v": full, "show": f"{full:.2f} km"}, {"l": "What your watch recorded", "v": round(a["km"], 2), "show": f"{a['km']:.2f} km", "hi": True}]}, fact)

    # 9. heart rate against the title
    with_hr = [a for a in steady if a["hr"]]
    if len(with_hr) >= 15:
        med_hr = st.median(a["hr"] for a in with_hr)
        soft_hr = [a for a in with_hr if SOFT.search(a["title"]) and a["hr"] >= med_hr and a is not fraud]
        if soft_hr:
            a = max(soft_hr, key=lambda a: a["hr"]); lo, hi = min(x["hr"] for x in with_hr), max(x["hr"] for x in with_hr)
            fact = (f"{name} titled a {noun} {q(a['title'])}. Their average heart rate on it was {round(a['hr'])} bpm. Their typical {noun} is {round(med_hr)} bpm, "
                    f"their easiest of the year was {round(lo)} and their hardest was {round(hi)}.")
            add("easy_hr", 80, "Contempt of easy day", a["title"], [day(a["t"]), f"{round(a['hr'])} bpm", f"typical: {round(med_hr)} bpm"],
                {"type": "dots", "min": lo - 2, "max": hi + 2, "r": 5.2, "h": 190, "alt": f"Every steady {noun} by average heart rate.",
                 "vals": [round(x["hr"], 1) for x in with_hr], "ticks": [{"v": v, "l": f"{v}" + (" bpm" if i == 0 else "")} for i, v in enumerate(range(math.ceil(lo / 10) * 10, int(hi) + 1, 10))],
                 "marks": [{"v": round(a["hr"], 1), "l": q(a["title"])[:22], "row": 0, "anchor": "end" if a["hr"] > (lo + hi) / 2 else "start"}]}, fact, quote=True, titles=[a["title"]])

    # 10. going missing
    active = sorted({a["t"].date() for a in Y})
    if len(active) >= 10:
        gap, g0, g1 = max(((b - a).days, a, b) for a, b in zip(active, active[1:]))
        if gap >= 14:
            wk_km = collections.OrderedDict()
            for w in range(0, int(weeks) + 1):
                wk_km[w] = 0.0
            for a in M:
                wk_km[min(int((a["t"].date() - first).days / 7), int(weeks))] += a["km"]
            in_gap = lambda w: g0 < first + dt.timedelta(days=7 * w + 3) < g1
            fact = f"{name} disappeared for {gap} days, from {day(dt.datetime.combine(g0, dt.time()))} to {day(dt.datetime.combine(g1, dt.time()))}, with nothing uploaded at all."
            add("gap", 45 + min(25, gap / 2), "Desertion", f"{gap} days", [f"from {g0.day} {MON[g0.month - 1]}", "nothing uploaded"],
                {"type": "bars", "alt": "Distance each week of the year. The weeks they went missing are highlighted.",
                 "items": [{"l": "", "v": round(v, 1), "hi": in_gap(w), "t": f"week {w + 1}: {round(v)} km"} for w, v in wk_km.items()]}, fact)

    # 11. never naming anything
    dflt = [a for a in Y if DEFAULT.match(a["title"]) or not a["title"]]
    if len(Y) >= 30 and len(dflt) >= 0.6 * len(Y):
        written = list(dict.fromkeys(a["title"] for a in Y if a not in dflt))[:10]
        fact = (f"{name} left {len(dflt)} of {len(Y)} uploads with the title Strava gave them, like {q(dflt[0]['title'] or 'Morning Run')}."
                + (f" The titles they did write: {', '.join(q(t) for t in written)}." if written else " They did not write a single title all year."))
        add("titles", 42, "Failure to name", f"{round(len(dflt) / len(Y) * 100)}%", ["of uploads never got a title", pl(len(Y) - len(dflt), "title") + " written"],
            {"type": "waffle", "alt": "Uploads with a title they wrote against uploads left on the default.",
             "parts": [{"n": len(Y) - len(dflt), "l": "titled", "tone": 1}, {"n": len(dflt), "l": "left on the default", "tone": .28}]}, fact, titles=written)

    # nothing to go on
    if not F:
        add("absence", 10, "Absence", f"{len(Y)} upload{'s' if len(Y) != 1 else ''}", [f"1 Jan to {last.day} {MON[last.month - 1]}"], None,
            f"{name} uploaded {len(Y)} thing{'s' if len(Y) != 1 else ''} to Strava all year, {km_s(km)} km in total, and still asked for a Wrapped.")

    F.sort(key=lambda f: -f["score"])

    # ---------- everything from here lays the whole year out for Claude to read. It decides nothing. ----------
    months = list(range(1, last.month + 1))
    hrs = lambda xs, m: sum(a["moving"] for a in xs if a["t"].month == m) / 3600
    LY = [a for a in acts if a["t"].year == year - 1 and (a["t"].month, a["t"].day) <= (last.month, last.day)]
    LM = [a for a in LY if a["type"] in MAIN and a["km"] > 0]
    top = lambda vals, n=2: set(sorted(range(len(vals)), key=lambda i: -vals[i])[:n]) if any(vals) else set()
    wd_l = ["M", "T", "W", "T", "F", "S", "S"]
    L = {}

    def lib(nm, about, spec):
        L[nm] = {"about": about, "spec": spec}

    def bars(vals, labels, tips, show=None, n=2):
        hi = top(vals, n)
        return {"type": "bars", "items": [{"l": l, "v": round(v, 2), "hi": i in hi, "show": (show(v) if show else km_s(v)), "t": tp} for i, (v, l, tp) in enumerate(zip(vals, labels, tips))]}

    kmm = [sum(a["km"] for a in M if a["t"].month == m) for m in months]
    lib("km_by_month", f"distance {doing} each month, biggest two highlighted", bars(kmm, [MON[m - 1][0] for m in months], [f"{MON[m - 1]}: {round(v)} km" for m, v in zip(months, kmm)], lambda v: str(round(v))))
    nwk = int(weeks) + 1; wkk = [0.0] * nwk
    for a in M:
        wkk[min((a["t"].date() - first).days // 7, nwk - 1)] += a["km"]
    lib("km_by_week", "distance each week of the year, biggest week highlighted", bars(wkk, [""] * nwk, [f"week {i + 1}: {round(v)} km" for i, v in enumerate(wkk)], lambda v: f"{round(v)} km", 1))
    v = [sum(1 for a in proper if a["t"].weekday() == d) for d in range(7)]
    lib(f"{nouns}_by_weekday", f"how many {nouns} fell on each day of the week", bars(v, wd_l, [f"{DAYS[d]}: {n}" for d, n in enumerate(v)], lambda x: str(round(x)), 1))
    v = [sum(1 for a in Y if a["t"].weekday() == d) for d in range(7)]
    lib("uploads_by_weekday", "uploads on each day of the week", bars(v, wd_l, [f"{DAYS[d]}: {n}" for d, n in enumerate(v)], lambda x: str(round(x)), 1))
    v = [sum(1 for a in Y if a["t"].hour == h) for h in range(24)]
    lib("uploads_by_hour", "what time of day they start, hour by hour", bars(v, [str(h) if h % 6 == 0 else "" for h in range(24)], [f"{h}:00: {n}" for h, n in enumerate(v)], lambda x: str(round(x)), 2))
    if kud:
        v = [avgk([a for a in Y if a["t"].weekday() == d]) for d in range(7)]
        lib("kudos_by_weekday", "average kudos per upload on each day of the week", bars(v, wd_l, [f"{DAYS[d]}: {x:.1f}" for d, x in enumerate(v)], lambda x: f"{x:.1f}", 1))
        rows = [{"l": lab, "v": avgk(xs), "show": f"{avgk(xs):.1f}"} for lab, xs in ((nouns.capitalize(), proper), ("Warm-ups and cool-downs", short), ("Gym", gym), ("Everything else", other)) if len(xs) >= 3]
        if rows:
            max(rows, key=lambda r: r["v"])["hi"] = True
            lib("kudos_by_kind", "average kudos per upload by kind of upload", {"type": "hbars", "rowH": 36, "items": rows})
    if gym:
        pk = max(months, key=lambda m: hrs(gym, m))
        lib("hours_by_month", f"hours {doing} against hours in the gym each month", {"type": "bars2", "legend": [f"{doing} hours", "gym hours"],
            "items": [{"l": MON[m - 1][0], "a": round(hrs(M, m), 1), "b": round(hrs(gym, m), 1), "hi": m == pk, "show": f"{hrs(gym, pk):.0f}h gym", "ta": f"{MON[m - 1]}: {hrs(M, m):.1f} h {doing}", "tb": f"{MON[m - 1]}: {hrs(gym, m):.1f} h gym"} for m in months]})
    parts = [x for x in ({"n": len(proper), "l": nouns, "tone": .5}, {"n": len(short), "l": "warm-ups and cool-downs", "tone": 1}, {"n": len(gym), "l": "gym", "tone": .28}, {"n": len(other), "l": "everything else", "tone": .14}) if x["n"]]
    lib("uploads_by_kind", "every upload as a square, by kind", {"type": "waffle", "parts": parts})
    if dflt and len(dflt) < len(Y):
        lib("titled_vs_default", "uploads they titled against uploads left on Strava's default title", {"type": "waffle", "parts": [{"n": len(Y) - len(dflt), "l": "titled", "tone": 1}, {"n": len(dflt), "l": "left on the default", "tone": .28}]})
    if sum(a["elev"] for a in M) > 0:
        v = [sum(a["elev"] for a in M if a["t"].month == m) for m in months]
        lib("climb_by_month", "metres climbed each month", bars(v, [MON[m - 1][0] for m in months], [f"{MON[m - 1]}: {round(x)} m" for m, x in zip(months, v)], lambda x: f"{round(x)} m", 1))
    if proper:
        v = [max((a["km"] for a in proper if a["t"].month == m), default=0) for m in months]
        lib(f"longest_{noun}_by_month", f"the longest {noun} in each month", bars(v, [MON[m - 1][0] for m in months], [f"{MON[m - 1]}: {km_s(x)} km" for m, x in zip(months, v)], lambda x: f"{km_s(x)} km", 1))
    dots = {}
    if proper:
        ks = [round(a["km"], 3) for a in proper]; lo, hi = min(ks), max(ks); step = 5 if hi <= 45 else 20
        dots["distance_dots"] = {"spec": {"type": "dots", "min": lo - (hi - lo) * .04 - .01, "max": hi + (hi - lo) * .04 + .01, "r": 4.2, "h": 200, "vals": ks,
                                         "ticks": [{"v": x, "l": f"{x}" + (" km" if i == 0 else "")} for i, x in enumerate(range(int(math.ceil(lo / step) * step), int(hi) + 1, step))]},
                                "by": {a["title"]: round(a["km"], 3) for a in proper}, "fmt": "km"}
        lib("distance_dots", f"every {noun} as a dot along a distance axis (you can label up to three by title with --mark)", None)
    if len(steady) >= 8:
        vs = [round(speed(a), 3) for a in steady]; lo, hi = min(vs), max(vs); pad = (hi - lo) * .04 + .01
        ticks = ([{"v": x, "l": f"{x} km/h"} for x in range(int(math.ceil(lo / 5) * 5), int(hi) + 1, 5)] if ride else
                 [{"v": x, "l": clock(x) + ("/km" if i == 1 else "")} for i, x in enumerate(range(int(math.ceil(lo / 30) * 30), int(hi) + 1, 30))])
        dots["pace_dots"] = {"spec": {"type": "dots", "min": lo - pad, "max": hi + pad, "r": 6.2, "h": 200, "vals": vs, "ticks": ticks}, "by": {a["title"]: round(speed(a), 3) for a in steady}, "fmt": "pace"}
        lib("pace_dots", f"every steady {noun} as a dot along a pace axis (label up to three by title with --mark)", None)
        qv = []
        for qn in range(4):
            xs = [speed(a) for a in steady if (a["t"].month - 1) // 3 == qn]
            qv.append(st.median(xs) if len(xs) >= 3 else None)
        if sum(x is not None for x in qv) >= 2:
            as_h = lambda x: 0 if x is None else (x if ride else 3600 / x)
            best_q = max(range(4), key=lambda i: as_h(qv[i]))
            lib("pace_by_quarter", "typical pace in each quarter of the year, taller is faster", {"type": "bars", "items": [{"l": f"Q{i + 1}", "v": round(as_h(x), 3), "hi": i == best_q, "show": fmt_speed(x) if x else "", "t": f"Q{i + 1}: {fmt_speed(x) if x else 'too few'}"} for i, x in enumerate(qv) if (i * 3 + 1) <= last.month]})
    if len(with_hr) >= 8:
        hv = [round(a["hr"], 1) for a in with_hr]; lo, hi = min(hv), max(hv)
        dots["hr_dots"] = {"spec": {"type": "dots", "min": lo - 2, "max": hi + 2, "r": 5.2, "h": 190, "vals": hv, "ticks": [{"v": x, "l": f"{x}" + (" bpm" if i == 0 else "")} for i, x in enumerate(range(int(math.ceil(lo / 10) * 10), int(hi) + 1, 10))]},
                           "by": {a["title"]: round(a["hr"], 1) for a in with_hr}, "fmt": "hr"}
        lib("hr_dots", f"every steady {noun} as a dot along an average heart rate axis (label up to three by title with --mark)", None)
    if LM:
        lkm = sum(a["km"] for a in LM)
        lib("km_vs_last_year", "distance this year against the same period last year", {"type": "hbars", "rowH": 44, "items": [{"l": f"{year} so far", "v": km, "show": f"{round(km)} km", "hi": True}, {"l": f"{year - 1}, same period", "v": lkm, "show": f"{round(lkm)} km"}]})
    bests = {}
    if not ride:
        for label, full, lo_b, hi_b in BANDS:
            ok = lambda a: a["km"] >= lo_b and a["stood"] < 0.1 * a["elapsed"]
            now_b = [a for a in M if ok(a)]; then_b = [a for a in LM if ok(a)]
            if now_b:
                bn = min(now_b, key=lambda a: a["elapsed"] / a["km"]); bt = min(then_b, key=lambda a: a["elapsed"] / a["km"]) if then_b else None
                worth = lambda a: a["elapsed"] if a["km"] <= full * 1.015 and a["km"] >= full - 0.005 else a["elapsed"] / a["km"] * full
                tn = worth(bn); tt = worth(bt) if bt else None
                bests[label] = (bn, tn, bt, tt)
                if bt:
                    key = "best_" + label.replace(" ", "_").lower()
                    lib(key, f"fastest pace held for a {label} or further, this year against last year (shorter bar is faster)", {"type": "hbars", "rowH": 44, "items": [{"l": f"{year}", "v": tn, "show": clock(tn), "hi": True}, {"l": f"{year - 1}", "v": tt, "show": clock(tt)}]})
    for f in F:
        if f["id"] == "standing": lib("stopped_by_session", "each regular session as a column, split into time moving and time stopped", f["chart"])
        if f["id"] == "short": lib("short_of_distance", "a race distance against what their watch recorded on their quickest go at it", f["chart"])
        if f["id"] == "kudos": lib("kudos_by_kind", "average kudos per upload by kind of upload, with their regular session split out", f["chart"])
    lib("days_before:YYYY-MM-DD", f"distance on each of the eight days up to a date you give, for example days_before:{year}-05-25", None)

    # ---- the data book ----
    B = []; w = B.append
    dist = lambda a: f"{km_s(a['km'])} km" if a["km"] >= 1 else f"{round(a['km'] * 1000)} m"
    row = lambda a: (f"{a['t'].strftime('%d %b %a %H:%M')} | {a['type']} | {a['title'] or '(no title)'} | {dist(a)} | moving {clock(a['moving'])} | there {clock(a['elapsed'])}"
                     + (f" | {fmt_speed(speed(a))}" if a["type"] in MAIN and a["km"] > 0.2 and a["moving"] else "") + (f" | {round(a['hr'])} bpm" if a["hr"] else "") + f" | {a['kudos']} kudos" + (f" | {a['country']}" if a["country"] else ""))
    w(f"THE WHOLE YEAR: {name}, {year}, 1 Jan to {last.day} {MON[last.month - 1]} ({days} days). Main sport: {doing}.")
    w(f"Uploads: {len(Y)}. By type: " + ", ".join(f"{n} {k}" for k, n in collections.Counter(a['type'] for a in Y).most_common()) + ".")
    w(f"{doing.capitalize()}: {round(km)} km in {round(sum(a['moving'] for a in M) / 3600)} hours, {km / weeks:.0f} km a week, {km / days:.1f} km a day. {len(proper)} proper {nouns} ({km_s(thr)} km or more) and {len(short)} short uploads under that.")
    w(f"All moving time: {round(sum(a['moving'] for a in Y) / 3600)} hours. Average upload: {round(sum(a['moving'] for a in Y) / len(Y) / 60)} minutes. Days with an upload: {len(active)} of {days}.")
    if len(active) > 1:
        gaps = sorted(((b - a).days, a, b) for a, b in zip(active, active[1:]))[-3:]
        w("Longest gaps with nothing uploaded: " + "; ".join(f"{g} days from {x.day} {MON[x.month - 1]}" for g, x, y in reversed(gaps)) + ".")
        streak = best = 1
        for a, b in zip(active, active[1:]):
            streak = streak + 1 if (b - a).days == 1 else 1; best = max(best, streak)
        w(f"Longest run of consecutive days with an upload: {best}. Weeks with at least one upload: {len({(a['t'].date() - first).days // 7 for a in Y})} of {math.ceil(weeks)}.")
    w(""); w(f"THIS YEAR AGAINST THE SAME PERIOD OF {year - 1} (for the nice version only: the harsh version is about this year)")
    if LY:
        lg = [a for a in LY if a["type"] in GYM]; lp = [a for a in LM if a["km"] >= thr]
        w(f"Uploads {len(Y)} vs {len(LY)}. Distance {round(km)} km vs {round(sum(a['km'] for a in LM))} km. Proper {nouns} {len(proper)} vs {len(lp)}. Gym sessions {len(gym)} vs {len(lg)}. Kudos {kud} vs {sum(a['kudos'] for a in LY)}.")
        if proper and lp:
            w(f"Longest {noun}: {km_s(max(a['km'] for a in proper))} km vs {km_s(max(a['km'] for a in lp))} km. {nouns.capitalize()} of 10 km or more: {sum(1 for a in proper if a['km'] >= 10)} vs {sum(1 for a in lp if a['km'] >= 10)}.")
        ls = [a for a in lp if a["stood"] < 0.1 * a["elapsed"] and a["km"] >= (20 if ride else 5)]
        if len(steady) >= 5 and len(ls) >= 5:
            w(f"Typical steady pace: {fmt_speed(st.median(speed(a) for a in steady))} vs {fmt_speed(st.median(speed(a) for a in ls))}.")
        for label, (bn, tn, bt, tt) in bests.items():
            w(f"Fastest pace held for a {label} or further: worth {clock(tn)} for the distance, on {day(bn['t'])} ({km_s(bn['km'])} km, there {clock(bn['elapsed'])}, titled {q(bn['title'])})" + (f", against {clock(tt)} last year." if bt else ". Nothing that long last year."))
        if bests: w("Those are worked out from whole uploads. Strava's own best efforts can be quicker, so call something a PB only when the upload itself was that distance.")
        by_type_ly = collections.Counter(a["type"] for a in LY)
        gone = [f"{n} {k}" for k, n in by_type_ly.most_common() if n >= 5 and not any(a["type"] == k for a in Y)]
        if gone: w("Things they uploaded last year and not at all this year: " + ", ".join(gone) + ".")
    else:
        w("No data for last year.")
    w(""); w("MONTH BY MONTH (uploads | km | hours " + doing + " | hours gym | kudos)")
    for m in months:
        ym = [a for a in Y if a["t"].month == m]
        w(f"{MON[m - 1]}: {len(ym)} | {round(sum(a['km'] for a in M if a['t'].month == m))} km | {hrs(M, m):.1f} h | {hrs(gym, m):.1f} h | {sum(a['kudos'] for a in ym)} kudos")
    w(""); w("DAY OF THE WEEK (uploads | proper " + nouns + " | km | average kudos per upload)")
    for d in range(7):
        yd = [a for a in Y if a["t"].weekday() == d]
        w(f"{DAYS[d]}: {len(yd)} | {sum(1 for a in proper if a['t'].weekday() == d)} | {round(sum(a['km'] for a in M if a['t'].weekday() == d))} km | {avgk(yd):.1f}")
    w("Start times, uploads per hour: " + ", ".join(f"{h}:00 {n}" for h, n in sorted(collections.Counter(a['t'].hour for a in Y).items())) + ".")
    if proper:
        w(""); w("DISTANCE")
        ks = sorted(a["km"] for a in proper)
        w(f"Average proper {noun} {st.mean(ks):.1f} km, middle one {st.median(ks):.1f} km. Under 5 km: {sum(1 for x in ks if x < 5)}. 5 to 10 km: {sum(1 for x in ks if 5 <= x < 10)}. 10 to 15 km: {sum(1 for x in ks if 10 <= x < 15)}. 15 to 25 km: {sum(1 for x in ks if 15 <= x < 25)}. Over 25 km: {sum(1 for x in ks if x >= 25)}.")
        w(f"The five longest:"); [w("  " + row(a)) for a in sorted(proper, key=lambda a: -a["km"])[:5]]
        w(f"The five shortest things uploaded as a {noun}:"); [w("  " + row(a)) for a in sorted(M, key=lambda a: a["km"])[:5]]
    if len(steady) >= 5:
        w(""); w("PACE (steady " + nouns + " only: no long pauses)")
        sv = sorted(speed(a) for a in steady)
        if len(sv) >= 8:
            a1, a2, a3 = st.quantiles(sv, n=4); lo_q, hi_q = (min(a1, a3), max(a1, a3))
            w(f"Typical: {fmt_speed(a2)}. Half of them were between {fmt_speed(lo_q)} and {fmt_speed(hi_q)}." + ("" if ride else f" {clock(a2)}/km is {round(a2 * 10 / 60)}-minute 10K pace."))
        w("The eight fastest:"); [w("  " + row(a)) for a in sorted(steady, key=rank)[:8]]
        w("The five slowest:"); [w("  " + row(a)) for a in sorted(steady, key=rank)[-5:]]
        slow = [a for a in M if a["km"] >= 1 and not ride and a["moving"] / a["km"] > 480]
        if slow: w(f"Uploaded as a {noun} at walking pace (slower than 8:00/km):"); [w("  " + row(a)) for a in slow[:6]]
    stood_all = sum(a["stood"] for a in proper if a["stood"] <= limit)
    if stood_all > 1800:
        w(""); w("STANDING STILL (watch stopped mid-session)")
        w(f"Total across the year: {hours_words(stood_all)}. The eight sessions with the most time stopped:")
        [w("  " + row(a) + f" | stopped {round(a['stood'] / 60)} min") for a in sorted([a for a in proper if a["stood"] <= limit], key=lambda a: -a["stood"])[:8]]
        if slot and len(slot) >= 5:
            rest = [a for a in Y if a not in slot]
            w(f"There is a regular session where this happens: {len(slot)} {slot_name or 'recurring'} sessions. In total they were there {hours_words(sum(a['elapsed'] for a in slot))}, moving {hours_words(sum(a['moving'] for a in slot))}, stopped {hours_words(sum(a['stood'] for a in slot))}. "
              f"Distance at those sessions: {round(sum(a['km'] for a in slot))} km. Kudos per session: {avgk(slot):.1f}, against {avgk(rest):.1f} for everything else they post.")
            ts = list(dict.fromkeys(a["title"] for a in slot if a["title"] and not DEFAULT.match(a["title"])))[:8]
            if ts: w("Titles they gave those sessions: " + ", ".join(q(x) for x in ts) + ".")
    whr = [a for a in Y if a["hr"]]
    w(""); w("HEART RATE")
    if len(whr) >= 3:
        hv = sorted(a["hr"] for a in whr)
        w(f"{len(whr)} uploads have heart rate. Typical {round(st.median(hv))} bpm, lowest {round(hv[0])}, highest {round(hv[-1])}.")
        w("Highest average heart rate:"); [w("  " + row(a)) for a in sorted(whr, key=lambda a: -a["hr"])[:5]]
        w("Lowest:"); [w("  " + row(a)) for a in sorted(whr, key=lambda a: a["hr"])[:3]]
    else:
        w(f"Only {len(whr)} uploads carry heart rate, so there is not enough to say anything about it." if whr else "No heart rate in the data.")
    if kud:
        w(""); w("KUDOS")
        w(f"{kud} in total, {kud / len(Y):.1f} per upload. {zero} of {len(Y)} uploads got none. By kind: proper {nouns} {avgk(proper):.1f}, short uploads {avgk(short):.1f}, gym {avgk(gym):.1f}, everything else {avgk(other):.1f}.")
        w("Most kudos:"); [w("  " + row(a)) for a in sorted(Y, key=lambda a: -a["kudos"])[:8]]
        wr = [a for a in Y if a not in dflt and a["title"]]
        if wr: w("Titles they wrote that got the fewest kudos:"); [w("  " + row(a)) for a in sorted(wr, key=lambda a: a["kudos"])[:5]]
    w(""); w("TITLES")
    w(f"{len(dflt)} of {len(Y)} uploads still have the title Strava gave them ({round(len(dflt) / len(Y) * 100)}%). Every title they wrote themselves, in date order:")
    [w("  " + row(a)) for a in [a for a in Y if a not in dflt][:150]]
    words = collections.Counter(x for a in Y if a not in dflt for x in set(re.findall(r"[a-z]{4,}", a["title"].lower())))
    rep_w = [f"{x} ({n})" for x, n in words.most_common(12) if n >= 3]
    if rep_w: w("Words that keep coming up in their titles: " + ", ".join(rep_w) + ".")
    sp_groups = collections.defaultdict(set)
    for a in Y:
        if a not in dflt:
            for x in re.findall(r"[A-Za-z][A-Za-z ]{3,}", a["title"]):
                sp_groups[re.sub(r"[^a-z]", "", x.lower())].add(x.strip())
    sp_var = [" / ".join(sorted(v)) for k, v in sp_groups.items() if len(v) >= 2 and len(k) >= 5]
    if sp_var: w("The same thing spelt different ways: " + "; ".join(sp_var[:6]) + ".")
    w(""); w("UPLOADING HABITS")
    w(f"{len(short)} uploads under {km_s(thr)} km, adding up to {round(sum(a['km'] for a in short))} km. Days with two or more {noun} uploads: {sum(1 for n in per_day.values() if n >= 2)}. Days with three or more: {triple}.")
    twins = [(a, b) for a, b in zip(Y, Y[1:]) if a["type"] == b["type"] and abs((b["t"] - a["t"]).total_seconds()) < 120 and a["km"] > 0.5 and abs(a["km"] - b["km"]) < 0.1 * a["km"]]
    if twins:
        w("Uploads that look like the same activity posted twice (same start time, about the same distance). Both are counted in the totals, as Strava counts them:")
        [w("  " + row(x)) for pair in twins[:4] for x in pair]
    if gym:
        w(""); w("GYM")
        gh = sum(a["moving"] for a in gym) / 3600; mh = sum(a["moving"] for a in M) / 3600
        w(f"{len(gym)} sessions, {round(gh)} hours, {round(gh / (gh + mh) * 100) if gh + mh else 0}% of training time. Before 6:30 am: {sum(1 for a in gym if (a['t'].hour, a['t'].minute) < (6, 30))}. Titles they wrote: " + (", ".join(q(x) for x in dict.fromkeys(a['title'] for a in gym if a not in dflt and a['title'])) or "none") + ".")
    places = collections.Counter(a["country"] for a in Y if a["country"])
    if places:
        w(""); w("PLACES")
        w("; ".join(f"{c}: {n} uploads, {round(sum(a['km'] for a in M if a['country'] == c))} km, {round(sum(a['elev'] for a in M if a['country'] == c))} m climbed" for c, n in places.most_common()) + ".")
    for f in F:
        if f["id"] == "short": w(""); w("RACE DISTANCES"); w(f["fact"].replace(name + "'s", "Their"))
    w(""); w("CHARTS YOU CAN PUT ON A CARD"); [w(f"  {k}: {v['about']}") for k, v in L.items()]

    defence = []
    if len(steady) >= 16:
        fast = sorted(steady, key=lambda a: rank(a))[:8]; cut = dt.datetime.combine(last - dt.timedelta(days=60), dt.time())
        n = sum(1 for a in fast if a["t"] >= cut)
        if n >= 5:
            defence.append({"label": "Form", "line": f"{n} of your 8 fastest {nouns} came in the last two months."})
    wk_active = len({(a["t"].date() - first).days // 7 for a in Y})
    if wk_active >= 0.8 * math.ceil(weeks):
        defence.append({"label": "Turning up", "line": f"Active in {wk_active} of {math.ceil(weeks)} weeks."})
    if longest:
        defence.append({"label": "Furthest", "line": f"{km_s(longest['km'])} km on {day(longest['t'])}."})
    if proper and len(defence) < 3:
        m = max(months, key=lambda m: sum(a["km"] for a in M if a["t"].month == m))
        defence.append({"label": "Biggest month", "line": f"{MONTHS[m - 1]}, {round(sum(a['km'] for a in M if a['t'].month == m))} km."})

    loader = [f"Reading {len(Y)} upload{'s' if len(Y) != 1 else ''}."]
    if len(M) > 1: loader.append(f"{len(M)} of them say they’re {nouns}.")
    if len(short) >= 5: loader.append(f"{len(short)} of those are under {km_s(thr)} km.")
    loader.append("Right.")
    # ---- the chapters every Wrapped has, in the order a Wrapped tells them: totals, when, biggest, fastest, kudos, titles, the rest ----
    SP = []
    lead = {f["id"]: f for f in F}
    lp2 = [a for a in LM if a["km"] >= thr]
    hours_all = round(sum(a["moving"] for a in Y) / 3600); verb = "rode" if ride else "ran"

    def chap(cid, label, title, stats, chart, fact, nice=None, quote=False, titles=None):
        if chart in L or chart in dots:
            SP.append({"id": cid, "label": label, "title": title, "stats": [s for s in stats if s][:4], "chart_name": chart, "fact": fact, "nice_fact": fact + (" " + nice if nice else ""),
                       "quote": quote, "titles": titles or []})

    if len(proper) >= 3:
        chap("year", "Your year", f"{round(km)} km", [pl(len(proper), noun), f"{hours_all} hours", f"{len(active)} days active"], "km_by_week",
             f"{name} {verb} {round(km)} km this year across {len(proper)} {nouns}, which is {km / weeks:.0f} km a week. They uploaded on {len(active)} of {days} days: {len(Y)} uploads and {hours_all} hours in total.",
             f"Over the same period last year: {round(sum(a['km'] for a in LM))} km across {len(lp2)} {nouns}." if LM else None)
        full_m = [m for m in months if not (m == last.month and last.day < 20)] or months
        bm = max(full_m, key=lambda m: kmm[m - 1]); qm = min(full_m, key=lambda m: kmm[m - 1])
        if len(full_m) >= 3:
            chap("month", "Your biggest month", MONTHS[bm - 1], [f"{round(kmm[bm - 1])} km", f"quietest: {MONTHS[qm - 1]}, {round(kmm[qm - 1])} km"], "km_by_month",
                 f"{name}'s biggest month was {MONTHS[bm - 1]} with {round(kmm[bm - 1])} km. The quietest was {MONTHS[qm - 1]} with {round(kmm[qm - 1])} km. Month by month: "
                 + ", ".join(f"{MON[m - 1]} {round(kmm[m - 1])}" for m in full_m) + ".")
        wdv = [sum(1 for a in proper if a["t"].weekday() == d) for d in range(7)]; td = max(range(7), key=lambda d: wdv[d]); ld = min(range(7), key=lambda d: wdv[d])
        hh = collections.Counter(a["t"].hour for a in proper).most_common(1)[0][0]
        chap("day", "Your day", DAYS[td], [f"{wdv[td]} of {len(proper)} {nouns}", f"{DAYS[ld]}: {wdv[ld]}", f"usually around {hh}:00"], f"{nouns}_by_weekday",
             f"{name}'s {nouns} by day of the week: " + ", ".join(f"{DAYS[d]} {wdv[d]}" for d in range(7)) + f". The most common start time is around {hh}:00."
             + (" " + lead["standing"]["fact"] if "standing" in lead else ""))
        by_len = sorted(proper, key=lambda a: -a["km"]); lg_a = by_len[0]
        chap("longest", f"Your longest {noun}", f"{km_s(lg_a['km'])} km", [day(lg_a["t"]), (f"next longest: {km_s(by_len[1]['km'])} km" if len(by_len) > 1 else None), f"{sum(1 for a in proper if a['km'] >= (50 if ride else 10))} {nouns} of {(50 if ride else 10)} km or more"],
             f"longest_{noun}_by_month",
             f"{name}'s longest {noun} of the year was {km_s(lg_a['km'])} km on {day(lg_a['t'])}, titled {q(lg_a['title'])}." + (f" The next longest was {km_s(by_len[1]['km'])} km." if len(by_len) > 1 else "")
             + f" The average {noun} was {st.mean(a['km'] for a in proper):.1f} km.",
             f"Last year's longest over the same period was {km_s(max(a['km'] for a in lp2))} km." if lp2 else None, titles=[lg_a["title"]])
    if len(steady) >= 8:
        med = st.median(speed(a) for a in steady)
        if bests:
            lab = "10K" if "10K" in bests else list(bests)[0]; bn, tn, bt, tt = bests[lab]
            chap("fastest", "Your fastest", clock(tn), [f"{lab} pace, {day(bn['t'])}", f"typical pace: {fmt_speed(med)}"], "pace_dots",
                 f"The fastest pace {name} held for a {lab} or further was worth {clock(tn)} for the distance, on {day(bn['t'])}, in an upload of {km_s(bn['km'])} km titled {q(bn['title'])}. Their typical steady pace is {fmt_speed(med)}."
                 + (" " + lead["short"]["fact"] if "short" in lead else "") + (" " + lead["pace"]["fact"] if "pace" in lead else ""),
                 f"Last year the same measure was worth {clock(tt)}." if bt else None, titles=[bn["title"]])
        else:
            chap("fastest", "Your speed", fmt_speed(med), ["typical steady " + noun], "pace_dots", f"{name}'s typical steady {noun} is at {fmt_speed(med)}." + (" " + lead["pace"]["fact"] if "pace" in lead else ""))
    if kud and len(Y) >= 10:
        topk = max(Y, key=lambda a: a["kudos"])
        chap("kudos", "Your kudos", f"{kud} kudos", [f"{kud / len(Y):.1f} per upload", f"{zero} uploads got none", f"most on one upload: {topk['kudos']}"], "kudos_by_kind" if "kudos_by_kind" in L else "kudos_by_weekday",
             f"{name} got {kud} kudos this year, {kud / len(Y):.1f} per upload. {zero} of {len(Y)} uploads got none at all. The most on a single upload was {topk['kudos']}, for {q(topk['title'])} on {day(topk['t'])}."
             + (" " + lead["kudos"]["fact"] if "kudos" in lead else ""),
             f"Last year over the same period: {sum(a['kudos'] for a in LY)} kudos on {len(LY)} uploads." if LY else None)
    tc = collections.Counter(a["title"] for a in Y if a["title"]).most_common(3)
    if tc and len(Y) >= 15:
        written = list(dict.fromkeys(a["title"] for a in Y if a not in dflt and a["title"]))
        chap("titles", "Your top title", tc[0][0], [f"used {tc[0][1]} times", f"{len(dflt)} of {len(Y)} left on Strava's default", pl(len(written), "title") + " of your own"], "titled_vs_default" if "titled_vs_default" in L else "uploads_by_kind",
             f"The title {name} used most was {q(tc[0][0])}, {tc[0][1]} times. " + (f"Then {', '.join(q(x) + ' ' + str(n) + ' times' for x, n in tc[1:])}. " if len(tc) > 1 else "")
             + f"{len(dflt)} of {len(Y)} uploads were left on the title Strava gave them." + (f" Titles they wrote themselves include: {', '.join(q(x) for x in written[:8])}." if written else ""),
             quote=True, titles=[tc[0][0]] + written[:8])
    if len(gym) >= 5:
        gh = sum(a["moving"] for a in gym) / 3600; gt = list(dict.fromkeys(a["title"] for a in gym if a["title"] and not DEFAULT.match(a["title"])))[:6]
        chap("gym", "Your other sport", f"{len(gym)} gym sessions", [f"{round(gh)} hours", f"{round(gh / max(1, sum(a['moving'] for a in Y) / 3600) * 100)}% of your training time"], "hours_by_month",
             f"{name} did {len(gym)} gym sessions this year, {round(gh)} hours, which is {round(gh / max(1, sum(a['moving'] for a in Y) / 3600) * 100)}% of all their training time, alongside {km / weeks:.0f} km a week of {doing}."
             + (f" Gym titles include: {', '.join(q(x) for x in gt)}." if gt else ""),
             f"Last year over the same period: {sum(1 for a in LY if a['type'] in GYM)} gym sessions." if LY else None, titles=gt)
    if len(Y) >= 15 and (short or len(Y) > len(proper) * 1.3):
        sm = min(M, key=lambda a: a["km"]) if M else None; multi2 = sum(1 for v in collections.Counter(a["t"].date() for a in M).values() if v >= 2)
        chap("uploads", "Your uploads", f"{len(Y)} uploads", [f"{len(short)} under {km_s(thr)} km", (f"shortest: {dist(sm)}" if sm else None), f"{multi2} days with two or more"], "uploads_by_kind",
             f"{name} made {len(Y)} uploads this year. {len(short)} of them are {nouns} under {km_s(thr)} km, such as warm-ups and cool-downs." + (f" The shortest thing uploaded as a {noun} was {dist(sm)} long, on {day(sm['t'])}, and it got {sm['kudos']} kudos." if sm else "")
             + f" On {multi2} days they uploaded two or more {nouns}.")

    # ---- their Strava type: a name put together from the words runners and riders really use, one part for each habit the data shows ----
    adj = []
    if "fraud" in lead or "easy_hr" in lead: adj.append("easy-day-lying")
    if len(short) >= max(8, 0.12 * len(Y)): adj.append("warm-up-logging")
    if "pace" in lead: adj.append("one-paced")
    if "short" in lead: adj.append("short-measuring")
    if len(dflt) >= 0.75 * len(Y) and len(Y) >= 30: adj.append("never-titled")
    if "gap" in lead: adj.append("part-time")
    if zero >= 0.4 * len(Y) and len(Y) >= 30: adj.append("kudos-starved")
    wk = km / weeks
    if len(gym) >= 20 and sum(a["moving"] for a in gym) >= 0.35 * max(1, sum(a["moving"] for a in Y)): noun_t = "hybrid rockstar"
    elif "kudos" in lead and slot and len(paused) >= 6 and slot_name: noun_t = f"{DAYS[slot[0]['t'].weekday()]} merchant"
    elif ride: noun_t = "cafe rider" if wk < 100 else "mileage bore"
    else: noun_t = "hobby jogger" if wk < 40 else ("club runner" if wk < 80 else "mileage bore")
    type_name = "The " + (", ".join(adj[:2]) + " " if adj else "") + noun_t

    # ---- the harsh lines. Claude does not write these. Each one was written and approved by a real reader, and is used only when this
    # ---- person's data passes the test that makes every word of it true. Where nothing passes, the card shows the numbers and no line.
    R = {}
    who = {"M": ("man", "blokes"), "F": ("woman", "women")}.get((sex or "").upper()[:1], ("person", "people"))
    words = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten", 20: "twenty", 50: "fifty"}
    sport_people = "cyclists" if ride else "runners"
    R["cover"] = (f"People who post their Strava Wrapped are the reason everyone hates {sport_people}. Nobody you know cares about your {doing}, "
                  f"and you’re insufferable for thinking they want a slideshow of it.")
    pw = km / weeks
    # bang average and posting to nobody: modest volume, lots of warm-ups posted, a quarter or more of uploads ignored
    if not ride and 8 <= pw <= 40 and len(short) >= 10 and kud and zero >= 0.25 * len(Y):
        R["year"] = ("Bang average", f"You’re a bang average runner doing {round(pw)} km a week, and you post every warm-up as if someone’s waiting for it. "
                     f"Literally no one cares. {zero} of your uploads this year got nothing at all.")
    if ride and 40 <= pw <= 150 and kud and zero >= 0.25 * len(Y):
        R["year"] = ("Bang average", f"You’re a bang average rider doing {round(pw)} km a week, and you post every ride as if someone’s waiting for it. "
                     f"Literally no one cares. {zero} of your uploads this year got nothing at all.")
    # standing about at the one session people like: needs the stopped time, and that session's kudos at least double everything else
    if "standing" in lead and slot and kud and avgk(slot) >= 2 * avgk([a for a in Y if a not in slot]):
        stood = sum(a["stood"] for a in slot); dname = DAYS[slot[0]["t"].weekday()]
        # it is a track session if they call it track, or if their titles are track reps (300m, 10x 400m, 2x150)
        stt = [a["title"] for a in slot if a["title"]]
        reps = re.compile(r"\btrack\b|\b\d+ ?x ?\(?\s*[1-9]\d{2}\b|\b[1-9]\d{2} ?m\b", re.I)
        track = any(re.search(r"\btrack\b", x, re.I) for x in stt) or sum(1 for x in stt if reps.search(x)) >= 3
        place = "track" if track else f"your {dname} session"
        R["day"] = ("Laziest at track" if track else "Laziest at the session", f"You’re the laziest {who[0]} at {place}. It’s the only place anyone likes you, so you stand there as long as you can, "
                    f"and this year that added up to {hours_words(stood)} of standing still.")
        if avgk(slot) >= 3 * avgk([a for a in Y if a not in slot]):
            R["kudos"] = ("Pity kudos", f"The kudos you get on a {dname} is pity kudos from the people stood next to you at {'track' if track else 'that session'}. "
                          f"The rest of the week you’re posting to nobody, and no one would notice if you stopped.")
    # a hard run given a soft title: their longest, a PB, or among their fastest
    if fraud:
        a = fraud; b = band(a)
        tl = a["title"].strip().lower()
        what = tl if len(tl.split()) <= 3 and SOFT.search(tl) else "an easy run"
        if b and not ride:
            same = [x for x in acts if x["type"] in MAIN and b[2] <= x["km"] <= b[3]]
            pb = len(same) >= 2 and a["elapsed"] == min(x["elapsed"] for x in same)
            thing = f"a {b[0]}{' PB' if pb else ''}"
            slow = {"5K": 19 * 60, "10K": 40 * 60, "half marathon": 88 * 60, "marathon": 190 * 60}.get(b[0])
            tm = clock(a["elapsed"]); tm_say = tm[:-3] if tm.count(":") == 2 else tm
            tail = f", and a {tm_say} isn’t quick enough to be that smug about" if slow and a["elapsed"] > slow else ""
        else:
            thing = f"a {km_s(a['km'])} km {noun}"; tail = ""
        hr_bit = f" at {round(a['hr'])} bpm" if a["hr"] else ""
        art = "an" if what[:1] in "aeiou" else "a"
        what_s = what if what.startswith(("a ", "an ")) else f"{art} {what}"
        R["fraud"] = ("Sandbagger", f"You’re a humblebragging liar, because {thing}{hr_bit} is not {what_s}{tail}.")
    # one speed: the middle half of their steady runs within 45 seconds per km, and both soft and hard titles exist
    if "pace" in lead and not ride:
        q1, med, q3 = st.quantiles([speed(a) for a in steady], n=4)
        HARD = re.compile(r"\b(interval|intervals|tempo|threshold|hard|race|reps|fartlek|progressive|\d+ ?x ?\d+|\d+m)\b", re.I)
        has_soft = any(SOFT.search(a["title"]) for a in steady); has_hard = any(HARD.search(a["title"]) for a in proper)
        mins = med / 60
        pace_w = f"{words.get(round(mins), round(mins))}-minute" if abs(mins - round(mins)) <= 0.25 else clock(med)
        if med >= 270:
            if has_soft and has_hard:
                R["pace"] = ("One-paced", f"You call some runs easy and some runs hard, but they’re all the same {pace_w} k’s, because you’ve only got one speed and it’s a slow one.")
            else:
                R["pace"] = ("One-paced", f"Every run you do is the same {pace_w} k’s, because you’ve only got one speed and it’s a slow one.")
    # the gym taking over
    gsh = sum(a["moving"] for a in gym) / max(1, sum(a["moving"] for a in gym) + sum(a["moving"] for a in M))
    if len(gym) >= 30 and gsh >= 0.35:
        R["gym"] = ("Hybrid rockstar", f"You’ve turned into a hybrid rockstar, which is what {who[1]} call themselves when they’re not good enough at {doing} or lifting to pick one.")
    # the tiny upload that nobody liked
    if M:
        tn = min(M, key=lambda a: a["km"])
        if tn["km"] < 0.1 and tn["kudos"] == 0 and len(Y) >= 20:
            m = round(tn["km"] * 1000)
            msay = words.get(m, str(m)) if m > 0 else "zero"
            R["uploads"] = ("Kudos merchant" if len(Y) / weeks >= 3 and len(short) >= 10 else "Attention seeking", f"You’re so desperate for attention that you once uploaded a {msay} metre {noun}, and it still didn’t get any kudos.")
    # the race that came up short
    if "short" in lead and not ride:
        cs = [(rank(a), lab, full, a) for lab, full in (("5K", 5.0), ("10K", 10.0), ("half marathon", 21.0975), ("marathon", 42.195))
              for a in steady if full * 0.98 <= a["km"] < full - 0.005 and rank(a) <= 0.15]
        if cs:
            _, lab, full, a = min(cs, key=lambda c: c[0])
            pace_a = a["moving"] / a["km"]
            beaten = any(x["type"] in MAIN and x["km"] >= full and x["moving"] / x["km"] < pace_a for x in acts)
            said = {"5K": "5K", "10K": "10K", "half marathon": "a half marathon", "marathon": "a marathon"}[lab]
            R["short"] = ("Short measure", (f"Your {lab} PB doesn’t count, because you didn’t run {said}." if not beaten else
                                            f"Your best {lab} of the year doesn’t count, because you didn’t run {said}."))
    roasts = {k: v for k, v in R.items() if k != "cover"}

    # cover angles: plain facts about this person that a cover line could be built on. Three are drawn at random at 'start'.
    A = []; ang = lambda cond, s: A.append(s) if cond else None
    n_up = len(Y); per_up = kud / n_up if n_up else 0
    ang(n_up >= 20, f"They made {n_up} uploads this year and are about to post a summary of all of them.")
    ang(zero >= 5, f"{zero} of their {n_up} uploads got no kudos at all, and they have made a slideshow that includes them.")
    ang(n_up >= 20, f"They average {per_up:.1f} kudos per upload, which is how many people were interested the first time.")
    ang(len(proper) >= 5, f"They {'ride' if ride else 'run'} {km / weeks:.0f} km a week and think that needs a Wrapped.")
    ang(len(proper) >= 5, f"Their whole year of {doing} is {round(km)} km, and they are presenting it to people as an achievement.")
    if len(steady) >= 5: A.append(f"Their typical {'speed' if ride else 'pace'} is {fmt_speed(st.median(speed(a) for a in steady))}, and they are about to show it to everyone they know.")
    ang(len(short) >= 5, f"{len(short)} of their uploads are under {km_s(thr)} km, and every one of them is counted in the Wrapped.")
    ang(len(dflt) >= 10, f"They could not be bothered to title {len(dflt)} of their {n_up} uploads, but they have found the time to make a Wrapped.")
    ang(longest is not None, f"Their longest {noun} of the year was {km_s(longest['km'])} km." if longest else "")
    ang(len(active) >= 10, f"They uploaded on {len(active)} of {days} days this year, so everyone who follows them has already seen all of this.")
    ang(len(gym) >= 10, f"{len(gym)} of their uploads are gym sessions with no distance, no route and nothing to look at.")
    ang(n_up >= 20, f"They spent {round(sum(a['moving'] for a in Y) / 3600)} hours training this year and want people to spend more time looking at it.")
    ang(bool(Y), f"Their most popular upload of the year got {max(a['kudos'] for a in Y)} kudos.")
    multi = collections.Counter(a["t"].date() for a in M); m3 = sum(1 for v in multi.values() if v >= 2)
    ang(m3 >= 5, f"On {m3} days they uploaded two or more {nouns} from the same day, and now there is a summary as well.")
    ang(LY != [] and bool(LY), f"They made {len(LY)} uploads in the same period last year too, and nobody asked for a Wrapped then either.")
    by_m = {m: sum(1 for a in Y if a["t"].month == m) for m in months}
    if by_m:
        bm = max(by_m, key=by_m.get); ang(by_m[bm] >= 15, f"In {MONTHS[bm - 1]} alone they made {by_m[bm]} uploads.")
    ang(True, "Posting a Strava Wrapped means choosing to show people a second time what they scrolled past the first time.")
    ang(True, "A Strava Wrapped is a slideshow about your own exercise that you send to people who did not ask for it.")
    ang(True, "The only person who has looked at every one of their uploads is them.")
    ang(True, "People who post their Strava Wrapped believe the people around them are interested in their training.")
    sections = [s for s in B if s and not s.startswith(" ") and s.split(" (")[0].split(":")[0].isupper() and not s.startswith(("THE WHOLE", "CHARTS", "THIS YEAR"))]
    book = "\n".join(B)
    numbers = sorted(set(NUM.findall(book)) | {x for f in F for x in NUM.findall(json.dumps(f.get("chart") or {}, ensure_ascii=False) + " ".join(f["stats"]) + f["title"])}
                     | {x for v in L.values() for x in NUM.findall(json.dumps(v["spec"] or {}, ensure_ascii=False))})
    return {"name": name, "year": year, "through": f"{last.day} {MON[last.month - 1]}", "sport": doing, "noun": noun,
            "totals": {"uploads": len(Y), "run_km": round(km), "gym": len(gym), "hours": round(sum(a["moving"] for a in Y) / 3600), "kudos": kud, "per_week": round(km / weeks)},
            "loader": loader, "defence": defence[:3], "book": book, "numbers": numbers, "custom": [],
            "charts": {k: v["spec"] for k, v in L.items() if v["spec"]}, "dots": dots, "leads": {f["id"]: f for f in F},
            "daily": {str(d): round(sum(a["km"] for a in M if a["t"].date() == d), 2) for d in sorted({a["t"].date() for a in M})},
            "all_titles": sorted({a["title"] for a in Y if a["title"]}), "angles": A, "spine": SP, "type_name": type_name, "roasts": roasts, "cover_line": R["cover"], "sections": [s.split(" (")[0] for s in sections], "cards": [], "steps": [], "lines": {}, "drafts": {}}


# ---------- the checks ----------
SWEAR = re.compile(r"\b(shit|shite|fuck\w*|bollocks|wank\w*|twat|prick|arse\w*|bastard|crap|piss\w*|dick\w*|cunt)\b", re.I)
STOCK = re.compile(r"\b(let that sink in|plot twist|spoiler alert|main character|touch grass|living rent[- ]free|the audacity|bold of you|respectfully|"
                   r"no notes|chef'?s kiss|iconic|unhinged|we need to talk|make it make sense|it'?s giving|tell me you|not gonna lie|to be fair|honestly|"
                   r"genuinely|in the best way|we see you|we love to see it|energy|vibes?|journey|era\b|somewhere,? a)", re.I)
TAIL = re.compile(r"(\bwhich (is why|means|tells you|shows|explains)\b|\bso really\b|\bin other words\b|\bbasically\b|\banyway[.!]?$|\bthat(['’]?s| is) (why|because)\b)", re.I)
CONTRAST = re.compile(r"\b(isn['’]?t|is not|aren['’]?t|wasn['’]?t|not)\b[^.?!]{0,45}?[,.;]\s*(it['’]?s|it is|that['’]?s|that is|you['’]?re|they['’]?re|it was)\b", re.I)
CONTRAST2 = re.compile(r"\b(that|it|this)['’]?s (an? )?[\w’' -]{2,30}, not (an? )?[\w’' -]{2,30}[.!?]", re.I)
IMAGE = re.compile(r"\byour (strava|feed|profile|account|watch|year) is (an?|like|basically)\b", re.I)
OUTSIDE = re.compile(r"\b(like an?|like the|like someone|like your|as \w+ as an?|about as \w+ as|more \w+ than an?|the \w+ equivalent of|is the strava version of)\b", re.I)
OTHERS = re.compile(r"\b(themselves|theirs|they (are|do|did|were))\W*$", re.I)
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
NUM = re.compile(r"\d+(?:[:.,]\d+)*")


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.?!])\s+", text.strip()) if s.strip()]


def lint(line, step, state):
    """Returns (problems, notes). Problems block the line. Every rule here came from a line a real person rejected."""
    P, N = [], []
    text = line.strip(); sents = sentences(text); words = re.findall(r"[\w’'-]+", text)
    quoted = "".join(re.findall(r"[‘'\"“]([^’'\"”]{2,})[’'\"”]", text))
    if not text:
        return ["The line is empty."], N
    words = text.split()
    if len(words) < 8: P.append("Too short to carry an insult. Say the harsh thing in one or two full sentences.")
    if len(words) > 38: P.append(f"{len(words)} words. Nobody says that much in one go. Cut it down and stop where the insult lands.")
    if len(sents) > 3: P.append("More than three sentences. One is the norm, two at most.")
    nm = (state.get("name") or "").strip()
    if nm and re.search(r"\b" + re.escape(nm) + r"\b", text.replace(quoted, "")): P.append("Leave their name out. You are saying it to their face.")
    harsh_steps = [s for s in state.get("steps", []) if s["kind"] in ("cover", "finding", "verdict")]
    you = lambda s: bool(re.match(r"you\b|you['’]", s.strip().lower()))
    if you(text) and len(harsh_steps) >= 5:
        started = sum(1 for s in harsh_steps if s["id"] != step["id"] and you(state.get("lines", {}).get(s["id"]) or ""))
        if started + 1 > -(-len(harsh_steps) * 6 // 10):
            P.append("Too many of your lines start with 'You'. Start this one with the thing itself: their title, 'Nobody', 'Your ...', 'That ...'.")
    if not re.search(r"\byou('re|r|’re|’ve|'ve|’d|'d)?\b", text, re.I): P.append("It does not address the person. Say it to them: 'You're a ...', 'Your ...'.")
    if "—" in text or "–" in text or ";" in text: P.append("No dashes or semicolons. Write it the way someone would say it.")
    if "!" in text: P.append("No exclamation marks.")
    if EMOJI.search(text.replace(quoted, "")): P.append("No emoji outside one of their own titles.")
    if SWEAR.search(text): P.append("No swearing. 'Literally no one cares' does the same job and can be posted anywhere.")
    m = STOCK.search(text.replace(quoted, ""))
    if m: P.append(f"Stock phrase: '{m.group(0)}'. Say it plainly.")
    lens = [len(re.findall(r"[\w’'-]+", s)) for s in sents]
    if any(n <= 2 for n in lens): P.append("A one or two word sentence. That clipped rhythm is the first thing people spot as machine-written. Join it to the sentence before.")
    if sum(1 for n in lens if n <= 4) >= 2 or any(a <= 5 and b <= 5 for a, b in zip(lens, lens[1:])):
        P.append("Staccato. Two or more short sentences in a row. Write normal sentences that run on the way speech does.")
    glue = re.compile(r"\b(you|your|you’re|you're|you’ve|you've|is|are|was|were|isn’t|isn't|because|so|which|that|but|as if)\b|’s\b|'s\b", re.I)
    for s in sents:
        segs = [x.strip() for x in s.split(",")]
        bare = [x for x in segs[:-1] if 0 < len(x.split()) <= 7 and not glue.search(x)]
        if len(segs) >= 3 and len(bare) >= 2:
            P.append("A list of things they did. A list is a description. Pick the one fact that hurts most and insult them with it."); break
    m = TAIL.search(text)
    if m: P.append(f"Explaining tail: '{m.group(0)}'. Stop where the insult lands. If the second half explains the first half, cut it.")
    if CONTRAST.search(text) and not re.search(r"\bis not a\b[^.]*,\s*and\b", text): P.append("'Not X, it's Y' construction. Say what it is in one go.")
    if re.search(r"\blast year\b|\bthe year before\b", text, re.I): P.append("The harsh version is about this year only. Leave last year out.")
    if re.search(r"\bmate\b", text.replace(quoted, ""), re.I): P.append("Leave 'mate' out. Say the thing itself.")
    if re.search(r",\s*you (absolute |total |complete |utter )?[\w-]+( [\w-]+)?[.!]?$", text.strip(), re.I): P.append("Do not tack the name-calling on the end ('..., you fraud.'). Open with what they are, then give the reason.")
    if "?" in text.replace(quoted, ""): P.append("No questions. Say it as a statement.")
    if CONTRAST2.search(text): P.append("'That's an X, not a Y' is a slogan. Say the plain harsh thing about the person.")
    if IMAGE.search(text): P.append("'Your Strava is a ...' is an invented image. Call the person something, or say the blunt fact.")
    m = OUTSIDE.search(text.replace(quoted, ""))
    if m: P.append(f"Comparison brought in from outside their Strava: '{m.group(0)} ...'. Use their own behaviour. 'As if' followed by something they are doing is fine.")
    for s in sents:
        if re.match(r"(A|An|Even|Somewhere|Meanwhile)\b", s):
            P.append("A sentence about something other than the person ('" + s[:28] + "...'). No outside comparisons and no objects with opinions. Every sentence is about them."); break
        ws = [w.lower() for w in re.findall(r"[A-Za-z]{7,}", s)]
        common = {"someone", "something", "nothing", "anything", "everyone", "because", "running", "session", "sessions", "uploads", "uploaded", "wrapped", "another", "marathon", "tuesday", "wednesday", "thursday", "saturday", "january", "february", "september", "october", "november", "december", "minutes", "kilometres"}
        dup = next((w for w in ws if ws.count(w) > 1 and w not in common), None)
        if dup:
            P.append(f"Wordplay built on repeating '{dup}'. It reads as constructed. Say it once, plainly."); break
    if OTHERS.search(text.rstrip(".?!")): P.append("It ends on other people. The last words should land on the person being roasted.")
    allowed = allowed_numbers(step, state)
    nums = NUM.findall(text.replace(quoted, ""))
    for n in nums:
        if not number_ok(n, allowed):
            P.append(f"The number {n} is not in this card. Only use numbers the card gives you. Nothing made up."); break
    if len(nums) > 2: P.append("Too many numbers. They can already see them on the card. Use one at most.")
    for sid, other in state.get("lines", {}).items():
        if sid != step["id"] and other:
            a, b = other.lower().split()[:3], text.lower().split()[:3]
            if a == b: N.append(f"This opens the same way as your line for '{sid}'. Vary the opening.")
            for phrase in ("literally no one", "no one cares", "nobody cares", "bang average"):
                if phrase in other.lower() and phrase in text.lower(): N.append(f"You already used '{phrase}' on another card.")
    opening = " ".join(text.lower().replace("’", "'").split()[:2])
    if sum(1 for sid, other in state.get("lines", {}).items() if sid != step["id"] and other and " ".join(other.lower().replace("’", "'").split()[:2]) == opening) >= 2:
        P.append(f"Two of your saved lines already open with '{opening} ...'. Open this one differently, or the page reads like a template.")
    if False and step.get("kind") == "finding" and not re.search(r"\byou('re|’re| are)\s+(a|an|the|so)\b|\byour\b|\byou('ve|’ve| have) turned into\b", text, re.I):
        N.append("Most lines that work open by calling the person something ('You're a ...', 'You're the ...') or by going straight at something of theirs ('Your ...').")
    return P, N


# ---------- commands ----------
PRAISE = re.compile(r"\b(amazing|incredible|awesome|crush(ed|ing)?|smash(ed|ing)?|proud|inspiring|inspirational|beast|legend(ary)?|keep it up|well done|great job|"
                    r"good job|unstoppable|impressive|fantastic|brilliant|superb|epic|kudos to you|hats off|you should be|what a year|here'?s to)\b", re.I)
NICE_HINT = {"kudos": "Say it as people liking their running more, or the people they train with backing them. Do not just report a kudos count.",
             "titles": "Find what is good in the titles they did write. Do not tell them to title more of their runs."}
Q_NICE = ("What is the most useful, encouraging and true thing you could tell them about that? Say what the numbers show and what it means for their training. "
          "Be specific and warm. No cheerleading and no praise words. Every card must leave them feeling good about something true. "
          "Do not give advice or tell them what to do better: that belongs only on the last card.")


def lint_nice(line, step, state):
    P, N = [], []
    text = line.strip(); sents = sentences(text); words = re.findall(r"[\w’'-]+", text)
    quoted = "".join(re.findall(r"[‘'\"“]([^’'\"”]{2,})[’'\"”]", text))
    words = text.split()
    if len(words) < 10: P.append("Too short to tell them anything. Say what the numbers show and what it means.")
    if len(words) > 45: P.append(f"{len(words)} words. Cut it to 45 or fewer so it fits on a phone with the chart.")
    if "—" in text or "–" in text or ";" in text: P.append("No dashes or semicolons.")
    if "!" in text: P.append("No exclamation marks. Let the fact do the work.")
    if EMOJI.search(text.replace(quoted, "")): P.append("No emoji outside one of their own titles.")
    m = PRAISE.search(text.replace(quoted, ""))
    if m: P.append(f"Praise word: '{m.group(0)}'. Praise is cheap and reads as machine-written. Tell them the specific thing they did and what it led to.")
    m = STOCK.search(text.replace(quoted, ""))
    if m: P.append(f"Stock phrase: '{m.group(0)}'. Say it plainly.")
    lens = [len(re.findall(r"[\w’'-]+", s)) for s in sents]
    if any(n <= 2 for n in lens) or any(a <= 5 and b <= 5 for a, b in zip(lens, lens[1:])):
        P.append("Staccato. Write normal sentences.")
    if not re.search(r"\byou", text, re.I): P.append("Say it to them as 'you'.")
    allowed = allowed_numbers(step, state)
    for n in NUM.findall(text.replace(quoted, "")):
        if not number_ok(n, allowed):
            P.append(f"The number {n} is not in this card. Only use numbers the card gives you."); break
    return P, N


def allowed_numbers(step, state):
    if step.get("kind") == "nclose":
        return set(state.get("numbers", []))
    return set(NUM.findall(step.get("fact", "") + " " + " ".join(step.get("stats", [])) + " " + str(step.get("title", "")) + " " + json.dumps(state.get("totals", {}))))


def number_ok(n, allowed):
    return n in allowed or any(a.startswith(n + ":") or a.startswith(n + ".") or a.split(".")[0] == n for a in allowed)


def load():
    if not STATE.exists():
        sys.exit("Run 'profile' first.")
    return json.loads(STATE.read_text())


def save(state):
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1))


# ---------- the review every harsh line goes through ----------
# Lines a real person kept and binned when he read a roast of his own Strava. They are the standard a new line is held to.
READER_KEEP = [
    "You’re a bang average runner doing 16 km a week, and you post every warm-up as if someone’s waiting for it. Literally no one cares. 105 of your uploads this year got nothing at all.",
    "You’re the laziest man at track. It’s the only place anyone likes you, so you stand there as long as you can, and this year that added up to 6 hours 11 minutes of standing still.",
    "You’re a humblebragging liar, because a half marathon PB at 157 bpm is not a recovery run, and a 1:49 isn’t quick enough to be that smug about.",
    "You call some runs easy and some runs hard, but they’re all the same five-minute k’s, because you’ve only got one speed and it’s a slow one.",
    "You’ve turned into a hybrid rockstar, which is what blokes call themselves when they’re not good enough at running or lifting to pick one.",
    "Your 10K PB doesn’t count, because you didn’t run 10K.",
    "You’re so desperate for attention that you once uploaded a ten metre run, and it still didn’t get any.",
    "The kudos you get on a Monday is pity kudos from the people stood next to you at track. The rest of the week you’re posting to nobody, and no one would notice if you stopped.",
    "People who post their Strava Wrapped are the reason everyone hates runners. Nobody you know cares about your running, and you’re insufferable for thinking they want a slideshow of it."
]
READER_BIN = [
    "Your most popular upload got 15 kudos. A lost cat poster does better.",
    "Even your own watch would not sign it.",
    "You’re the bloke who’s always between reps. You go to track every Monday and stand near people who are running. You’ve stood still for 6 hours 11 minutes this year.",
    "Hybrid rockstar. 76 gym sessions, a class called Hiibryd, and something you logged as ’Sled practice’. It’s a sled. You push it.",
    "The gym gets half a kudos a session and you’ve posted it 76 times anyway.",
    "8 kudos. Your shake-out before the rugby got 9.",
    "By the 22nd you were pushing a sled at 6:07 in the morning.",
    "Your mates like you on a Monday and ignore you the rest of the week, so really they’re just clapping themselves.",
    "Being average at running wasn’t enough, so you’ve found eight more things to be average at.",
    "You’re a spectator with a watch on.",
    "You were working hard the whole way and that was still the fastest half you ran all year. You called it a recovery run because you know that time is nothing to be proud of and it is the best you have got.",
    "You call yourself a runner and you hardly run. You are in the gym that much because you have given up on getting any faster and you won’t admit it.",
    "People only give you kudos on Mondays because they were stood next to you and it would be rude not to. You post everything else anyway because you are desperate for someone to look, and nobody does.",
    "You couldn’t even be bothered to give them a name, and you still expect people to look.",
    "That was the best you managed all year and you still couldn’t finish it.",
    "Nobody has ever wanted to hear about your ’Sled practice’.",
    "Six hours eleven minutes you’ve spent standing still at track this year, with your watch stopped. You turn up on a Monday for a chat and do a bit of jogging in between.",
    "You’ve posted 46 warm-ups and cool-downs like they’re actual runs, and one of them was ten metres. No wonder 105 of your uploads got nothing, people have given up looking."
]
HARSH = ("cover", "finding", "verdict")
HOW = ("Each one has to make a different point about them. Next to each put a number between 0 and 1 for how likely a typical person would be to come out with that exact point.\n"
       "At least half must be ones you rate below 0.10: points most people would not think to make, but that are obviously true once somebody says them.\n"
       "For every one of them:\n"
       "  - Harsh comes first. Call them what they are, outright, and give the one plain reason. A wry observation that is not an insult is not what this is.\n"
       "  - It must stand on its own. Someone who has not seen the card should understand it, so no 'it' or 'that' pointing at the card.\n"
       "  - Say it the way it would come out of your mouth, to their face, with contractions. One or two sentences. A second, shorter dig after the first is good. No questions.\n"
       "  - It has to make sense from the facts alone. Do not invent an event or a detail. If you give a reason, it must be the first reason anyone would assume.\n"
       "  - Do not read the numbers back. They are on the card. Use one at most. Do not use their name.\n"
       "  - The banter list in SKILL.md has the words people really call each other. Use one where it fits. Never force one in.")
KEEPS = ("What his marks show he keeps: a line that stands on its own, calls the person something outright (lazy, a liar, desperate, bang average),\n"
         "gives one plain reason, uses contractions, and is said to their face.\n"
         "What his marks show he bins: a line that needs the card to make sense ('That was...', 'It was...'); one that leads with or hinges on a statistic;\n"
         "a metaphor or comparison; a question; a nitpick that is not harsh (a spelling, a small oddity); a funny observation that is not an insult;\n"
         "an invented motive; fragments; 'not X, you're Y'; 'mate'; name-calling tacked on the end; several facts stacked up; anything stiff or over-explained.")


def current(state):
    return next((s for s in state["steps"] if s["id"] not in state["lines"]), None)


def harsh_done(state):
    hs = [s for s in state["steps"] if s["kind"] in HARSH]
    return bool(hs) and all(s["id"] in state["lines"] for s in hs)


def tok(s):
    return set(re.findall(r"[a-z0-9’']+", s.lower()))


def alike(a, b):
    return len(tok(a) & tok(b)) / max(1, len(tok(a) | tok(b)))


def formula_groups(state):
    """Lines on the page that are built the same way as each other. More than two in a group reads as a template."""
    hs = [(s["id"], state["lines"][s["id"]]) for s in state["steps"] if s["kind"] in HARSH and state["lines"].get(s["id"])]
    low = lambda x: x.lower().replace("’", "'")
    tests = {"start with the same two words": lambda x: " ".join(low(x).split()[:2]),
             "are built 'you ... because you ...'": lambda x: "y" if re.search(r"\byou\b.*\bbecause you", low(x)) else None,
             "lean on 'nobody' or 'no one'": lambda x: "y" if re.search(r"\b(nobody|no one|no-one)\b", low(x)) else None,
             "are built 'you ..., and you ...'": lambda x: "y" if re.match(r"you\b[^.]*,? and you\b", low(x)) else None,
             "end by saying they are slow or not good": lambda x: "y" if re.search(r"\b(slow|not (that |very )?(quick|fast|good)|bang average|average)\W*$", low(x)) else None}
    out = []
    for name, fn in tests.items():
        groups = {}
        for sid, line in hs:
            k = fn(line)
            if k: groups.setdefault(k, []).append(sid)
        out += [(name, ids) for ids in groups.values() if len(ids) >= 3]
    return out


def show(state):
    if not state["steps"]:
        print("Nothing to write yet. Run 'start' first."); return
    step = current(state)
    if step and step["kind"] not in HARSH and harsh_done(state) and not state.get("reviewed"):
        step = None
    if harsh_done(state) and not state.get("reviewed") and (not step or step["kind"] not in HARSH):
        print("\n=== LAST REVIEW OF THE HARSH VERSION: IS ANY OF IT AI SLOP? ===\n")
        print("These are the harsh lines in the order the person will see them. Read them one after another, out loud.\n")
        for s in state["steps"]:
            if s["kind"] in HARSH:
                print(f"  [{s['id']}] {state['lines'][s['id']]}\n")
        for name, ids in formula_groups(state):
            print(f"  The script found a pattern: {', '.join(ids)} {name}. No more than two of those can stay.")
        print("\nA line is SLOP if any one of these is true:")
        print("  formulaic    it is built the same way as another line on this page")
        print("  descriptive  it says what they did, when it should say something about them")
        print("  unfunny      nobody would laugh, or wince")
        print("  written      a normal person would not say it like that out loud")
        print("\nMark every line:  python court.py review " + " ".join(f"{s['id']}=OK" for s in state["steps"] if s["kind"] in HARSH)[:60] + " ...   (OK or SLOP for each id)")
        print("SLOP cards are taken off the page. A SLOP cover or last line is written again.")
        return
    if not step:
        print("Every card has a line and the review is done. Now run: python court.py render court.html"); return
    i = state["steps"].index(step) + 1; kind = step["kind"]
    if kind in HARSH and step.get("cands"):
        print(f"\n=== {i} of {len(state['steps'])}: REVIEW BEFORE ANYTHING GOES ON THE PAGE ===\n")
        print("A real person read a roast of his own Strava and marked every line. He bins far more than he keeps.")
        print("He bins anything formulaic, descriptive, unfunny, made up, or that sounds written by a machine.\n")
        print("Lines he kept:"); [print("  KEEP  " + x) for x in READER_KEEP]
        print("\nLines he binned:"); [print("  BIN   " + x) for x in READER_BIN]
        print("\nYours:")
        for n, c in enumerate(step["cands"], 1):
            print(f"  {n}. {c['line']}")
        print("\n" + KEEPS)
        print("\nMark each of yours the way he would. Be as hard on them as he is. Do not copy his kept lines: they are about someone else.")
        print("  python court.py mark " + " ".join("B" for _ in step["cands"]) + "      (K for keep, B for bin, in order. At most two K.)")
        return
    head = {"cover": "THE COVER", "verdict": "THE LAST PAGE: " + state.get("type_name", ""), "nclose": "THE LAST LINE (nice)"}.get(kind, ("" if kind == "finding" else "NICE: ") + step.get("label", "") + " | " + str(step.get("title", "")))
    print(f"\n=== {i} of {len(state['steps'])}: {head} ===\n")
    if kind in HARSH:
        if kind == "finding":
            print("On the card already: " + " | ".join([str(step["title"])] + step.get("stats", [])))
        print(step["fact"])
        if step.get("noticed"): print("What you noticed: " + step["noticed"])
        if step.get("titles"): print("Their own titles, word for word: " + ", ".join(q(t) for t in step["titles"]))
        need = "" if step.get("noticed") or kind != "finding" else '--noticed "one plain sentence, no numbers, saying what you notice about them here" '
        print("\n" + {"cover": "Give six different things you might say to the face of someone who is about to post their Strava Wrapped.",
                       "verdict": "Give six different last things you might say to their face about their year as a whole. None may repeat a line already on the page.",
                       "finding": "Give six different things you might say to their face about this."}[kind])
        print(HOW)
        print(f"\nOne command:\n  python court.py say {need}\"[0.30] the first\" \"[0.06] the second\" \"[0.04] the third\" ...")
        if kind == "finding":
            print("If there is nothing harsh to say about this that makes sense:  python court.py skip")
        return
    print(step["fact"])
    if step.get("titles"): print("\nTheir own titles, word for word: " + ", ".join(q(t) for t in step["titles"]))
    print("\n" + {"nclose": "What is the one thing you would tell them to do next year, based on everything you have seen? Give one clear piece of advice and the number it rests on.", "nice": Q_NICE}[kind])
    print("\nAnswer this one card only. Write it to them as 'you'. Then run:  python court.py write \"your line\"")


def cmd_profile(args):
    raw = json.loads(pathlib.Path(args.file).read_text())
    todo, done, total = hr_targets(raw, args.year)
    if total and todo and not args.no_hr:
        sys.exit(f"Heart rate is missing on {len(todo)} of the {total} activities that need it. Strava's activity list leaves it out, "
                 "so it has to be fetched per activity. Run:  python court.py hr activities.json   for the list of ids and how to fetch them. "
                 "Only if the connector truly cannot return heart rate, run profile again with --no-hr.")
    state = analyse(raw, args.name, args.year, args.sex)
    save(state)
    print(state["book"])
    print("\n" + "=" * 70)
    print("That is their whole year. Read all of it before you choose anything.")
    import random
    secs = state.get("sections", [])
    if len(secs) >= 4:
        first = random.sample(secs, 3); state["look_first"] = first; save(state)
        print("So that no two Wrappeds come out the same, three sections have been drawn at random for this one: " + ", ".join(first) + ".")
        print("Look hardest at those. If there is something worth a card in them, use it ahead of the obvious things.")
    print("The Wrapped already has its chapters: " + ", ".join(c["label"] for c in state.get("spine", [])) + ", and a last page with their Strava type.")
    print("Next: if something in their year stands out that those chapters will not cover, add it with 'card' (two at most). Then run 'start'.")


def cmd_fact(args):
    state = load()
    state["custom"].append({"label": args.label, "value": args.value}); state["numbers"] = sorted(set(state["numbers"]) | set(NUM.findall(args.value)))
    save(state); print(f"Recorded: {args.label} = {args.value}. Only record numbers you computed from activities.json with code.")


def build_chart(state, name, marks):
    if not name:
        return None
    if name.startswith("days_before:"):
        try:
            d0 = dt.date.fromisoformat(name.split(":", 1)[1])
        except ValueError:
            sys.exit("Use days_before:YYYY-MM-DD.")
        days_ = [d0 - dt.timedelta(days=k) for k in range(7, -1, -1)]; vals = [state["daily"].get(str(d), 0) for d in days_]
        return {"type": "bars", "items": [{"l": d.strftime("%a")[0], "v": v, "hi": d == d0, "show": f"{km_s(v)} km", "t": f"{d.day} {MON[d.month - 1]}: {km_s(v)} km"} for d, v in zip(days_, vals)]}
    if name in state["dots"]:
        d = state["dots"][name]; spec = json.loads(json.dumps(d["spec"])); spec["marks"] = []
        mid = (spec["min"] + spec["max"]) / 2
        for i, mk in enumerate(marks[:3]):
            hit = next((k for k in d["by"] if k.lower() == mk.lower()), None) or next((k for k in d["by"] if mk.lower() in k.lower()), None)
            if not hit:
                sys.exit(f"--mark '{mk}' does not match a title on this chart. Titles you can mark include: " + ", ".join(list(d["by"])[:25]))
            spec["marks"].append({"v": d["by"][hit], "l": q(hit)[:22], "row": i, "anchor": "end" if d["by"][hit] > mid else "start"})
        return spec
    if name in state["charts"]:
        return state["charts"][name]
    sys.exit(f"No chart called '{name}'. Charts: " + ", ".join(list(state["charts"]) + list(state["dots"]) + ["days_before:YYYY-MM-DD"]))


def cmd_card(args):
    state = load()
    if state["steps"]:
        sys.exit("Writing has already started. Run 'profile' again to choose different cards.")
    mode = "nice" if args.nice else "harsh"
    if mode == "harsh":
        sys.exit("The harsh version is built by the script from approved lines. Extra cards can only be added to the nice version, with --nice.")
    lead = state["leads"].get(args.lead) if args.lead else None
    if args.lead and not lead:
        sys.exit("No such id. Ids: " + ", ".join(state["leads"]))
    label = args.label or (lead and lead["charge"]); title = args.title or (lead and lead["title"]); fact = args.fact or (lead and lead["fact"])
    stats = [s.strip() for s in args.stats.split("|") if s.strip()] if args.stats else (lead["stats"] if lead else [])
    if not (label and title and fact):
        sys.exit("A card needs --label, --title and --fact (or --noticed ID to start from something the script noticed).")
    chart = build_chart(state, args.chart, args.mark or []) if args.chart else (lead.get("chart") if lead else None)
    P = []
    if len(fact.split()) < 12: P.append("The fact is too thin. State plainly what they did, with the numbers, in a sentence or two.")
    if len(title) > 46: P.append("The title is the giant text on the card. Keep it under 46 characters: a number with its unit, or one of their titles.")
    if len(stats) > 4: P.append("At most four supporting stats.")
    known = set(state["numbers"])
    for n in NUM.findall(title + " " + " ".join(stats) + " " + fact):
        if not number_ok(n, known):
            P.append(f"The number {n} is not in their data book. If you worked it out with code from activities.json, record it first: python court.py fact \"what it is\" \"{n}\". Never estimate."); break
    if mode == "harsh":
        nt = (args.noticed or "").strip()
        if not nt: P.append("A harsh card needs --noticed: one plain sentence saying what you noticed about them, the way you would tell a friend, with no numbers in it. For example: \"They only get kudos when the people they ran with are there to give it.\"")
        elif re.search(r"\d", nt): P.append("--noticed has a number in it. Say what you noticed in plain words. The numbers are already on the card.")
        elif not 5 <= len(nt.split()) <= 30: P.append("--noticed should be one plain sentence, between 5 and 30 words.")
    if mode == "harsh" and re.search(r"\blast year\b|\bthe year before\b|\b" + str(state["year"] - 1) + r"\b", " ".join([title, fact] + stats), re.I):
        P.append("The harsh version is about this year only. It is a year's Wrapped. Keep last year for the nice version and build this card on something from this year.")
    mine = [c for c in state["cards"] if c["mode"] == mode]
    if len(mine) >= 2: P.append("Two extra cards is the limit for one version. The Wrapped already has its own chapters.")
    if any(c["title"] == title for c in mine): P.append("You already have a card with that title in this version. Two cards must not make the same point.")
    if args.chart and any(c.get("chart_name") == args.chart and not args.chart.startswith("days_before") for c in mine): P.append(f"You already used the chart '{args.chart}' in this version. Each card needs a different chart.")
    if not chart: P.append("Every card needs a chart. Pick one from the list at the end of the profile with --chart.")
    if P:
        print("NOT ADDED.\n"); [print("  - " + x) for x in P]; sys.exit(1)
    titles = [x for x in state["all_titles"] if x and (x in fact or x == title) and not DEFAULT.match(x)]
    cid = ("n" if mode == "nice" else "h") + str(len(mine) + 1)
    state["cards"].append({"id": cid, "mode": mode, "label": label, "title": title, "quote": bool(args.quote or (lead and lead.get("quote") and not args.title)), "stats": stats,
                           "chart": chart, "chart_name": args.chart or "", "fact": fact, "titles": titles, "noticed": (args.noticed or "").strip()})
    save(state)
    print(f"Added {mode} card {len(mine) + 1}: {label} | {title}")


def cmd_cards(args):
    state = load()
    for c in state["cards"]:
        print(f"{c['id']} [{c['mode']}] {c['label']} | {c['title']} | {c.get('chart_name')} | {c['fact'][:90]}")
    if args.drop:
        state["cards"] = [c for c in state["cards"] if c["id"] != args.drop]; save(state); print("Dropped " + args.drop + ". Ids may now have gaps, which is fine.")


def cmd_start(args):
    state = load()
    if state["steps"]:
        show(state); return
    T = state["totals"]; name = state["name"]
    spine = state.get("spine", []); R = dict(state.get("roasts", {})); leads = state.get("leads", {})
    nice_extra = [c for c in state["cards"] if c["mode"] == "nice"]
    if not spine:
        sys.exit("There is not enough in their year for a Wrapped.")
    # which approved line goes on which chapter; any line left over gets its own card after the chapters
    home = {"year": "year", "day": "day", "kudos": "kudos", "gym": "gym", "uploads": "uploads"}
    ids = {c["id"] for c in spine}
    if "short" in R and "fastest" in ids: home["short"] = "fastest"
    elif "pace" in R and "fastest" in ids: home["pace"] = "fastest"
    if "fraud" in R and "longest" in ids and leads.get("fraud", {}).get("title") and any(c["id"] == "longest" and leads["fraud"]["title"] in c.get("titles", []) for c in spine):
        home["fraud"] = "longest"
    on = {home[k]: k for k in R if k in home and home[k] in ids}
    steps = [{"id": "cover", "kind": "cover", "titles": [], "fact": ""}]
    lines = {"cover": state["cover_line"]}
    for c in spine:
        chart_name = c["chart_name"]
        k = on.get(c["id"])
        if c["id"] == "fastest" and k == "short" and "short_of_distance" in state["charts"]: chart_name = "short_of_distance"
        sid = "c_" + c["id"]
        if not k:
            continue
        steps.append({"id": sid, "kind": "finding", "label": R[k][0] if k else c["label"], "title": c["title"], "quote": c["quote"], "stats": c["stats"],
                      "chart": build_chart(state, chart_name, []), "fact": c["fact"], "titles": c["titles"]})
        lines[sid] = R[k][1] if k else ""
    used = set(on.values())
    for k, (lab, line) in R.items():
        if k in used: continue
        f = leads.get(k)
        if not f or not f.get("chart"): continue
        sid = "r_" + k
        steps.append({"id": sid, "kind": "finding", "label": lab, "title": f["title"], "quote": f.get("quote", False), "stats": f["stats"], "chart": f["chart"], "fact": f["fact"], "titles": f.get("titles", [])})
        lines[sid] = line
    steps.append({"id": "verdict", "kind": "verdict", "titles": [], "fact": ""})
    for c in spine:
        steps.append({"id": "n_" + c["id"], "kind": "nice", "label": c["label"], "title": c["title"], "quote": c["quote"], "stats": c["stats"], "chart": build_chart(state, c["chart_name"], []),
                      "fact": c["nice_fact"] + ("\n" + NICE_HINT[c["id"]] if c["id"] in NICE_HINT else ""), "titles": c["titles"]})
    steps += [dict(c, kind="nice") for c in nice_extra]
    steps.append({"id": "nclose", "kind": "nclose", "titles": [], "fact": f"{name}'s whole year: {T['run_km']} km, {T['per_week']} km a week, {T['uploads']} uploads" + (f", {T['gym']} gym sessions" if T["gym"] else "")
                  + ". You have been through every card of the nice version."})
    lines["verdict"] = ""
    state["steps"] = steps; state["lines"] = lines; state["reviewed"] = True; save(state)
    n_l = sum(1 for s in steps if s["kind"] == "finding" and lines.get(s["id"]))
    print(f"The harsh version is built: {sum(1 for s in steps if s['kind'] == 'finding')} cards, {n_l} of them with a line. You do not write any harsh lines.")
    print("Now write the nice version, one card at a time.")
    show(state)


def log(entry):
    with open("court_log.jsonl", "a") as f:      # every attempt, kept or not, so the run can be reviewed afterwards
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def curly(raw):
    raw = raw.strip()
    return raw if "‘" in raw or "’" in raw else re.sub(r"(^|[\s(])'", r"\1‘", raw).replace("'", "’")


def cmd_say(args):
    state = load(); step = current(state)
    if not step or step["kind"] not in HARSH:
        sys.exit("The card in front of you does not take 'say'. Run 'next'.")
    if step["kind"] == "finding" and not step.get("noticed"):
        nt = (args.noticed or "").strip()
        if not nt or re.search(r"\d", nt) or not 5 <= len(nt.split()) <= 30:
            sys.exit("Start with --noticed \"...\": one plain sentence, 5 to 30 words, no numbers, saying what you notice about them on this card.")
        step["noticed"] = nt
    cands = []
    for raw in args.lines:
        m = re.match(r"\s*\[\s*(0?\.\d+|0|1(?:\.0+)?)\s*\]\s*(.+)", raw, re.S)
        if not m:
            sys.exit("Each one must start with its number in square brackets, like \"[0.06] the thing you would say\".")
        cands.append({"p": float(m.group(1)), "line": curly(m.group(2))})
    P = []
    if len(cands) < 5: P.append("Give six. Fewer than five is not enough to choose from.")
    if sum(1 for c in cands if c["p"] < 0.10) * 2 < len(cands): P.append("At least half must be ones you rate below 0.10. The first things that come to mind are the ones everybody gets.")
    for i, a in enumerate(cands):
        for b in cands[i + 1:]:
            if alike(a["line"], b["line"]) > 0.55:
                P.append(f"Two of them make the same point in nearly the same words: '{a['line'][:40]}...' and '{b['line'][:40]}...'. Each must make a different point."); break
        else:
            continue
        break
    if P:
        print("AGAIN.\n"); [print("  - " + x) for x in P]; save(state); sys.exit(1)
    kept = []
    for c in cands:
        problems, _ = lint(c["line"], step, state)
        if any(alike(c["line"], k) > 0.5 for k in READER_KEEP): problems.append("This is one of the reader's kept lines with words changed. Those are about someone else.")
        log({"id": step["id"], "p": c["p"], "line": c["line"], "problems": problems})
        if problems: print(f"  thrown out: {c['line'][:70]}\n      {problems[0]}")
        else: kept.append(c)
    if len(kept) < 3:
        save(state); print("\nFewer than three got through. Give six new ones, fixing what was thrown out."); sys.exit(1)
    step["cands"] = kept; save(state); show(state)


def remaining_findings(state, without=None):
    return [s for s in state["steps"] if s["kind"] == "finding" and s["id"] != without]


def can_drop(state, step):
    # the opening chapter is the one every Wrapped has, so it is said again and never dropped
    return step["kind"] == "finding" and step["id"] != "c_year" and len(remaining_findings(state, step["id"])) >= 4


def cmd_mark(args):
    import random
    state = load(); step = current(state)
    if not step or not step.get("cands"):
        sys.exit("Nothing is waiting to be marked. Run 'next'.")
    marks = [m.upper()[:1] for m in args.marks]
    if len(marks) != len(step["cands"]) or any(m not in "KB" for m in marks):
        sys.exit(f"Give one mark for each of the {len(step['cands'])} lines, K or B, in order.")
    if marks.count("K") > 2:
        sys.exit("He bins far more than he keeps. Mark at most two K: only the ones that are harsh, funny and said the way a normal person talks.")
    for c, m in zip(step["cands"], marks):
        log({"id": step["id"], "line": c["line"], "mark": m})
    keeps = [c for c, m in zip(step["cands"], marks) if m == "K"]
    step["cands"] = []
    if not keeps:
        step["rounds"] = step.get("rounds", 0) + 1
        if can_drop(state, step):
            state["steps"] = [s for s in state["steps"] if s["id"] != step["id"]]
            save(state); print("None of them was good enough, so this card is left off the harsh version."); show(state); return
        save(state); print("None of them was good enough. Six new ones, making different points from before."); show(state); return
    first = lambda s: " ".join(s.lower().split()[:2])
    used = {first(v) for k, v in state["lines"].items() if v}
    fresh = [c for c in keeps if first(c["line"]) not in used] or keeps
    pick = random.choice(fresh)
    state["lines"][step["id"]] = pick["line"]; log({"id": step["id"], "saved": pick["line"]}); save(state)
    print("Saved: " + pick["line"]); show(state)


def cmd_review(args):
    state = load()
    if not harsh_done(state) or state.get("reviewed"):
        sys.exit("The review is not due. Run 'next'.")
    hs = [s for s in state["steps"] if s["kind"] in HARSH]
    marks = {}
    for m in args.marks:
        k, _, v = m.partition("="); marks[k.strip()] = v.strip().upper()
    if set(marks) != {s["id"] for s in hs} or any(v not in ("OK", "SLOP") for v in marks.values()):
        sys.exit("Mark every line, OK or SLOP: " + " ".join(s["id"] + "=OK" for s in hs))
    for name, ids in formula_groups(state):
        if sum(1 for i in ids if marks[i] == "OK") > 2:
            sys.exit(f"{', '.join(ids)} {name}. No more than two of those can be OK. Mark the weakest of them SLOP.")
    log({"review": marks})
    slop = [s for s in hs if marks[s["id"]] == "SLOP"]
    if not slop:
        state["reviewed"] = True; save(state); print("Review passed."); show(state); return
    for s in slop:
        if can_drop(state, s):
            state["steps"] = [x for x in state["steps"] if x["id"] != s["id"]]; state["lines"].pop(s["id"], None); print(f"Taken off the page: {s['id']}")
        else:
            state["lines"].pop(s["id"], None); s["cands"] = []; print(f"To be said again: {s['id']}")
    save(state); show(state)


def cmd_write(args):
    state = load(); step = current(state)
    if not step:
        print("Nothing left to write. Run 'next'."); return
    if step["kind"] in HARSH or (harsh_done(state) and not state.get("reviewed")):
        show(state); sys.exit(1)
    line = curly(" ".join(args.line))
    problems, notes = lint_nice(line, step, state)
    log({"id": step["id"], "line": line, "problems": problems})
    if problems:
        print("REWRITE. This line was not saved.\n"); [print("  - " + x) for x in problems]
        print("\nSame card again:"); show(state); sys.exit(1)
    state["lines"][step["id"]] = line; save(state)
    print("Saved."); show(state)


def cmd_redo(args):
    state = load(); step = next((s for s in state["steps"] if s["id"] == args.id), None)
    if not step or args.id not in state["lines"]:
        sys.exit("No line saved for that id. Ids: " + ", ".join(s["id"] for s in state["steps"]))
    state["lines"].pop(args.id); step["cands"] = []
    if step["kind"] in HARSH: state["reviewed"] = False
    save(state); show(state)


def cmd_skip(args):
    state = load(); step = current(state)
    if not step or step["kind"] != "finding":
        sys.exit("Only a harsh card that is waiting for its lines can be skipped.")
    if not can_drop(state, step):
        sys.exit("This card cannot be skipped: it is the opening chapter, or too few cards are left.")
    state["steps"] = [s for s in state["steps"] if s["id"] != step["id"]]; save(state); print("Card left off the harsh version."); show(state)


def cmd_render(args):
    state = load()
    if not state["steps"] or current(state) or not state.get("reviewed"):
        sys.exit("Not finished. Run 'next' to see what is left.")
    L = state["lines"]; S = state["steps"]
    card = lambda s: {"charge": s["label"], "exhibit": {"title": s["title"], "quote": s.get("quote", False), "stats": s.get("stats", [])}, "chart": s.get("chart"), "line": L[s["id"]]}
    case = {"name": state["name"], "year": state["year"], "through": state["through"], "totals": state["totals"], "loader": state["loader"], "sport": state.get("sport", "running"),
            "cover": L.get("cover"), "defence": state["defence"], "verdict": {"line": L.get("verdict") or "", "type": state.get("type_name", "")}, "names": [], "footer": "", "bespoke": [],
            "charges": [card(s) for s in S if s["kind"] == "finding"],
            "nice": {"cards": [card(s) for s in S if s["kind"] == "nice"], "close": L.get("nclose")}}
    tpl = (HERE.parent / "assets" / "template.html").read_text()
    pathlib.Path(args.out).write_text(tpl.replace("__CASE_JSON__", json.dumps(case, ensure_ascii=False).replace("<", "\\u003c")))
    print(f"Wrote {args.out}: {len(case['charges'])} harsh cards and {len(case['nice']['cards'])} nice cards.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for nm in ("profile", "analyse"):
        a = sub.add_parser(nm); a.add_argument("file"); a.add_argument("--name"); a.add_argument("--year", type=int); a.add_argument("--no-hr", action="store_true"); a.add_argument("--sex"); a.set_defaults(fn=cmd_profile)
    h = sub.add_parser("hr"); h.add_argument("file"); h.add_argument("samples", nargs="?"); h.add_argument("--year", type=int); h.set_defaults(fn=cmd_hr)
    f = sub.add_parser("fact"); f.add_argument("label"); f.add_argument("value"); f.set_defaults(fn=cmd_fact)
    c = sub.add_parser("card"); c.add_argument("--nice", action="store_true"); c.add_argument("--noticed"); c.add_argument("--lead"); c.add_argument("--label"); c.add_argument("--title"); c.add_argument("--quote", action="store_true")
    c.add_argument("--stats"); c.add_argument("--chart"); c.add_argument("--mark", action="append"); c.add_argument("--fact"); c.set_defaults(fn=cmd_card)
    l = sub.add_parser("cards"); l.add_argument("--drop"); l.set_defaults(fn=cmd_cards)
    sub.add_parser("start").set_defaults(fn=cmd_start)
    sub.add_parser("next").set_defaults(fn=lambda _: show(load()))
    w = sub.add_parser("write"); w.add_argument("line", nargs="+"); w.set_defaults(fn=cmd_write)
    s = sub.add_parser("say"); s.add_argument("--noticed"); s.add_argument("lines", nargs="+"); s.set_defaults(fn=cmd_say)
    m = sub.add_parser("mark"); m.add_argument("marks", nargs="+"); m.set_defaults(fn=cmd_mark)
    v = sub.add_parser("review"); v.add_argument("marks", nargs="+"); v.set_defaults(fn=cmd_review)
    r = sub.add_parser("redo"); r.add_argument("id"); r.set_defaults(fn=cmd_redo)
    sub.add_parser("skip").set_defaults(fn=cmd_skip)
    o = sub.add_parser("render"); o.add_argument("out"); o.set_defaults(fn=cmd_render)
    args = ap.parse_args(); args.fn(args)


if __name__ == "__main__":
    main()
