# Prop consistency board

A website that ranks NBA, NHL, NFL and soccer players by how consistently they clear their stat lines. It updates itself twice a day, for free, using GitHub.

## What's on the board

- **Top locks**: the 12 most reliable lines in the sport right now (every player, every stat, last 10 games). Tap one to open it.
- **Most consistent / My line**: rank by steadiness, or type a sportsbook line and pick over or under.
- **Hit-rate chips**: L5, L10, L15 and season for the same line, on every player.
- **Hot / cold**: ▲ or ▼ when the last 5 games run 15%+ above or below the season average.
- **Player detail**: bar chart with the line drawn across, alt-line ladder, home/away splits, game log.
- **Saved picks**: star any line; it rechecks against new games every time you open the site. Copy one pick or all of them.
- **Filters**: position, league (soccer), sort (best match, hit rate, average, streak, hottest), hide inactive players.
- Light and dark mode follow your phone's setting.

## Where the data comes from

| Sport | Source | Why |
|---|---|---|
| NBA | NBA.com official box scores (`cdn.nba.com`) | The league's own feed |
| NHL | NHL.com official game center (`api-web.nhle.com`) | The league's own feed |
| NFL | nflverse weekly player stats | NFL.com has no public stats feed; nflverse is built from the NFL's official game data and is what most analysts use |
| Soccer | ESPN match box scores | The leagues don't publish an open player-by-match feed. Covers Premier League, LaLiga, Serie A, Bundesliga, Ligue 1, MLS, Champions League |

## Set it up (about 10 minutes, easiest on a computer)

1. **Make a free GitHub account** at github.com if you don't have one.
2. **Create a new repository**: tap **+** → **New repository**, name it `prop-board`, set it to **Public**, and create it.
3. **Upload the files**: on the new repo page, click **uploading an existing file**. Unzip `prop-board.zip` on your computer and drag in **everything inside the folder**, including the hidden `.github` folder. (On a Mac, press Cmd + Shift + . in Finder to see hidden folders.) Click **Commit changes**.
4. **Turn on the website**: go to **Settings → Pages**. Under "Build and deployment", pick **Deploy from a branch**, branch **main**, folder **/docs**, then **Save**.
5. **Run the first data pull**: go to the **Actions** tab, enable workflows if it asks, click **Update prop data** → **Run workflow**. The first run takes 10–20 minutes because it downloads the whole season. After that, each run only grabs new games.
6. **Open your site** at `https://YOUR-USERNAME.github.io/prop-board/` — add it to your phone's home screen.

From then on it updates by itself every morning and evening.

## Run it on your own computer instead

You need Python 3 (no extra installs).

```
python fetch_data.py           # all sports
python fetch_data.py nba nhl   # just some
python -m http.server -d docs 8000
```

Then open http://localhost:8000.

## How the ranking works

- **Most consistent**: score = 100 − (standard deviation ÷ average × 100), only for players whose average is high enough to matter for that stat. The line shown is the highest half-point line the player cleared in at least your target share of games (70/80/90/100%).
- **My line**: type the sportsbook's number and pick over or under; players are ranked by hit rate over the window you choose.
- Combo props are built in: Pts+Reb+Ast, Pts+Reb, Pts+Ast, Reb+Ast, Stl+Blk (NBA); Shots+Blocks (NHL); Rush+Rec yards, Pass+Rush yards, anytime TD (NFL); Goals+Assists (soccer).

## If something breaks

- Open **Actions** → the latest run → read the log. Each sport runs separately, so one failing never erases the others.
- If a league changes its feed, the log will show `! failed` with the URL. For soccer it prints the stat names ESPN is using so the names in `SOCCER_ALIASES` can be updated.

Hit rates describe the past, not a guarantee. Check injuries and minutes before acting on anything.
