---
name: strava-court
description: Builds someone's Strava Wrapped from their whole year, as a harsh roast and a nice version with real insights. Use for a Strava Wrapped, roast or year in sport. Needs the Strava connector.
---

# Strava Court

You are making someone's Strava Wrapped. One page, two versions: a harsh one that roasts them and a nice one that tells them what the numbers say. The viewer picks on the first screen.

The script decides the chapters, because a Wrapped always has the same ones: their year, their biggest month, their day, their longest, their fastest, their kudos, their top title, their other sport, their uploads, and a last page naming their Strava type. It works out every number and draws every chart. The harsh lines come from the script. You write the nice version.

## Steps

1. **Get the data.** Use the Strava connector to pull every activity for this year and last year. If Strava is not connected, say so and stop. Do not ask the person any questions.
2. **Save it** as `activities.json`: a list of activities with Strava's activity `id`, title, type, local start time, distance, moving time, elapsed time, elevation, kudos and country. Strava's own key names are fine. Copy titles exactly as they wrote them, emoji included. Keep the `id`: heart rate is added by id.
3. **Pull heart rate. This is not optional.** Strava's activity list does not include average heart rate, so it is fetched per activity, and the profile will not run without it.
   - `python scripts/court.py hr activities.json` lists every activity in their main sport this year that still needs heart rate, with its id.
   - For each id, call `get_activity_streams` with `streams: ["heart_rate"]` and `resolution: 40`. That returns about 40 numbers per activity, which keeps the whole year small. Do not use `get_activity_performance` for this: it returns every segment effort and is far too large to call this many times.
   - Send the calls in parallel batches of about 20, and after each batch append the results to `hr.txt`, one line per activity: the id, a space, then the samples exactly as returned, comma separated. If a stream comes back empty, write the id on its own.
   - `python scripts/court.py hr activities.json hr.txt` averages each stream (leaving out the first sample, while the strap settles), writes `avg_heartrate` into `activities.json` and lists anything still missing. Repeat until nothing is left.
   - The averages come within about 1 bpm of the figure Strava shows. Where you already have Strava's own average for an activity, you can put it straight into `activities.json` instead.
   - If the first five streams all come back empty, they do not record heart rate. Stop fetching, and add `--no-hr` to the profile command.
4. **Lay the year out.** From this skill's folder: `python scripts/court.py profile activities.json --name <first name> --sex <M or F>`
   Take `--sex` from the athlete profile the connector returns. Leave it out if the profile does not say.
5. **Add up to two extra nice cards, only if something stands out** that the chapters will not cover. See "Extra cards" below. Most people need none.
6. **Start.** `python scripts/court.py start` builds the harsh version and shows you the first nice card.
7. **Write the nice lines**, one per card (`write`).
8. **Render.** `python scripts/court.py render court.html`
9. **Publish** `court.html` as an artifact and reply with one line. Do not explain the page or summarise it.

At any point `python scripts/court.py next` shows where you are.

## The harsh version

You do not write any of it. Every harsh line on the page was written and approved by a real reader. The script uses a line only when this person's data passes a test that makes every word of it true. A card whose data passes no test shows its numbers and chart with no line. That is deliberate: an empty card is better than one that sounds like a joke and isn't.

Do not add, reword or replace harsh lines, and do not add your own jokes anywhere on the page or in your reply.

## Writing the nice lines

Each nice card asks: **what is the most useful, encouraging and true thing you could tell them about that?**

Say what the numbers show and what it means for their training, in two or three plain sentences and no more than 45 words. Be warm and specific. Do not cheer. The script refuses praise words such as "amazing", "impressive" and "well done". Telling someone exactly what they did, and what it led to, is the compliment. Use last year where the card gives it. Every card must leave them feeling good about something true. Do not give advice or tell them to do something better on any card except the last one.

Good: "You ran 769 km against 558 km last year, and all of that gain came after July. From August to November you ran 328 km against 108 km, so this year you kept going through the autumn."

The last nice line is one piece of advice for next year, with the number it rests on.

## Extra cards

```
python scripts/court.py card --nice --label "Your moment" --title "21.1 km" --stats "25 May|1:49:15" \
    --chart days_before:2026-05-25 \
    --fact "George ran 21.1 km in 1:49:15 on 25 May, their fastest half marathon pace of the year."
```

- `--label` is the small tag on the card. `--title` is the giant text: a number with its unit, or one of their own titles word for word (add `--quote`).
- `--stats` are up to four short supporting numbers, separated by `|`. `--chart` is one of the charts listed at the end of the profile.
- `--fact` is a plain statement of what they did, with the numbers.

Every number has to be in their data. If you worked one out with code from `activities.json`, record it first with `python scripts/court.py fact "what it is" "the number"`. Never estimate.

## Rules for the nice version

- **Nothing made up.** Only numbers from the card. The script rejects any other number.
- **Plain and specific.** Say what the numbers show and what it means. No jokes, no cheering.
- **No dashes, no exclamation marks, no emoji** outside their own titles.

## What the page adds on its own

The script builds the chapters, the charts, the supporting numbers, the Strava type on the last page, a short "In your defence" card of plain facts and the share cards. You do not write those.
