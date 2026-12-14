# The command-line look: Tasks' notes

[cli-look.md](cli-look.md) is the command-line rules page every Poisson Labs tool keeps word for word. This page holds what is Tasks' own beside it.

## Differences

- **2026-12-14, rule 10: a price you give `init` is kept as a number.** `init --price` and the price question save the three figures in `tasks.toml` as numbers in their shortest form, so `0.050` is saved as `0.05` and `0.00001` as `1e-05`. The guided session's `settings` view prints the figures as `tasks.toml` writes them, so a price you write into the file yourself is printed as you wrote it, and a price `init` saved is printed in the form it was saved in.
