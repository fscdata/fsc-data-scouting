# How we calculate EPA

**EPA (Expected Points Added)** is how many points a robot adds to its alliance's score. If a robot's EPA is 20, we expect it to add about 20 points per match.

Statbotics invented this method. Its API stopped working during the 2026 season, so our site now calculates EPA itself from the match results we import from the FIRST API. The code is `run_epa` and `epa_rate` in [epa.py](../epa.py). The stats job ([cron/calculate_report_data.py](../cron/calculate_report_data.py)) uses it to save EPA, and the `/report/epa` page uses it to show the math step by step for any team and event.

## The idea

We can't see exactly how many points each robot scored, because FIRST only gives us the **alliance's** score. So we guess each robot's EPA, check the guess after every match, and fix it a little each time. After enough matches, the guesses get close to the truth.

## The formulas

**1. Score for a match** (the same for both alliances):

```
score = auto points + teleop points          (foul points are left out)
```

Fouls are the other alliance's mistakes, not something this robot did. For 2026, these are hub points only (see [2026 note](#2026-rebuilt-hub-points-only)).

**2. Starting EPA**, the same for every team at the start of the season:

```
start EPA = (average alliance score ÷ 3) − 0.2 × (spread of alliance scores)
```

- *Average alliance score ÷ 3* is what an average robot adds.
- *Spread* (standard deviation) measures how far scores usually are from the average.
- We start everyone a little **below** average, because a team we know nothing about is more likely to be weaker than average than stronger.

**3. Before the match, predict the alliance's score:**

```
predicted score = EPA of robot 1 + EPA of robot 2 + EPA of robot 3
```

**4. After the match, find the miss:**

```
miss = actual score − predicted score
```

A positive miss means the alliance did better than expected; a negative one means worse.

**5. Update each robot on the alliance:**

```
new EPA = old EPA + rate × (miss ÷ 3)
```

- *miss ÷ 3* splits the miss evenly over the 3 robots, because we can't tell which robot caused it.
- *rate* decides how far the EPA moves toward that share.

**6. The rate shrinks as a team plays more matches:**

| Matches the team has already played | Rate |
|---|---|
| 0 to 6 | 1/3 (0.333) |
| 7 | 0.311 |
| 8 | 0.289 |
| 9 | 0.267 |
| 10 | 0.244 |
| 11 | 0.222 |
| 12 or more | 1/5 (0.200) |

Early on, we know little about a team, so each match changes its EPA a lot. Later we know more, so one great or terrible match shouldn't swing it too much.

In code:

```
rate = 2/3 × clamp(0.5 − (0.2 / 6) × (matches − 6), 0.3, 0.5)
```

## Example

Say every robot starts with an EPA of **15**, and this is their first match, so the rate is 1/3.

**Red alliance** (robots A, B, C)

- Predicted: 15 + 15 + 15 = **45**
- Actual: **60**
- Miss: 60 − 45 = **+15**
- Each robot's share: 15 ÷ 3 = **+5**
- Each robot's EPA moves by 1/3 × 5 = **+1.67**, from 15 to **16.67**

**Blue alliance** (robots D, E, F)

- Predicted: **45**
- Actual: **30**
- Miss: **−15**
- Each robot's share: **−5**
- Each robot's EPA moves by 1/3 × −5 = **−1.67**, from 15 to **13.33**

In the next match the robots play with different partners, so the misses split differently. Over many matches, a robot that keeps doing better than expected climbs, even with weak partners, and a robot that gets carried by strong partners drops back.

## Things to know

- **It carries through the season.** A team's EPA keeps updating from event to event. Each event's page shows EPA as of that event.
- **It only uses matches on our site**, meaning qualification matches with results at SC events (TEST events are skipped). Statbotics uses every match in the world, so its numbers can differ for teams that also play elsewhere.
- **It's one number for the whole robot.** It doesn't say *how* a robot scores (auto, teleop, or climbing). Use the scouting averages for that.
- **Early numbers are rough.** In a team's first 4–6 matches, EPA is still mostly a guess.
- **Everyone starts equal.** Statbotics starts each team from its past seasons; we start every team from the season average.

## 2026 REBUILT: hub points only

The 2026 alliance scores we store are hub points only, so 2026 EPA is based on hub points. That is still a good measure for 2026, because hub points were most of the score. When we compared our 2026 SC Championship EPA with Statbotics, the two agreed closely (correlation 0.96, and 9 of the top 10 teams matched), but our numbers run a few points lower.

## When EPA is updated

EPA is saved by the stats job, not calculated live. On the admin page:

- **Update Calculated Statistics (active event)** recalculates the active event.
- **Recalculate All Events** recalculates every event (TEST events are skipped).
