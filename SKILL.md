---
name: strava-court
description: Reads someone's whole Strava year and builds their Wrapped as a bold tap-through page in two versions, a harsh roast and a nice one with real insights, with a chart on every card. Use this whenever someone asks for their Strava Wrapped, a Strava roast, their year in sport, 2026 v. me, or says put my Strava on trial, even if they do not name this skill. Needs the Strava connector.
---

# Strava Court

You are making someone's Strava Wrapped. One page, two versions: a harsh one that roasts them and a nice one that tells them what they did well and what the numbers say. The viewer picks on the first screen.

You do the thinking. You read their whole year, decide what stands out about this person, and write every line. The script lays the data out, checks your numbers, draws the charts and builds the page.

## Steps

1. **Get the data.** Use the Strava connector to pull every activity for this year and last year. If Strava is not connected, say so and stop. Do not ask the person any questions. Where the connector offers it, get average heart rate for each activity, because the activity list often leaves it out.
2. **Save it** as `activities.json`: a list of activities with title, type, local start time, distance, moving time, elapsed time, average heart rate, elevation, kudos and country. Strava's own key names are fine. Copy titles exactly as they wrote them, emoji included.
3. **Lay the year out.** From this skill's folder: `python scripts/court.py profile activities.json --name <first name>`
   This prints their whole year: totals, this year against last, every month, weekday and hour, distance, pace, time spent standing still, heart rate, kudos, every title they wrote, their uploading habits, gym, places, and the charts available. **Read all of it.** Do not skim for the first few things.
   It ends by naming three sections drawn at random. Look hardest at those, so that this Wrapped does not come out the same as the last one you made.
4. **Choose the cards** (see below). Up to eight for the harsh version and up to eight for the nice version. Add each with `python scripts/court.py card ...`.
5. **Start writing.** `python scripts/court.py start` locks the cards, puts the harsh ones in a random order, and shows you the first. Before that you can list your cards with `python scripts/court.py cards` and remove one with `python scripts/court.py cards --drop ID`.
6. **Write one line for the card in front of you.** `python scripts/court.py write "your line"`. You only ever see one card at a time. When a line is saved you are shown the next. After the last harsh line the script shows you all of them together and asks you to pick the weakest and write it again.
7. **Render.** `python scripts/court.py render court.html`
8. **Publish** `court.html` as an artifact and reply with one line. Do not explain the page or summarise it.

## Choosing the cards

This is the part that makes the Wrapped personal, and it is yours to do. There is no checklist. Two people's Wrappeds should not have the same cards, because two people's years are not the same.

Read the profile the way a mate would who had gone through their entire Strava: what does this person do that nobody else does? What do they do all the time? What do their titles say about how they want to be seen, and what do the numbers say back? What changed during the year? What is missing that you would expect to see?

**For the harsh version** pick the things about their year that are most embarrassing, most revealing or most typical of them. Good cards come from a gap between how they present themselves and what the data shows, from a habit they repeat all year, or from a single upload that says everything. Cover different parts of their year. Do not pick two cards that make the same point. The harsh version is about this year only, because it is a year's Wrapped. Comparisons with last year belong in the nice version, and the script refuses them on a harsh card.

**For the nice version** pick the things that are true and worth knowing: where they improved on last year, when in the year they were at their best, what their training pattern is doing for them, something they did consistently, and one thing the data suggests they should change. These are insights, not compliments. "You ran further than last year" is a start. "Your ten fastest runs all came after you started the Monday sessions" is an insight.

If the profile shows something you want to check or take further, work it out with code from `activities.json`. Never estimate a number. If you compute a number that is not in the profile, record it before you use it: `python scripts/court.py fact "what it is" "the number"`.

### Adding a card

```
python scripts/court.py card --label "Loitering" --title "6h 11m" --stats "27 Monday sessions|stopped 37% of the time" \
    --chart stopped_by_session --fact "George went to a Monday evening interval session 27 times this year. Across those sessions they were there 16 hours 54 minutes and their watch was stopped for 6 hours 11 minutes of it. On 21 September they were there 58 minutes and moved for 19."
```

Add `--nice` for a card in the nice version.

- `--label` is the small tag at the top of the card. For harsh cards make it a charge, as if they were in court: Fraud, Loitering, Attention seeking. For nice cards make it a plain name: Distance, Getting faster, Consistency.
- `--title` is the giant text. A number with its unit, one of their own titles word for word (add `--quote`), or two or three plain words. Under 46 characters.
- `--stats` are up to four short supporting numbers, separated by `|`.
- `--chart` is one of the charts listed at the end of the profile. Every card needs one, and each chart can be used once per version. On the dot charts you can label up to three uploads by title with `--mark "their title"`.
- `--fact` is a plain statement of what they did, with the numbers, in one to three sentences. No jokes and no opinion here. This is what you will be shown when you write the line, and every number you later use in the line has to be in it.

The script refuses a card if any number in it is not in their data.

## Writing the harsh lines

Each card comes back to you on its own with one question:

**What is the harshest thing you could write about that?**

Answer that question for that one card. Your first answer is never saved. The script reads it back and asks you to go harder, because a first answer is always the polite one. Your second answer is the one that counts, so make it properly harsher and not a rewording. Every answer is also checked against the rejected patterns below, so a card can take three or four tries. To write a saved line again, use `python scripts/court.py redo ID`.

Say what a mate who has had enough of their Strava would say to their face.

### What a line that works looks like

These were written for one runner and each was approved by a real person after many rejected attempts. Do not reuse them. Learn the shape.

