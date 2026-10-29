---
name: gh-attach
description: "Use when attaching local files to GitHub issues, pull requests, or comments, including screenshots and recordings. Prefer native gh --attach for images and videos. Use the bundled uploader for PDFs, ZIPs, logs, or Markdown links without posting. Only the bundled uploader requires a browser session cookie."
argument-hint: <file> [file...] [--repo owner/repo]
allowed-tools: Bash(bash:*), Bash(gh:*), Bash(curl:*), Bash(jq:*), Bash(file:*)
---

# Attach files to GitHub

Choose the upload path from the file type and the user's authorized action. A request to upload attachments does not authorize creating or editing an issue, pull request, or comment.

## Native media uploads

Prefer native `--attach` when the user authorizes publishing or editing content with images or videos. Require `gh` 2.99.0 or later, supported OAuth or PAT authentication, and repository write access.

Use `--attach` on `gh issue` and `gh pr` create, edit, and comment commands. Uploads use normal `gh` authentication. Images render inline and videos render as players.

```fish
gh pr comment 123 --body-file comment.md --attach './screenshot.png#Error dialog' --attach demo.webm
gh pr edit 123 --attach screenshot.png
```

Repeat `--attach` for multiple files. When the body references an attached local file, `gh` rewrites the path to the uploaded URL and preserves its alt text. Unreferenced attachments append to the body. An edit with only `--attach` preserves the existing body.

A non-zero exit status does not prove that nothing was posted. Inspect any returned URL and existing content before retrying. Never rerun `create` if the issue or PR already exists. Retry only failed attachments. For comments, identify the posted comment and preserve its full body. Do not use `--edit-last` until the target comment is confirmed.

GitHub App token support depends on the upload endpoint. Check [the upstream issue](https://github.com/cli/cli/issues/14309) for current support. Never switch to another account's browser cookie without authorization.

## Script fallback

Use the script for:

- PDFs, ZIPs, logs, and other file types outside native media support.
- Uploads that return Markdown without creating or editing an issue, PR, or comment, including attachments for a draft.
- Native uploads that reject the available credential, when the user has authorized a suitable browser session.

The script is `gh-attach.sh` in this skill's directory, written `$SKILL_DIR` below. The harness gives that location when it loads the skill. Never search the filesystem for it.

The script uploads assets to GitHub even when no body is posted. A draft-only request does not authorize uploads unless the user requests them.

### Prerequisites

- `curl`, `jq`, `file`, and `gh` on `PATH`. `--firefox` also requires `sqlite3`.
- An authenticated `gh` session for repository lookup, plus a github.com `user_session` cookie from an account with repository write access. A `gh` OAuth token does not authenticate the script's upload endpoint.

The script resolves the cookie in this order: `--token`, `$GH_SESSION_TOKEN`, `${XDG_CONFIG_HOME:-~/.config}/gh-attach/token`, then `--firefox`.

### Cookie setup

For Chrome, Edge, or Brave, open a logged-in github.com page. In DevTools, select Application, Storage, Cookies, and `https://github.com`. Copy the `user_session` value. `--firefox` reads the first Firefox profile found. Check its signed-in GitHub account in the browser before uploading.

Prefer a dedicated token file outside repositories and shell configuration. Reading it on demand keeps the cookie out of unrelated child processes' environments.

```fish
mkdir -p ~/.config/gh-attach
printf '%s' '<cookie value>' > ~/.config/gh-attach/token
chmod 600 ~/.config/gh-attach/token
```

The script also accepts `GH_SESSION_TOKEN`. Keep the raw cookie out of dotfiles repositories and project files.

### Uploads

```fish
bash "$SKILL_DIR/gh-attach.sh" report.pdf --repo owner/repo
bash "$SKILL_DIR/gh-attach.sh" screenshot.png demo.webm
bash "$SKILL_DIR/gh-attach.sh" --firefox build.log
```

Without `--repo`, the script infers the repository from the current Git workspace. Each successful upload prints one Markdown image, bare video URL, or download link. Save that output for the draft or an authorized publishing step.

For an authorized comment containing a PDF and a screenshot, save the download link first:

```fish
bash "$SKILL_DIR/gh-attach.sh" report.pdf --repo owner/repo > attachment.md
```

Check the returned URL before posting. Follow redirects and use the same GitHub session. HTTP 200 confirms that the asset resolves. The script does not detect every HTTP upload failure.

Once the link resolves, append it to the body and post:

```fish
printf '\n\n' >> comment.md &&
  cat attachment.md >> comment.md &&
  gh pr comment 123 --repo owner/repo --body-file comment.md --attach screenshot.png
```

### Security and limits

- The browser cookie grants full account access. Never commit it or paste it into chat, issues, or logs.
- Keep `GH_SESSION_TOKEN` scoped to the upload process. Avoid `--token`, which exposes the cookie in process arguments. The script also passes the cookie to `curl` in process arguments.
- Signing out or session expiry invalidates the cookie. If it leaks, revoke the session at GitHub Settings, Sessions.
- Use an authorized dedicated bot account for shared or CI uploads.
- The script uses an undocumented endpoint and returns a non-zero exit status on detected failures. Attachments inherit repository visibility.
