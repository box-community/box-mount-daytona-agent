# Box Mount + Daytona: an AI agent working on Box content

An AI agent analyses files that live in **Box**, inside an isolated **Daytona**
sandbox, and puts its results back into Box for people to review. Box content
reaches the sandbox through **[Box Mount](https://blog.box.com/meet-box-mount-box-workspace-sandboxed-ai-agents)**,
which mounts a Box folder at `/mnt/box` as an ordinary directory and keeps it in
sync in both directions.

![The demo: the agent's code on the left, the sandbox's results on the right, synced back to Box](docs/screenshot.png)

You ask a question about `Incoming/q3-sales.csv` in a Box folder. The agent
writes pandas code, runs it in the sandbox against the mounted file, saves a
chart and a markdown summary into `/mnt/box/Reviewed/`, and Box Mount syncs both
files to Box, where they appear in the web app like any other upload.

## How it works

```
 your machine                              Daytona sandbox
┌──────────────────────────────┐         ┌───────────────────────────────────┐
│ FastAPI app + browser UI     │         │ box-mount mount /mnt/box <folder> │
│ LangChain agent (Claude)  ───┼─code───▶│ python: pandas, matplotlib        │
│ Box JWT auth: mints a        │         │   reads  /mnt/box/Incoming/*.csv  │
│ short-lived token per run ───┼─token──▶│   writes /mnt/box/Reviewed/*      │
└──────────────────────────────┘         └─────────────────┬─────────────────┘
                                                           │ Box Mount sync
                                                           ▼
                                                  Box folder (Reviewed/)
```

1. A Daytona sandbox is created and the Box Mount binary is installed into it.
2. The demo folder is mounted at `/mnt/box` (the path Box's own docs use).
3. The agent ([LangChain](https://python.langchain.com) with the
   [`langchain-daytona-data-analysis`](https://pypi.org/project/langchain-daytona-data-analysis/)
   tool) writes Python, which runs in the sandbox against the mounted files.
4. The chart and summary are written to `/mnt/box/Reviewed/` as plain files
   (staged, then renamed in atomically; see below).
5. Box Mount uploads them; the app confirms through the Box API that they arrived.

The UI streams all of it live: the agent's reasoning and code as it's written on
the left, and what the sandbox returns on the right.

## Prerequisites

- [uv](https://docs.astral.sh/uv/) (Python 3.12+)
- A **Daytona** API key: <https://app.daytona.io/dashboard/keys>
- An **Anthropic** API key (or any LangChain chat model via `MODEL`)
- A **Box JWT app** (server authentication; see below)
- The **Box Mount** binary. It's in private preview: request access at
  <https://bit.ly/box-mount-preview> and put it at `vendor/box-mount`.

### Create the Box JWT app

1. In the [Box Developer Console](https://app.box.com/developers/console), create
   a **Platform App** with **Server Authentication (with JWT)**.
2. Under *Configuration*, set the app access to **App Access Only**, enable
   **Write all files and folders stored in Box**, and generate a public/private
   keypair. This downloads the app's config JSON.
3. Have a Box admin authorize the app (*Admin Console → Integrations → Platform Apps Manager*).
4. Save the JSON in this folder as `box-config-jwt.json` (it's git-ignored).
5. Create a Box folder for the demo and **share it with the app's service
   account as Editor**. `./setup.sh` prints the service account's email if the
   folder isn't shared yet.

JWT auth means nothing to paste and nothing that expires mid-demo: every run
mints a fresh short-lived access token on your machine. The private key never
leaves your machine; only that short-lived token is passed into the sandbox,
and the sandbox is deleted at the end of the run.

## Run it

```bash
cp .env.example .env     # fill in the two API keys and BOX_FOLDER_ID
./setup.sh               # installs, checks Box access, seeds the demo folder
./start.sh               # http://127.0.0.1:8000
```

`setup.sh` creates `Incoming/q3-sales.csv` (synthetic Q3 sales: 6,000 orders
over 12 weeks) and an empty `Reviewed/` folder in your Box folder. Run
`uv run python seed_box.py` again any time to reset it.

Open <http://127.0.0.1:8000> and click **Run**. A run takes about a minute.
Then open the folder in the Box web app: `Reviewed/` has the chart and summary.

To check everything end to end from the command line (with `./start.sh`
running): `uv run python smoke_test.py`.

## Project layout

| Path | What it does |
|---|---|
| `app/box_demo.py` | The flow: sandbox, Box Mount install and mount, agent run, sync check |
| `app/agent.py` | Runs the LangChain agent and streams prose, live code and execution events |
| `app/box_auth.py` | Box JWT auth: client and short-lived access tokens |
| `app/events.py` | Server-sent events from blocking SDK calls to the browser |
| `app/main.py` | FastAPI routes |
| `static/index.html` | The single-page UI |
| `seed_box.py` | Resets the Box demo folder |
| `smoke_test.py` | Runs the demo once and verifies both files reached Box |
| `cleanup.py` | Deletes sandboxes left by crashed runs (only this demo's, by label) |

## Things worth knowing

- **Outputs are written atomically.** Box Mount starts uploading a file the
  moment it appears in the mount. If the file is still being written (a large
  PNG takes a moment), that upload fails and isn't retried until a periodic
  resync minutes later. So the agent writes each file to `/home/daytona/out`
  first and then `os.replace`s it into `/mnt/box/Reviewed`: a rename on the
  same filesystem is atomic, so Box Mount only ever sees complete files.
- **The agent only creates new files.** In Box Mount 0.2.0 an edit to a file it
  uploaded moments earlier can be lost, so the system prompt tells the agent to
  write each output file exactly once.
- **The chart you see is the file in Box.** The UI reads the saved PNG back from
  `/mnt/box/Reviewed/` rather than relying on matplotlib capture.
- **Uploads depend on the network.** On a slow connection the final sync check
  can take a while; the UI waits up to four minutes and shows *Still syncing*
  if the files haven't arrived by then. The run then unmounts, which makes Box
  Mount do a final sync, before the sandbox is deleted.
- Built on the Daytona Python SDK 2.x, using its `v0` API namespace
  (`Daytona().v0`).

## Related

- [Box Mount announcement and docs](https://blog.box.com/meet-box-mount-box-workspace-sandboxed-ai-agents)
- [Daytona: analyse data with a LangChain agent](https://www.daytona.io/docs/en/guides/langchain/langchain-data-analysis/)
  (the same agent without Box)
- [Daytona guides](https://github.com/daytona/guides): more agents and frameworks on Daytona

## License

[Apache-2.0](LICENSE)
