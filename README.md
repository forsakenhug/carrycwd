# CarryCwd

**Switch worktrees, not projects.** CarryCwd finds the same monorepo subdirectory in an existing Git worktree. Start in `repo/apps/mobile` and target `feature/mobile`; it resolves `feature-worktree/apps/mobile`, not the checkout root.

Why this matters: a launcher that starts at the root can miss your subproject's skills, editor settings, and scripts that depend on the current directory. Developers reported this in [T3 Code #16524](https://github.com/pingdotgg/t3code/issues/16524) and [Zed #57326](https://github.com/zed-industries/zed/discussions/57326).

## Try it

Requires Python 3.10+ and Git. Clone this repository or [download the single script](https://github.com/forsakenhug/carrycwd/blob/main/carrycwd.py). No Python dependencies, hooks, installation, or accounts. Existing worktrees only.

From your project's current directory:

```sh
python /path/to/carrycwd.py --branch feature/mobile
```

The command emits exactly one path. For a detached worktree, pass its exact root instead:

```sh
python /path/to/carrycwd.py --worktree /projects/feature-tree
```

### Terminal shortcuts

Bash or Zsh:

```sh
target=$(python /path/to/carrycwd.py --branch feature/mobile) && cd -- "$target"
```

PowerShell:

```powershell
$target = python D:/Tools/carrycwd.py --branch feature/mobile
if ($LASTEXITCODE -eq 0) { Set-Location -LiteralPath $target }
```

### Integrations

Call the script with `--from` set to the project's original working directory, then hand JSON `cwd` to your editor or shell launcher:

```sh
python /path/to/carrycwd.py --from /projects/main/apps/mobile --branch feature/mobile --json
```

It returns `cwd`, `worktree`, `project`, `branch`, and `head`. Pass `--expect-head` with a full commit ID when your launcher already knows the revision it wants. Exit 2 means resolution failed; leave the project where it is. The script prints errors to stderr, never a fallback destination. Treat the returned path as data, not shell code.

CarryCwd is a read-only resolver. It doesn't create or switch branches, change your editor's binding, execute project scripts, or patch T3 Code or Zed. It refuses missing project folders, unrelated worktrees, outside-directory links, and nested repositories. Use a native worktree manager for creation and cleanup. The resolver is useful on its own, especially for scripts that just need the correct working directory.

## Verify locally

```sh
python -B -m unittest discover -s tests -v
```

Tests create disposable repositories and linked worktrees. See the [Git worktree porcelain reference](https://git-scm.com/docs/git-worktree#_list_output_format) for the Git interface the script reads.
