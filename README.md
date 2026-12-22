# claude-plugins

A [Claude Code](https://claude.com/claude-code) plugin marketplace.

## Plugins

| Plugin | What it does |
|---|---|
| [**pygate**](plugins/pygate/README.md) | Quality gate for Python repos: ruff and ty block Claude from finishing a turn until the code is clean, and failing tests wake Claude to fix them. Commands: `/pygate:status`, `/pygate:doctor`. |

## Install

Add the marketplace once:

```bash
claude plugin marketplace add sudo-shulgi/claude-plugins
```

Then install a plugin. pygate is best installed per repo, from inside the repo:

```bash
claude plugin install pygate@sudo-shulgi --scope project
```

Update later:

```bash
claude plugin marketplace update sudo-shulgi
claude plugin update pygate@sudo-shulgi
```

## Layout

```
.claude-plugin/marketplace.json   # list of plugins in this marketplace
plugins/<name>/                   # one directory per plugin
  .claude-plugin/plugin.json
  README.md
```

## License

[MIT](LICENSE)
