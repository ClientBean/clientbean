# ClientBean

![ClientBean: plant one line, grow clients](.github/assets/banner.png)

[![npm](https://img.shields.io/npm/v/clientbean?color=f2b21b&label=npm)](https://www.npmjs.com/package/clientbean) [![licence](https://img.shields.io/badge/licence-MIT-10231c)](LICENSE) [![Buy me a coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-f2b21b?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/haaardikkk)

**Plant one line. Grow clients.**

Find clients for anything you sell. Say who you want, and ClientBean finds the businesses, reads their
websites, looks up the owner and their email, and drafts the first message.

## Install

Needs Node.js 18+ and Python 3.11+ (or [uv](https://docs.astral.sh/uv/)).

```
npx clientbean
```

Or install it once, then type `clientbean` whenever you want it:

```
npm install -g clientbean
clientbean
```

To run it straight from this folder, before it is published to npm: `node bin/clientbean.js`

## Use

| Command | What it does |
|---|---|
| `clientbean` | Open the app |
| `clientbean test` | Try it for free, step by step |
| `clientbean open` | Open the dashboard in your browser |
| `clientbean hunt "dental clinics in Pune that need a website"` | Find clients from the terminal |
| `clientbean leads --csv leads.csv` | Export your leads |
| `clientbean providers` | Connect AI, web search, Facebook ads and Hunter |
| `clientbean cloud deploy` | Run 24/7 on your own Linux server, over SSH |
| `clientbean autostart on` | Start with this computer |
| `clientbean doctor` | Check that everything works |

`bean` is a shorter name for the same command.

## Where leads come from

| Source | Key |
|---|---|
| OpenStreetMap businesses | none |
| People asking for help now: Freelancer, Bluesky, Hacker News | none |
| Web search | Tavily, Brave, Serper, Exa, SerpApi, Firecrawl or SearXNG |
| Google Places | Google Places |
| Businesses running Facebook and Instagram ads | SearchApi (every country) or Meta Ad Library (EU and UK) |
| Owner names and emails | Hunter |

Everything connected is used automatically in every hunt. Hunter spends a credit only on leads that
score well, and Facebook ads are limited to 8 searches per hunt.

## Your data

Keys, leads and logs live in `~/.clientbean`. Nothing is sent to anyone without you pressing send.
The app listens on `127.0.0.1` only.

## Develop

```
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest
npm --prefix frontend install
npm run build                # builds the dashboard into dashboard/
node bin/clientbean.js
```

`app/` is the engine and API, `frontend/` the dashboard source, `cli/` and `bin/` the command,
`website/` the public site.

[Buy me a coffee](https://buymeacoffee.com/haaardikkk). Developed by one developer. MIT licence.
