# Collaboration and deployment

## Source policy

The production VPS is deployed directly from a clean, committed local Git
worktree. GitHub is a collaboration and off-site source backup, but it is not a
runtime dependency or deployment approval gate.

Never deploy uncommitted files. A production package must be reproducible from
one full 40-character Git SHA, and its SHA-256 checksum is recorded by the VPS.
Production secrets, database dumps, and SSH keys remain outside Git.

For collaboration, continue to use short-lived branches and pull requests when
changes are intended for GitHub. Back up `main` before a merge with:

```bash
./infra/scripts/backup-main-before-merge
```

GitHub synchronization may happen after a stable production observation window.
That delayed synchronization must not rewrite or force-push shared history.

## Direct local deployment

The operator workstation creates a `git archive` from `HEAD`, calculates its
SHA-256 checksum, uploads it over the existing SSH alias, and invokes the
root-owned VPS deployer:

```bash
./infra/scripts/deploy-local var
```

The local helper refuses a dirty worktree. It does not read from or push to
GitHub.

The server-side `carryscope-deploy-package` validates the full Git SHA, archive
location, checksum, safe archive paths, and required project files. It then:

1. acquires the exclusive deployment lock;
2. stops only the CarryScope timers that were active;
3. creates a checksum-verified PostgreSQL backup;
4. installs the release while preserving `.env`, database storage, backups, and
   legacy operator artifacts;
5. builds the migration, API, web, collector, and browser-enabled research
   images;
6. runs the forward migration;
7. starts API and web behind the existing host-managed origin proxy;
8. verifies the public origin health endpoint;
9. refreshes the canonical Variational database snapshot;
10. records the source SHA, archive checksum, source type, previous SHA, and UTC
    deployment time; and
11. restores only timers that were active before deployment.

The production origin proxy is not started through Compose because ports 80 and
443 are already owned by the hardened host-managed proxy.

Deployment state is stored under:

```text
/var/lib/carryscope-deploy/state
```

Checksum-identified releases are retained under:

```text
/var/lib/carryscope-deploy/releases/local-<git-sha>
```

## Preserved controls

Direct deployment removes only the requirement that a release be an ancestor of
GitHub `main`. It does not weaken:

- SSH public-key authentication and Fail2ban;
- Cloudflare-only origin access and host validation;
- the exclusive deployment lock;
- pre-deployment backup and checksum verification;
- forward-only database migrations;
- container hardening and secret isolation;
- health checks and canonical snapshot verification; or
- timer restoration and deployment audit records.

The older `carryscope-deploy-reviewed` GitHub-main deployer remains available as
an explicit fallback, but is not the default production path.

## Rollback boundary

The deployment scripts never downgrade the database automatically. Re-deploying
an older application package is allowed only after confirming it is compatible
with the current migration revision. Otherwise, prepare a forward-fix release.
