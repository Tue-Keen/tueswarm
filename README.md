<h1><img src="app/static/mark.svg" width="34" alt=""> tueswarm</h1>

**Check what an AI told you.** Paste an answer from ChatGPT, Gemini, Claude or any other AI. tueswarm opens its links, looks
for other sources, marks which statements hold up, and says what is right where they do not. It runs on your own computer.

![A pasted answer about the Titanic comes back with 1915 struck out for 1912, and 12,500 metres for 3,800 metres](docs/images/demo.gif)

*A real check on a home PC, which took 6.5 minutes. The two mistakes were put into the answer to show what happens.
[Measured results](#second-opinion-check-an-answer-from-any-ai) are below.*

**On Windows:** [download tueswarm](https://github.com/Tue-Keen/tueswarm/releases/latest), extract it, and double-click
`START HERE`. You need Python 3.13 and a model, for example a free one in [LM Studio](https://lmstudio.ai/). The guide in
the download says how.

It can also [research a question](#research-a-question) with a team of eight AI agents, and write a cited report.

[Install](#install) | [Use](#use) | [Limitations](#limitations) | Part of [TUE, the Trusted Understanding
Engine](https://github.com/Tue-Keen/tue)

## Second opinion: check an answer from any AI

Paste an answer from ChatGPT, Gemini, Claude or any other AI under **Check an answer**. tueswarm then:

1. **Opens every link** in it, and says which pages do not exist, and which do not say what the answer says.
2. **Looks for other sources** for each statement, so that the check does not rest on the answer's own links.
3. **Marks each statement** as confirmed, partly confirmed, contradicted, or without support, with the source's own words.
4. **Says what is right instead**, such as "1912", not "1915", and gives you a corrected copy of the answer.

You see the links within seconds, and each group of statements as soon as it has been judged. On the home PC
below, the links took 3 to 6 seconds, the first statements about 3.5 to 5 minutes, and a whole check 9 to 12 minutes.

One agent lists the statements, and another compares them with passages. Code takes the answer apart, opens the links,
finds every quote in its page, and has each contradiction checked a second time before it is shown. There is no
overall score, because it would say more than is known.

A correction uses only words that stand in a source, and the check shows you where. The model may suggest what is right,
but code then looks for a passage that says so, and the corrected statement has to pass the same check as any other.
Sources that disagree give no correction. For health, law and money, two independent sources must agree. Often there is
none, for example for a myth, where no single word is wrong.

Measured with Qwen3 30B on the statements below: 21 of 35 contradicted statements got a correction. After improvements,
four of the eleven answers were checked again, chosen because most was missing there: 13 of 14 got one, where it was 3 of
12 before. None was false. But two of the first 21 miss the point: "Alexander Graham Bell invented the light bulb" became
"invented the telephone", and "the first American in space" became "the first Soviet in space".
So read the quote before you use one.

**Measured on 27 December 2026** in LM Studio on a home PC, on 88 statements with known answers, written by an AI. One run
for each model, 5 to 17 minutes for each answer of 8 statements.

| | Confirmed | Partly confirmed | No support found | Contradicted | Not checked |
|---|---|---|---|---|---|
| Qwen3 30B A3B, 44 true | 36 | 7 | 1 | 0 | 0 |
| Qwen3 30B A3B, 44 false | 0 | 1 | 4 | 39 | 0 |
| Gemma 4 E4B, 44 true | 31 | 11 | 2 | 0 | 0 |
| Gemma 4 E4B, 44 false | 0 | 4 | 13 | 24 | 3 |

- No false statement was confirmed, and no true one was called contradicted. Luck plays a part in a test this small:
  Qwen contradicted 39 false statements in this run and 35 in [a second one](evals/results/qwen3-30b-a3b-v5.json).
- The check was improved with the results on 64 of these statements, so new ones may do worse. On the 24 that were
  [kept apart](evals/third.json), Qwen contradicted 10 of 12 false statements and Gemma 7.
- With Gemma, 17 false statements got "no support found" or "partly confirmed". Take those marks as a warning.
- All 9 invented links were found, and so were all 11 links to a page about something else.

A real ChatGPT answer about caffeine showed another weak point: advice for pregnant women was confirmed by a coffee blog
and a calculator site. Statements about health, law and money now also need an official, scientific or medical source, a
large newspaper or an encyclopedia, and so does calling them wrong. This came after the table above, which was not
measured again.

Another real answer gave the Brooklyn Bridge a length of 5,989 feet. That was called wrong, because two pages say 6,016
feet, although a third page that had been read says 5,989 feet. If a source gives the number that others contradict, the
report now says that the sources disagree, and corrects nothing.

An earlier version confirmed that "a marathon is about 26 kilometres long", because sources say 26 miles. Units are now
compared. The results of [earlier versions](evals/results) are kept, with the [first](evals/first.json) and
[second](evals/second.json) set they were measured on.

To measure your own model, or a change to the code, run `python -m evals.run evals/results/NAME.json`. It uses the model
and search in `.env`.

## Research a question

Eight agents plan the work, read sources, check each claim against them, and write a cited report. They are built on the
[Swarms](https://github.com/kyegomez/swarms) multi-agent framework.

### What makes it different

Language models invent sources, quotes and numbers. Here, plain code checks for that:

- **Sources** come only from tools that retrieved them. Agents cite ids such as `S3`; an id that is
  not in the registry is removed.
- **Quotes** count as evidence only if the exact words are found in the stored page text.
- **Numbers** are matched to their source, and arithmetic is done by code. Numbers in the report
  that match no source are flagged and cap its score.
- **"Verified"** has minimum requirements. Health, financial, scientific, political, legal and
  breaking-news claims need two independent sources whose text was actually read. For scientific and
  health claims, one published systematic review is enough, and the claim is marked as resting on it.
- **Code can lower** a claim's status or a report's score, and never raises one.
- **Failures are shown.** An unreadable page, a failed agent or a missing review appears in the report.

This does not make reports infallible. See [Limitations](#limitations).

### How it works

```mermaid
flowchart TD
    Q[Research question] --> C[1 Lead Research Coordinator<br/>plan and subtasks]
    C --> G[Search tools<br/>web and academic]
    G --> R{{ConcurrentWorkflow}}
    R --> P[2 Primary Research Agent]
    R --> A[3 Academic Research Agent]
    R --> D[6 Data Analysis Agent]
    P & A & D --> K[Quotes and numbers checked in code]
    K --> C2[1 Coordinator review]
    C2 -- gaps --> G
    C2 --> V{{ConcurrentWorkflow}}
    V --> F[4 Fact-Checking Agent]
    V --> S[5 Critical Analysis Agent]
    F & S --> W{{SequentialWorkflow}}
    W --> RW[7 Research Report Writer] --> AU[Citation audit in code] --> QR[8 Final Quality Reviewer]
    QR -- below threshold: text --> RW
    QR -- below threshold: evidence --> G
    QR -- passed, or revisions used up --> O[Report with the best score]
```

| Agent | Job |
|---|---|
| Lead Research Coordinator | Plans the work, then looks for gaps and weak conclusions |
| Primary Research Agent | Extracts claims and quotes from official sources and journalism |
| Academic Research Agent | Assesses papers: method, sample size, limits, disagreements |
| Fact-Checking Agent | Finds what several sources agree on, then gives each claim a status, with its own evidence |
| Critical Analysis Agent | Challenges assumptions, bias and alternative explanations |
| Data Analysis Agent | Records figures and asks code for calculations |
| Research Report Writer | Writes the report from the checked record |
| Final Quality Reviewer | Scores the report and sends problems back to whoever must fix them |

Claim statuses are `VERIFIED`, `PARTIALLY_VERIFIED`, `CONTRADICTED`, `UNVERIFIED` and `OUTDATED`.
Report findings are labelled verified fact, interpretation, uncertain or unsupported.

![Claims with their status and evidence](docs/images/claims.png)

*This screenshot uses the test suite's fictional data.*

## Install

On Windows, the [download](https://github.com/Tue-Keen/tueswarm/releases/latest) is the easiest way. For everything
else, you need Python 3.11, 3.12 or 3.13 (3.15 does not work yet), access to a model, and at least one search source.

```bash
git clone https://github.com/Tue-Keen/tueswarm.git
cd tueswarm
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # Windows: copy .env.example .env
```

Then edit `.env`. For a hosted model:

```ini
OPENAI_API_KEY=your key
OPENAI_MODEL=your model
SEARCH_PROVIDER=tavily
SEARCH_API_KEY=your key
```

### Local models

Any OpenAI-compatible server works, with no model API key. For Ollama:

```ini
OPENAI_BASE_URL=http://localhost:11434/v1
OPENAI_MODEL=the name shown by "ollama list"
```

For LM Studio, copy [config/lmstudio.example.ini](config/lmstudio.example.ini) to `.env` instead. In LM Studio, load the
model named there with the context length given there, and start the local server.

A local server that answers one request at a time makes parallel agents wait their turn, so raise
`LLM_TIMEOUT_SECONDS` (3600 is reasonable), and set `MAX_RUN_SECONDS=0` and `MAX_CONCURRENT_RUNS=1` on a slow computer.

Tested on Windows with Gemma 4 E4B in LM Studio: a quick run with 5 sources and a short report took
about 25 to 30 minutes at 11 tokens a second.

Small models often struggle here, because every agent reads long source text and must answer in
strict JSON. Use a model with a context window of at least 32,000 tokens, make sure the server is
set to use that much, and lower `SOURCE_EXCERPT_CHARS` and the number of sources if it fails.

### Search without a paid key

- `SEARCH_PROVIDER=tavily` with no key uses Tavily's [keyless access](https://docs.tavily.com/documentation/keyless), which is
  free and meant for light use. A free key allows more.
- Set `SEARCH_PROVIDER=none` to search only the academic databases.
- Or run your own [SearXNG](https://docs.searxng.org/) with its JSON format enabled, and set
  `SEARCH_PROVIDER=searxng` and `SEARXNG_URL`.

Europe PMC and Crossref need no key. A free [OpenAlex](https://openalex.org/) key is worth getting; without one, its daily allowance is tiny.

## Use

```bash
streamlit run app/main.py        # dashboard at http://localhost:8501
uvicorn api.main:app             # API at http://localhost:8000, docs at /docs
```

On Windows you can double-click `start.bat` instead: it sets up the settings file, installs everything the first time, then opens
the dashboard. Web search works without a key for light use; to use your own
[Tavily](https://tavily.com) key, double-click `web-search.bat` and paste it.

Use **Test the model** in the sidebar before the first run.

If a run fails, is cancelled or the computer restarts, **Resume** continues after the last finished step.

To see what made a run slow, open **Where the time went** on its page: the time of every step, and each agent's model
calls, time and tokens, slowest first. The API returns the same numbers under `progress` in `GET /api/v1/research/{id}`.

You can run either or both; they share the database. Or use Docker for both:

```bash
docker compose up --build
```

| Depth | Rounds to fill gaps | Claims searched for independently |
|---|---|---|
| Quick | 0 | 2 |
| Standard | up to 1 | 4 |
| Deep | up to 2 | 8 |

A standard run makes about 12 model calls, plus at least 2 for each revision.

### Check from any page

The [extension](extension) for Chrome, Edge and similar browsers saves you the copying, and keeps the links that a normal
copy loses. Select an answer, right-click it, and choose **Check with tueswarm**. It opens tueswarm with the answer in the
box. You start the check yourself.

To add it, once:

1. Open `chrome://extensions`, or `edge://extensions` in Edge.
2. Turn on **Developer mode**.
3. Choose **Load unpacked**, and select the `extension` folder inside the tueswarm folder.

Some sources in ChatGPT are small labels that show their address only after a click. The extension cannot read those, and
marks its button with "!". Ask the AI to "put a link right after each fact", then check that answer.

It reads only what you selected, only when you ask, and hands it only to `http://localhost:8501` on your own computer. If
tueswarm is not running, it waits until you have started it.

### API

```bash
curl -X POST http://localhost:8000/api/v1/research \
  -H "Content-Type: application/json" \
  -d '{"topic": "Remote work", "question": "Does working from home raise productivity?"}'
```

| Request | Purpose |
|---|---|
| `POST /api/v1/research` | Start a run; returns its id |
| `POST /api/v1/research/check` | Check an answer: `{"answer": "..."}`, and `question` if you like; returns the run's id |
| `GET /api/v1/research/{id}/opinion` | The checked links, and which statement is in which sentence |
| `GET /api/v1/research` | List runs |
| `GET /api/v1/research/{id}` | Status and live progress |
| `GET /api/v1/research/{id}/report?format=md` | Download as `md`, `pdf` or `json` |
| `GET /api/v1/research/{id}/sources`, `/claims`, `/agents`, `/versions` | Details |
| `GET /api/v1/research/compare?left={id}&right={id}` | Compare two runs |
| `POST /api/v1/research/{id}/cancel` | Stop before the next step |
| `POST /api/v1/research/{id}/resume` | Continue a failed or cancelled run after its last finished step |
| `DELETE /api/v1/research/{id}` | Delete a run and all its data |
| `GET /api/v1/system` | Configuration, and how many runs are active and waiting |
| `GET /api/v1/metrics` | Counters for monitoring |
| `POST /api/v1/system/check-model` | Ask the model one tiny question to test the connection |

## Configuration

All settings are described in [.env.example](.env.example). The most useful:

| Setting | Default | Meaning |
|---|---|---|
| `MAX_RESEARCH_SOURCES` | 20 | Most sources one research run may use. A second opinion looks for up to 3 for each statement |
| `QUALITY_THRESHOLD` | 85 | Score a report must reach |
| `MAX_REVISION_LOOPS` | 2 | Revisions before the best version is kept |
| `MAX_LLM_CALLS_PER_RUN` | 60 | Hard stop on agent model calls |
| `MAX_TOKENS_PER_RUN` | 1,000,000 | Stop on tokens |
| `MAX_COST_USD_PER_RUN` | off | Stop on cost; needs your model's prices |

Agents run in parallel, so calls already in progress finish after a token or cost limit is reached.
Those two limits also rely on your provider reporting token use. Automatic retries of a failed
request are not counted as extra calls.

## Operation

**Limits.** `MAX_CONCURRENT_RUNS` runs work at once and up to `MAX_QUEUED_RUNS` wait. A waiting run shows how
many are ahead of it. When the queue is full, or an address sends too many requests, the API answers
429 with a `Retry-After` header.

**Health.** `GET /health` says that the API answers, `GET /health/ready` that it can also read its database.

**Metrics.** `GET /api/v1/metrics` gives counters in Prometheus' format: requests, runs by outcome, model
calls with their time and tokens, failures by search provider, pages fetched and revisions. Each process
counts its own work since it started, so runs started in the dashboard are in the dashboard's log, not here.

**Logs.** Every request and run is logged. `LOG_FORMAT=json` writes one JSON object per line, with the run's
id and totals as fields.

**Backup.** Works while tueswarm is running. Stop it before restoring; the database that is replaced is kept.

```bash
python -m database.backup create backup.db
python -m database.backup restore backup.db
```

With Docker, the database is on the `research-data` volume:

```bash
docker compose exec api python -m database.backup create /data/backup.db
docker compose cp api:/data/backup.db .

docker compose cp backup.db api:/data/restore.db
docker compose stop
docker compose run --rm api python -m database.backup restore /data/restore.db
docker compose up -d
```

`docker compose down` keeps the volume. `docker compose down --volumes` deletes your research.

**Updates.** A new version upgrades the database by itself when it starts, after saving a copy beside it. A
damaged database, or one from a newer version, is reported and left untouched.

## Security

- Web pages are treated as untrusted. Hidden text and instruction-like sentences are removed, the
  rest is fenced off, and agents that read it have no tools to misuse.
- The page reader refuses private and internal addresses, checks every redirect, limits page size,
  and follows `robots.txt`.
- No code from a source or an agent is ever run.
- Keys are read from the environment and redacted from logs and error messages.
- Swarms turns off TLS certificate checks for model calls by default. This project turns them on.
- Swarms telemetry is off unless you set `SWARMS_TELEMETRY_ON=true`.
- The API answers only to the host names in `API_ALLOWED_HOSTS`, limits how often each address may call
  it and how much it may send, and lets no other website call it unless listed in `API_CORS_ORIGINS`.
- Swarms requires LiteLLM 1.76.1, which has known weaknesses in its proxy server. tueswarm never loads
  that server, and a test checks this.

### Opening it to other people

By default neither service asks for a login, and both listen only on your computer. Before changing that:

1. Set `API_AUTH_TOKEN` and `DASHBOARD_PASSWORD` to long random values. Everyone who has the password
   sees all research; there are no separate accounts.
2. Put both behind a reverse proxy that provides HTTPS. Without HTTPS the password can be read on the way.
3. Set `API_ALLOWED_HOSTS` to the API's public name, plus `localhost` for the health check.
4. Tell Uvicorn to trust the proxy, by setting the environment variable `FORWARDED_ALLOW_IPS` to its address. Otherwise all
   visitors look like one address and share one request limit.

For example, with [Caddy](https://caddyserver.com/), which gets the certificates by itself:

```text
research.example.com {
    reverse_proxy 127.0.0.1:8501
}
api.research.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

For anything important, let the proxy ask for a login as well (Caddy's `basic_auth`, or a service such
as oauth2-proxy or Cloudflare Access). Then visitors who are not signed in never reach the dashboard.

## Tests

```bash
pip install -r requirements-dev.txt
pytest                           # free: no keys, no outside network calls
pytest -m integration            # one small real run; needs a filled-in .env and costs money
```

These run the real Swarms agents and workflows. Only the network is replaced. Two more sets start the
whole application, with a stand-in for the model and the search engine:

```bash
playwright install chromium
pytest -m e2e                    # the API and dashboard as processes, used through a real browser
python -m tests.docker_smoke     # the Docker setup: health, volume, a killed container, backup
```

GitHub runs all of them on every change, and checks the dependencies and the image for known weaknesses.

## Project layout

```text
app/            Streamlit dashboard
api/            FastAPI service
agents/         Each agent's instructions, and the code that checks its output
orchestration/  Swarms workflows, run state and spending limits
tools/          Search, page reading, citations, source scoring, safety
models/         Data structures
database/       Storage, upgrades and backup
reports/        Markdown and PDF output
services/       Runs research for the dashboard and API
config/         Settings, logging and metrics
dev/            Limits for AI coding agents working on this project (AGENTS.md)
tests/
```

## Limitations

- A matching quote proves that a source said something, not that it is true. Whether the quote
  supports the claim is still a model's judgement.
- Source scores are simple rules based on site, type, date and similar signals.
- Papers are read in full only when an open-access PDF can be downloaded. Otherwise only the abstract
  is used, and sample sizes and methods are often unavailable.
- Scanned PDFs, pages behind a login and pages that need JavaScript cannot be read. When the search engine
  gave an excerpt, it is used and labelled as an excerpt.
- Sources are limited and searches are few, so a report can miss important evidence.
- Do not rely on a report alone for medical, legal or financial decisions.

## Extending it

See [CONTRIBUTING.md](CONTRIBUTING.md) for adding search providers, databases and agents.

## License

[MIT](LICENSE)
