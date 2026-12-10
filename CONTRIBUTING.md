# Help ClientBean grow

Thanks for being here. You do not need to write code to help.

## Without code

- **Report a bug:** [open a bug report](https://github.com/ClientBean/clientbean/issues/new?template=bug.yml). Say what you did, what happened, and what you expected.
- **Suggest an idea:** [open an idea](https://github.com/ClientBean/clientbean/issues/new?template=idea.yml). Tell us what you are trying to do, not only the feature.
- **Suggest a place to find leads:** [tell us about it](https://github.com/ClientBean/clientbean/issues/new?template=source.yml).
- **Ask or share:** use [Discussions](https://github.com/ClientBean/clientbean/discussions).

Please never paste API keys, real leads or other people's contact details.

## With code

1. Fork the project and make a branch.
2. Set it up:

   ```
   pip install -r requirements.txt -r requirements-dev.txt
   npm --prefix frontend install
   npm run build
   node bin/clientbean.js
   ```

3. Make one change at a time.
4. Check it:

   ```
   python -m pytest
   npm --prefix frontend run build
   ```

5. Open a pull request and say what changed and why.

For anything big, open an issue first so nobody's work is wasted.

## Where things are

| Folder | What is in it |
|---|---|
| `app/` | The engine and API (Python, FastAPI, SQLite) |
| `cli/`, `bin/` | The `clientbean` command (Node, no dependencies) |
| `frontend/` | The dashboard (React, TypeScript) |
| `website/` | The public site |
| `tests/` | The tests |

## Good first changes

- **Another AI service:** add it to `app/providers.json`.
- **Another place to find leads:** look at the `app/services/sources_*.py` files.
- **Clearer words:** anywhere in the app, the website or these pages.

## House rules

- Short, plain words on every screen.
- The command stays free of dependencies.
- Nothing is ever sent without the person pressing send.
- Only public information, read politely. No getting around logins or CAPTCHAs.

By taking part you agree to the [code of conduct](CODE_OF_CONDUCT.md), and that your work is shared under the [MIT licence](LICENSE).