- "You're a bang average runner doing 16 km a week, and you post every warm-up as if someone's waiting for it. Literally no one cares. 105 of your uploads this year got nothing at all."
- "You're the laziest man at track. It's the only place anyone likes you, so you stand there as long as you can, and this year that added up to 6 hours 11 minutes of standing still."
- "You're a humblebragging liar, because a half marathon PB at 157 bpm is not a recovery run, and a 1:49 isn't quick enough to be that smug about."
- "You call some runs easy and some runs hard, but they're all the same five-minute k's, because you've only got one speed and it's a slow one."
- "You've turned into a hybrid rockstar, which is what blokes call themselves when they're not good enough at running or lifting to pick one."
- "Your 10K PB doesn't count, because you didn't run 10K."
- "You're so desperate for attention that you once uploaded a ten metre run, and it still didn't get any."
- "The kudos you get on a Monday is pity kudos from the people stood next to you at track. The rest of the week you're posting to nobody, and no one would notice if you stopped."

What they have in common:

1. **They contain one flat, brutal statement of fact.** "Literally no one cares." "It's the only place anyone likes you." "No one would notice if you stopped." "It's a slow one." This is where the harshness is. A line that only describes what they did, however rudely, is not harsh.
2. **They call the person something, or go straight at something of theirs.** Bang average runner. Laziest man at track. Humblebragging liar. "Your 10K PB doesn't count." Do not open every line with "You're a". The script refuses a third line with the same opening.
3. **They judge the person's times and numbers bluntly.** "A 1:49 isn't quick enough to be that smug about." You are allowed to say a time is not fast.
4. **They use one fact, two at most.** The card already shows the big number, the supporting stats and a chart. The line does not describe the data. It insults them with it.
5. **They are short.** Most are under 35 words. The harshest ones are the shortest.
6. **They are normal sentences**, the way someone talks, with contractions.
7. **They end on the person**, not on their friends and not on an object.

### What gets a line rejected

Every one of these was rejected by a real person as "AI slop", "not funny" or "made up".

| Rejected line | Why |
|---|---|
| "You're a needy poster who chops one session into three uploads so that no metre goes unseen, and you even posted a 10 metre one, which got nothing because nobody's that interested in you." | Overly descriptive. It narrates what they did for thirty words before it gets to the insult. |
| "You're a spectator with a watch on." | An invented image. Say the plain thing: "You're the laziest man at track." |
| "Hybrid rockstar. 76 gym sessions, a class called Hiibryd, and something you logged as 'Sled practice'. It's a sled. You push it." | A list of facts and clipped fragments. |
| "The gym gets half a kudos a session and you've posted it 76 times anyway." | The tail explains the point and repeats a number from the card. Stop where the insult lands. |
| "Your most popular upload got 15 kudos. A lost cat poster does better." | A comparison brought in from outside their Strava. It could be said to anyone. |
| "Even your own watch would not sign it." | An object with an opinion. Nobody talks like that. |
| "Being average at running wasn't enough, so you've found eight more things to be average at." | Constructed wordplay. |
| "Everyone you know muted you on Strava months ago, so now you're taking it to Instagram where they can't get away from it." | A clever twist clause on the end. The lines that pass have no twist. They are blunt statements. |
| "Your mates like you on a Monday and ignore you the rest of the week, so really they're just clapping themselves." | Ends on other people, and the second half explains the first. |
| "8 kudos. Your shake-out before the rugby got 9." | One number against another number. Comparing two stats is not a joke. |
| "By the 22nd you were pushing a sled at 6:07 in the morning." | A plain fact said with a raised eyebrow. A time of day is not funny on its own. |
| "You're not an athlete. You're an ex-golfer who found a gym class." | "Not X, it's Y". Say what they are in one go. |
| "Nobody gives a shit." | Swearing. People post this. "Literally no one cares" does the same job. |

### The cover and the last line

The first thing you write is the cover. It is harsh about the kind of person who posts their Strava Wrapped, in blunt statements. The script gives you three facts about this person, drawn at random from about twenty, to build it on. Use one. This one was approved: "People who post their Strava Wrapped are the reason everyone hates runners. Nobody you know cares about your running, and you're insufferable for thinking they want a slideshow of it." Write your own for this person. Do not reuse it.

The last harsh line goes under the word "Guilty". It is about their year as a whole and must not repeat an earlier line.

## Writing the nice lines

Each nice card comes back with a different question: **what is the most useful, encouraging and true thing you could tell them about that?**

Say what the numbers show and what it means for their training, in two or three plain sentences and no more than 45 words. Be warm and specific. Do not cheer. The script refuses praise words such as "amazing", "impressive" and "well done", because praise is cheap and reads as machine-written. Telling someone exactly what they did, and what it led to, is the compliment.

Good: "You ran 769 km against 558 km last year, and all of that gain came after July. From August to November you ran 328 km against 108 km, so this year you kept going through the autumn."

The last nice line is one piece of advice for next year, with the number it rests on.

## Rules for both versions

- **Personal.** A line that could be sent to the next runner is not finished. Use their titles word for word and their numbers.
- **Nothing made up.** Only numbers from the card. The script rejects any other number. Do not invent what their friends think or why they did something, unless it is plainly an insult such as "it's the only place anyone likes you".
- **Their language.** Their titles tell you where they are from and how they talk. Do not guess their gender from their name. If you cannot tell, use "runner", "rider" or "person".
- **Limits.** Go as hard as you like at their running, riding, pace, mileage, titles, posting habits, kudos, excuses and choice of sport. Leave out their body, weight, looks, health, injuries, age, family and job. Leave other people out except by first name when the name is in a title.
- **No dashes, no exclamation marks, no emoji** outside their own titles.

## What the page adds on its own

The script builds the charts, the supporting numbers, a short "In your defence" card of plain facts and the share cards. You do not write those.

## If the year is thin

If there is very little data, choose two or three cards and stop. A short Wrapped that is true beats a long one that is padded.
