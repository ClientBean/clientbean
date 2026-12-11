<div align="center">

<a href="https://clientbean.github.io/"><img src=".github/assets/hero.gif" width="860" alt="ClientBean finding clients from the terminal"></a>

<h1>ClientBean</h1>

**Plant one line. Grow clients.**

Say who you want. ClientBean finds the businesses, reads their websites,<br>
looks up the owner and their email, and drafts the first message.

[![npm](https://img.shields.io/npm/v/clientbean?style=for-the-badge&color=f2b21b&labelColor=10231c)](https://www.npmjs.com/package/clientbean)
[![Tests](https://img.shields.io/github/actions/workflow/status/ClientBean/clientbean/tests.yml?style=for-the-badge&label=tests&labelColor=10231c)](https://github.com/ClientBean/clientbean/actions/workflows/tests.yml)
[![Stars](https://img.shields.io/github/stars/ClientBean/clientbean?style=for-the-badge&color=f2b21b&labelColor=10231c)](https://github.com/ClientBean/clientbean/stargazers)
[![Licence](https://img.shields.io/badge/licence-MIT-6fd39d?style=for-the-badge&labelColor=10231c)](LICENSE)

[**Website**](https://clientbean.github.io/) · [**Install**](#install) · [**Report a bug**](https://github.com/ClientBean/clientbean/issues/new?template=bug.yml) · [**Suggest an idea**](https://github.com/ClientBean/clientbean/issues/new?template=idea.yml) · [**Contribute**](CONTRIBUTING.md)

<a href="https://buymeacoffee.com/haaardikkk"><img src="https://img.shields.io/badge/Buy%20me%20a%20coffee-ffdd00?style=for-the-badge&logo=buymeacoffee&logoColor=black" height="42" alt="Buy me a coffee"></a>

</div>

## Install

```
npx clientbean
```

That is all. It opens a menu and walks you through the rest. You need [Node.js 18+](https://nodejs.org)
and Python 3.11+ (or [uv](https://docs.astral.sh/uv/)).

Want to keep it? Run `npm install -g clientbean`, then type `clientbean` or just `bean` any time.

## From one bean to a full basket

| 🌱 Plant a line | 🌿 Let it grow | 🫘 Pick your clients |
|---|---|---|
| Type who you want. Any trade, any place, any need. | Four agents plan the search, find businesses, read their sites and score each one. | Every lead comes with contact details and a first email. Nothing is sent until you press send. |

<div align="center">
<img src=".github/assets/dashboard-tour.gif" width="860" alt="A tour of the ClientBean dashboard">
<p><sub>The dashboard, with made-up example leads.</sub></p>
</div>

## After the hunt

- **Follow-ups:** reminds you who has not answered, and writes the next email
- **Replies:** watches your inbox and moves people who answered to Talking
- **Website check:** scores a lead's website and makes a one-page report to send them
- **Your taste:** thumbs up or down, and the next hunt ranks better
- **Email checker:** catches dead addresses before you send
- **Their language:** writes to a Lisbon bakery in Portuguese, with an English copy for you
- **Morning message:** your 5 best new leads on Telegram, Discord, Slack or email

## Try these

```
clientbean hunt "dental clinics in Pune that need a website"
clientbean hunt "bakeries in Lyon" --sell "oven repair" --limit 100
clientbean hunt "trucking companies in Texas" --247
```

<details>
<summary><b>All commands</b></summary>

| Command | What it does |
|---|---|
| `clientbean` | Open the app |
| `clientbean test` | Try it for free, step by step |
| `clientbean open` | Open the dashboard in your browser |
| `clientbean hunt "<who to find>"` | Find clients from the terminal |
| `clientbean leads --csv leads.csv` | Export your leads |
| `clientbean providers` | Connect AI, web search, Facebook ads and Hunter |
| `clientbean cloud deploy` | Run 24/7 on your own Linux server |
| `clientbean autostart on` | Start with this computer |
| `clientbean doctor` | Check that everything works |

</details>

## Where leads come from

| Source | Key needed |
|---|---|
| OpenStreetMap businesses | none |
| People asking for help now: Freelancer, Bluesky, Hacker News | none |
| Web search | Tavily, Brave, Serper, Exa, SerpApi, Firecrawl or SearXNG |
| Google Places | Google Places |
| Businesses running Facebook and Instagram ads | SearchApi (every country) or Meta Ad Library (EU and UK) |
| Owner names and emails | Hunter |

It works with no keys at all. Each one you connect makes hunts better. For the AI, use
Gemini, Groq, OpenAI, Claude and others, or run it free on your own computer with Ollama.

<div align="center">
<img src=".github/assets/lead.png" width="860" alt="One lead, with the owner, contact details and a reason to write">
</div>

## Your data stays yours

Keys, leads and logs live in `~/.clientbean` on your computer. The app only listens on your own machine,
and no email goes out without you pressing send. More in [SECURITY.md](SECURITY.md).

## Help it grow

- 🐛 **Something broke?** [Report a bug](https://github.com/ClientBean/clientbean/issues/new?template=bug.yml)
- 💡 **Have an idea?** [Suggest it](https://github.com/ClientBean/clientbean/issues/new?template=idea.yml)
- 💬 **Have a question?** [Ask in Discussions](https://github.com/ClientBean/clientbean/discussions)
- 🛠️ **Want to code?** Read [CONTRIBUTING.md](CONTRIBUTING.md), then pick a [good first issue](https://github.com/ClientBean/clientbean/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22)
- ⭐ **Short on time?** A star helps other people find it

## Support it

ClientBean is free and open source. If it found you a client, a small coffee keeps it growing.

<div align="center">
<a href="https://buymeacoffee.com/haaardikkk"><img src="https://img.shields.io/badge/Buy%20me%20a%20coffee-ffdd00?style=for-the-badge&logo=buymeacoffee&logoColor=black" height="48" alt="Buy me a coffee"></a>
</div>

## People

<a href="https://github.com/haaardikkk"><img src="https://github.com/haaardikkk.png?size=96" width="64" height="64" alt="haaardikkk"></a> <a href="https://github.com/tushargirdhar505"><img src="https://github.com/tushargirdhar505.png?size=96" width="64" height="64" alt="tushargirdhar505"></a> <a href="https://github.com/claude"><img src="https://github.com/claude.png?size=96" width="64" height="64" alt="claude"></a>

[@haaardikkk](https://github.com/haaardikkk) · [@tushargirdhar505](https://github.com/tushargirdhar505) · [@claude](https://github.com/claude) · and maybe you next

<div align="center">
<a href="https://clientbean.github.io/"><img src=".github/assets/sunrise.gif" width="860" alt="ClientBean"></a>
<p><sub>MIT licence. Made to be shared.</sub></p>
</div>
