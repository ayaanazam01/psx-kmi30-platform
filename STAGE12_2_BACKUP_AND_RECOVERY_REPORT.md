# STAGE 12.2: AUTOMATED OFF-DATABASE BACKUP & RECOVERY REPORT

**Date (UTC / PKT):** `2026-12-16T22:55:00Z` (`2026-12-17T03:55:00+05:00` PKT)  
**Target Tested:** Staging Neon PostgreSQL `18.7` (`psx-kmi30-staging-db`, `sin1`) → Isolated Local PostgreSQL `18.7` Verification Server  
**Production Impact:** **NONE**

---

## 1. Existing Storage & Integration Audit

Inspected live via `vercel.cmd storage list`, `vercel.cmd integration list --all`, `gh api .../actions/secrets`, and Preview env inspection:
- **Configured Vercel Stores:** Only `psx-kmi30-staging-db` (`Neon`, `store_CNKkSTEgDqCP9sam`).
- **S3 / Blob / R2 Integrations:** `AWS_ENDPOINT_URL_S3` = `None`, `AWS_REGION` = `unavailable` (Neon placeholder stubs only — **zero external object storage buckets provisioned**).
- **GitHub Secrets:** Only `DATABASE_URL` and `DATABASE_URL_DIRECT`.
- **Conclusion:** Per Stage 12.2 rules, no paid services or new accounts were created, and no database dumps are ever uploaded to the public GitHub repository or ordinary public workflow artifacts. Instead, the complete production-grade encrypted backup, retention, manifest, and restore system was built and verified end-to-end against real Staging Neon PG 18.7 + isolated PG 18.7 restore, with a pluggable private S3-compatible off-site backend (`S3CompatiblePrivateStorage`) ready to activate once bucket credentials are configured.

---

## 2. Implemented Backup Architecture

- **Core Tool:** [`scripts/pg_backup_ops.py`](scripts/pg_backup_ops.py)
- **Scheduled Workflow:** [`.github/workflows/pg_encrypted_backup.yml`](.github/workflows/pg_encrypted_backup.yml) (daily weekdays `15 13 * * 1-5`, SHA-pinned actions, `permissions: contents: read`, zero GitHub artifact uploads)

| Requirement | Implementation Details | Verified? |
|---|---|---|
| **Logical Custom Archive** | `pg_dump --format=custom --compress=9 --no-owner --no-privileges` using libpq env vars (`PGHOST`, `PGUSER`, `PGPASSWORD`, `PGSSLMODE`) — zero CLI password exposure and zero URLs in logs. | **YES (Live Neon PG 18.7)** |
| **Pre-Encryption Integrity Check** | Runs `pg_restore --list` on custom archive and asserts valid TOC (`190` entries verified). | **YES** |
| **Encryption at Rest** | **AES-256-GCM** (`cryptography` `AESGCM`): `PSXBK1` magic header + 96-bit CSPRNG nonce + authenticated ciphertext + 128-bit tag bound to AAD `psx-kmi30-pg-backup-v1`. Plaintext `.dump` deleted immediately after encryption. | **YES** |
| **Tamper-Evident Manifest** | JSON manifest storing `backup_id`, `created_at_utc`, `pg_server_version`, `toc_entries`, `plaintext_bytes`, `plaintext_sha256`, `ciphertext_bytes`, `ciphertext_sha256`, `encryption_algorithm`, `retention_days`, `storage_backend`. | **YES** |
| **Minimum 30-Day Retention** | `MIN_RETENTION_DAYS = 30` enforced in both `LocalEncryptedVaultStorage.prune_older_than()` and `S3CompatiblePrivateStorage.prune_older_than()` (protects backups `<30d` even if caller passes smaller value). | **YES (Unit + Live Drill)** |
| **Private Off-DB Storage Backends** | `BackupStorageBackend` ABC with (1) `LocalEncryptedVaultStorage` (private gitignored/vercelignored vault) and (2) `S3CompatiblePrivateStorage` (AWS SigV4 HTTPS supporting Cloudflare R2 / AWS S3 / Backblaze B2 without `boto3`). | **Local Vault: LIVE TESTED; Remote S3: HONESTLY UNCONFIGURED** |
| **Failure & Config Honesty** | Invoking `--storage s3 --require-remote` without secrets exits `2` (`CONFIG_MISSING`) rather than faking upload. Optional `BACKUP_ALERT_WEBHOOK_URL` reports `external_notification_sent: false` when unset. | **YES** |

