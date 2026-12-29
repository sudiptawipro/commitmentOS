# CommitmentOS auditor plugin

Lata, Ovenly's auditor, reads the shared memory from her own Claude app. She can ask "show every credit for Nimbus, who approved it and why", and she is refused if she tries to change anything.

It has two parts:

- **The connection** (`.mcp.json`): the CommitmentOS server at `http://127.0.0.1:8765/mcp`, with the auditor's token.
- **The skill** `audit-a-customer`: how to read a customer for an audit, and how to answer.

Read-only is not in this plugin. The server maps the token to the auditor, whose role has no write rights. So every write tool answers `PERMISSION_DENIED_READ_ONLY`, whatever prompt or app is used.

## Settings

| Variable | What it is |
| --- | --- |
| `COMMITMENTOS_AUDITOR_TOKEN` | The same value as `AUDITOR_TOKEN` in the repo's `.env` |
| `COMMITMENTOS_URL` | Optional. The server's MCP address, if it isn't `http://127.0.0.1:8765/mcp` |

## Use it with Claude Code

```
export COMMITMENTOS_AUDITOR_TOKEN="$(grep '^AUDITOR_TOKEN=' .env | cut -d= -f2-)"
claude --plugin-dir plugins/commitmentos-auditor
```

## Use it with Claude Desktop

Claude Desktop's chat starts local servers as commands, so it uses `ovenly connect` instead of this folder's `.mcp.json`. See "Lata in Claude Desktop" in the repo's README.
