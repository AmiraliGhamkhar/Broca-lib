# Production Deployment Templates (Altare Sandbox / Ubuntu 24.04)

These templates support persistent Linux deployment of Broca Library outside the
Git checkout (`/opt/broca-lib`) with persistent state under `/var/lib/broca`:

- `broca.env.example` — Template for `/etc/broca/broca.env` (`0640`, `root:broca`).
- `broca-bot.service` — `systemd` service unit (use when `systemd` is PID 1).
- `broca-backup.service` & `broca-backup.timer` — Optional daily SQLite online backup timer for `systemd`.
- `supervisor-broca-bot.conf` — `supervisord` program config (use when `systemd` is not running in the sandbox).

See [docs/DEPLOYMENT_FA.md](../docs/DEPLOYMENT_FA.md) for the complete Persian
Altare Sandbox setup, installation, backup/restore, update, and verification guide.
