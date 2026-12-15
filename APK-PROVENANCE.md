# Published APKs and where their source lives

Each row is a file on the `apk` branch, measured from the bytes themselves
(`stat`, `sha256sum`), next to the commit its file name claims. The right-hand
column is the answer from
`GET /repos/Abu3obida10/Real-TV/commits/<sha>`: `422` means that commit does not
exist in the repository, so the binary cannot be rebuilt from anything anyone
can see. A rebase rewrites hashes, so a build made on a box before it pushed
lands here as a commit nobody can check out.

| APK | bytes | sha256 | versionCode | commit in the name | that commit in the repo |
|---|---|---|---|---|---|
| arda-v0.1.72-172-cab92c5.apk | 3,298,604 | `956f1d95770c9db7db646abdc15eb6909c212016b3a0e31c47c2aa15abbc7681` | 172 | `cab92c5` | no (422) |
| arda-v0.1.73-173-5f410d85.apk | 3,376,476 | `5f410d856157fbd7c774df0b15757cfec9ed3778ccd4bfbb3dfb00e8bc41e2e7` | 173 | `5f410d85` | no (422) |
| arda-v0.1.75-175-fe7ecc98.apk | 3,376,476 | `fe7ecc98787303e6343f15255ee9771591064ec930e94962216133f6303fae5f` | 175 | `fe7ecc98` | no (422) - pre-rebase commit |
| arda-v0.1.445-640-70cb745.apk | 6,181,590 | `e67ee4f12f8ab3a6aa9ecc2300be5894b3775aafda8ed2f8b45544f1c70f4205` | 640 | `70cb745` | yes |

**175: source not provable.** Its commit `fe7ecc98` was rewritten by the rebase
that produced `0be619a` on `build-tree`, so no render of 175 can be attributed
to a commit. It stays in this ledger for the record and carries no report.

A build is only worth photographing when the `apk` branch also carries
`provenance.json` for it:

```json
{"versionCode": 176, "sha256": "<64 hex of the published bytes>",
 "sourceCommit": "<full sha of a commit in this repository>",
 "sourceRef": "build-tree", "builtAt": "2026-12-09T07:20:00Z"}
```

`scripts/check_provenance.py` stops the run before the emulator boots when that
file is missing, when the hash does not match the published bytes, or when the
commit in the name and the commit in the record disagree.
