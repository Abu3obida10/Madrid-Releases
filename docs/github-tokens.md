# Which GitHub token does what

Two tokens are in the vault for `Abu3obida10/Madrid-Releases`, and they do not do the same jobs. Using the
wrong one costs a round trip and reads like a permissions bug.

| vault entry | git push | workflow_dispatch | api.github.com read |
| --- | --- | --- | --- |
| `GitHub token (Arda-TV)` | **yes** | no (403 `Resource not accessible by personal access token`) | yes: runs, jobs, job logs |
| `GitHub token (Madrid-Releases dispatch)` | no (403 `Permission to Abu3obida10/Madrid-Releases.git denied`) | **yes** (204) | yes: runs, jobs, job logs |

Measured 2026-12-12 01:11-01:14 EET on main:

- `git push origin HEAD:main` with the Arda-TV token: accepted.
- `POST /actions/workflows/<wf>/dispatches` with the Arda-TV token: 403.
- `POST /actions/workflows/refresh-centre.yml/dispatches` with the dispatch token: 204.
- `git push` with the dispatch token: 403, `Permission to Abu3obida10/Madrid-Releases.git denied to
  Abu3obida10` - the token is accepted, then refused for contents. It is not an expired credential.

## Getting them into a shell

    tools vault write-file --name "GitHub token (Arda-TV)" --key password --return-channel none
    tools vault write-file --name "GitHub token (Madrid-Releases dispatch)" --key password --return-channel none

Both write a mode-0600 file in the sandbox at the returned path and never print the value. Read it inside the
command that needs it, never echo it, and delete the file when the work is done:

    TOKF=/home/sandbox/.vault/github-token-arda-tv-eea88d/password
    git -c credential.helper='!f(){ echo username=x-access-token; echo password=$(cat "$TOKF"); }; f' push origin HEAD:main
    rm -f "$TOKF"

`tools vault write-file` must run in the tools box; the file it returns lives in the workspace box. Calling it
from a workspace-box shell fails silently and the push then fails with "could not read Username", which reads
like a credential problem and is a wrong-box problem.