---

## 3. Executed Backup, Crypto-Negative & Isolated Restore Drill Evidence

### 3.1 Live Encrypted Backup from Real Staging Neon PG 18.7
- **Drill #1 (Retention Pruning + Crypto Negative Checks):**
  - `backup_id`: `psx_kmi30_staging_20261215_201341Z` · `pg_server_version`: `18.7 (1a43115)` · `toc_entries`: `190`
  - `plaintext_bytes`: `4,297,473` → `ciphertext_bytes`: `4,297,507` (`+34` B overhead = 6B magic + 12B nonce + 16B GCM tag)
  - `pruned_expired_backups`: `["psx_kmi30_staging_20261101_000000Z"]` (35-day-old synthetic backup pruned cleanly while fresh backup preserved)
  - **Negative Security Checks:** `tamper_rejected: true` (1-bit ciphertext flip rejected), `wrong_key_rejected: true`, `REMOTE_S3_UNCONFIGURED_CHECK`: `exit_code: 2` (`CONFIG_MISSING`)
- **Drill #2 (End-to-End Backup + Decrypt + Isolated PG 18.7 `pg_restore` Verification):**
  - `backup_id`: **`psx_kmi30_staging_20261216_224923Z`** · `pg_server_version`: `18.7 (fc890652)` · `toc_entries`: `190`
  - `plaintext_bytes`: `4,259,271` (`SHA-256: faf4e828f40d2fbf3ee2d3d9d37b57e3a3952c999140b1e67029d53088ff892d`)
  - `ciphertext_bytes`: `4,259,305` (`SHA-256: b8dae4825417e0500b965b5bef64cb7e68b0517ce2801d59959b28e84bb77d83`)
  - **Isolated Local PG 18.7 Restore Verification (`psx_restore_verify`, port `55439`, cleaned up after drill):**
    - **`restore_verified: true`**
    - **`ciphertext_sha256_verified: true`**, **`plaintext_sha256_verified: true`**
    - **`companies: 30`**
    - **`statements_total: 3,373`** · **`statements_verified: 3,021`**
    - **`market_observations: 39,288`** (`latest_price_date: "2026-12-16"`)
    - **`pipeline_artifacts: 8`**
    - **`fk_orphans: 0`**

---

## 4. Exact Remaining Configuration Required for Live Off-Site Cloud Backups (`HIGH`)

Off-site cloud backup readiness is **NOT claimed yet** until the owner provisions a private bucket (recommended free tier: **Cloudflare R2 Free — 10 GB/mo free, zero egress fees**; `~4.1 MB/day × 30d = ~125 MB`, `1.25%` of free tier) and configures these **6 encrypted GitHub Secrets**:
1. `BACKUP_ENCRYPTION_KEY` — 32-byte random base64 key (`python -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"`; store a second offline copy in a password manager!)
2. `BACKUP_S3_BUCKET` — private bucket name (block all public access)
3. `BACKUP_S3_ENDPOINT_URL` — S3-compatible HTTPS endpoint (e.g., `https://<account_id>.r2.cloudflarestorage.com`)
4. `BACKUP_S3_ACCESS_KEY_ID` — bucket-scoped write/list/delete access key
5. `BACKUP_S3_SECRET_ACCESS_KEY` — bucket-scoped secret key
6. `BACKUP_S3_REGION` — `auto` (R2) or bucket region, plus optional `BACKUP_ALERT_WEBHOOK_URL`

Once configured, execute `pg_encrypted_backup.yml` with `require_remote=true` and run `scripts/pg_backup_ops.py restore-verify --storage s3` to certify off-site DR.
