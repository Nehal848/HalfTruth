# Backup & Restore Runbook

- Backup script: [scripts/backup.sh](../../scripts/backup.sh) (or `make backup`).
- Restore script: [scripts/restore.sh](../../scripts/restore.sh) (or `make restore`).
- Tested in [tests/test_backup_restore.py](../../tests/test_backup_restore.py).
- Always run `python manage.py verify_replay --all` after restoring a database snapshot to confirm `GameEventLog` hash chains remain intact.
