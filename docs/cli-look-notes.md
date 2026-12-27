# The command-line look: Tasks' notes

[cli-look.md](cli-look.md) is the command-line rules page every Poisson Labs tool keeps word for word. This page holds what is Tasks' own beside it.

## Differences

- 2026-12-20: rule 3, `serve` over standard input and output. There standard output is the agent's MCP connection and carries MCP and nothing else, so `serve`'s verdict line (`serving  <task> over standard input and output`) and every other line it prints go to standard error.
- 2026-12-20: rules 3, 6 and 9, how `serve` ends. With `--http`, standard output holds the one `serving  <url>` line, or with `--json` the one document, printed when the port opened and before anything was served. How serving ended (`stopped  ended by a signal: ...`, or `stopped  interrupted: ...` on Ctrl-C) goes to standard error, with the exit code, 0 or 130; no stop document follows on standard output, so it stays one document. Over standard input and output that line goes to standard error too.
- 2026-12-27: rules 4 and 13, a next step in another tool. `export --to prove` puts two runs in a Poisson Prove store, and what comes after it is Prove's: its `next:` line is a `poisson-prove diff` command.
