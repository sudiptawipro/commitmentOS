# Running CommitmentOS online

A separate online copy for showing the prototype: the server and the screens on Vercel, the graph on Neo4j Aura Free. The laptop demo doesn't use anything in this folder, and nothing in `src/commitmentos` changes for it.

## What differs from the laptop

| On the laptop | Online |
|---|---|
| `/data/...` and `/screens/...` open without a token | They need an agent's token or a signed-in department head |
| A missing token gets a tool error | A missing token gets HTTP 401 |
| The server lets any writing agent call most tools | Each agent sees and can use only its own tools (`limits.py`) |
| Head sign-ins are kept in the server's memory | The cookie is signed, lasts 12 hours, and works on every copy of the server |
| The install-area list is `files/install_areas.json` | It is one node in the graph, because Vercel's disk is read-only |
| Sample tokens work | The server answers 503 to everything until every secret is set, random and different |

An empty database is filled with the Ovenly demo on the first request. A database that already has it is left alone. `POST /admin/reset` with `ADMIN_TOKEN` wipes the database and puts the demo back to its start.

## The screens

CommitmentOS's own pages open at `/` and Ovenly's portal at `/ovenly`, from the same program as the server (`commitmentos_hosting/screens.py`). The laptop's page code is reused; the few words that aren't true online are changed as a page is served.

They have no sign-in of their own: anyone who reaches the address can chat with the agents, empty the memory and read it. So they stay off until `SCREENS_BEHIND_VERCEL_LOGIN=yes` is set, and that setting is right only while Vercel Authentication covers every deployment. **Before opening the address to anyone else, remove it, or give the portal a sign-in first.**

- An agent's reply runs inside the request that asked for it, for 270 seconds at most. Each run is saved in the graph as it goes. "Start over" removes them.
- "Set up Ovenly" empties the memory and checks the five agents. Their tokens don't change, because they are Vercel settings.
- The Warranty agent's token is worked out from `SESSION_SECRET` and is refused until it joins on the Agents page.
- The agents reply only when `GEMINI_API_KEY` and `GEMINI_MODEL` are set (`GEMINI_FALLBACK_MODEL` and `GEMINI_THINKING_LEVEL` are optional, as on the laptop).
- An open tab asks for news every 5 seconds, and a hidden tab doesn't, to stay inside the free plan's allowance.
- To approve something, a head signs in with their `..._HEAD_TOKEN` or `INSTALL_LEAD_TOKEN` from `.env.hosted`.

## Setting it up

1. Create a free database at https://console.neo4j.io and download its credentials file.
2. Run `python3 hosting/make_env.py`. It writes `.env.hosted`, which git ignores.
3. Copy the four `NEO4J_` values from the credentials file into `.env.hosted`.
4. In the Vercel project, open Settings, Environment Variables, and paste the whole file.
5. Turn on Vercel Authentication for all deployments, unless the address is meant to be open. `.vercelignore` keeps the settings files out of the upload; check `npx vercel deploy --dry` lists no `.env` file before a first deployment from a new machine.
6. Deploy, with the function region set close to the database's region. One tool call makes several database trips, so distance adds up.

## Limits to know

- Aura Free pauses after 72 hours without a write, and a database left paused for 30 days is deleted. Resume it in the Aura console the day before a meeting.
- Vercel's free Hobby plan is for personal or non-commercial use.
- Everyone who holds an agent's token acts as that agent. Sign-in per person isn't built.
- Claude Code, Claude Desktop and other outside agents can't get past Vercel's login. The agents in the portal can, because they run inside the same program.

To check a deployment with the real model, `hosting/play_week.py` plays "Without memory", the opening and all nine beats on it, with the heads answering, and checks each one. It empties the online memory first, so it asks for `--empty`.

Tests: `uv run pytest -q tests/hosting`, and the same with `-m neo4j` against the Docker database.
