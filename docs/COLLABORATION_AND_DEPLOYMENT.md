# Collaboration and reviewed deployment

## Repository policy

- `main` is protected. Direct pushes, force pushes, and deletion are prohibited.
- Every change is made on a short-lived branch and merged through a pull request.
- A pull request needs one approval, resolved conversations, CODEOWNERS approval
  where applicable, and successful `backend`, `frontend`, and `containers` jobs.
- Use squash merge. Never store production secrets, database dumps, or SSH keys in
  Git.

## Contributor workflow

Before opening a new pull request, verify a recoverable backup of the current
stable production release. Record the deployed source SHA (and any source drift),
image identifiers, migration revision, database backup timestamp/location/checksum,
and isolated restore result. Keep secrets and dumps outside Git. A tag of `main`
alone does not establish a production backup. Local development and tests can
proceed while this evidence is pending; read-only auditor access must not be used
to run backup, restore, or deployment operations.

```bash
git switch main
git pull --ff-only origin main
git switch -c feat/short-description

# edit and test
git add <explicit-files>
git commit -m "feat: short description"
git push -u origin feat/short-description
```

Open a pull request and wait for CI and review. To incorporate newer `main`
without rewriting a shared branch:

```bash
git fetch origin --prune
git switch feat/short-description
git merge origin/main
git push
```

## Backup `main` before every merge

Immediately before merging an approved pull request, the repository owner runs:

```bash
./infra/scripts/backup-main-before-merge
```

The command performs two operations against the current remote `main`:

- moves `production-backup` using `--force-with-lease`, so it always points to
  the version immediately before the next merge;
- creates and pushes an immutable timestamped tag such as
  `production-backup-20260922T010000Z`.

Do not merge when either push fails. Record the emitted full `backup_sha` in the
pull request deployment section. The moving branch is convenient for operators;
the timestamped tag is the durable recovery record.

## Production trust boundary

The VPS uses a repository-scoped, read-only GitHub Deploy Key. Human GitHub
private keys and the temporary security-auditor key must never be copied to the
server. The production `.env`, PostgreSQL volume, TLS material, and backups stay
outside Git.

The VPS mirror is stored at:

```text
/var/lib/carryscope-deploy/repo
```

The live application remains at:

```text
/opt/carryscope
```

`carryscope-deploy-reviewed` accepts only a full 40-character commit SHA that is
an ancestor of `origin/main`. It obtains an exclusive lock, stops currently
active CarryScope application timers, creates and verifies a database backup,
exports the reviewed commit, preserves `.env` and `backups/`, builds containers,
runs the forward migration, checks origin health, records the deployed SHA, and
restores only the timers that were active before deployment.

Legacy operator artifacts under `deploy-backups/`, `infra-staging/`,
`.ui-backup/`, and `*.pre-origin` are also protected from deployment cleanup.
They are not authoritative application source and should be moved to controlled
backup storage during a separate reviewed maintenance window.

Inspect without changing production:

```bash
sudo carryscope-deploy-reviewed --check <FULL_COMMIT_SHA>
```

Deploy after PR approval and green CI:

```bash
sudo carryscope-deploy-reviewed <FULL_COMMIT_SHA>
```

The deployment script does not perform an automatic database downgrade. If a
release fails after migration, keep the database at its current revision and
prepare a forward-fix migration. Re-deploying an older application SHA is an
explicit operator decision and is allowed only after compatibility review.
