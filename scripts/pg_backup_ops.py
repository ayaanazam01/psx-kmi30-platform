"""
Stage 12.2: Production-Grade Encrypted Off-Database PostgreSQL Backup, Verification, Retention & Restore Tool.

Capabilities:
  1. Logical custom-format backup via `pg_dump --format=custom --compress=9 --no-owner --no-privileges`
     with credentials passed strictly via libpq env vars (zero CLI password exposure, zero URLs in logs).
  2. Pre-encryption archive integrity verification via `pg_restore --list`.
  3. Authenticated encryption at rest using AES-256-GCM (`PSXBK1` header + 12-byte CSPRNG nonce + ciphertext + 16-byte tag).
  4. Tamper-evident SHA-256 manifest recording both plaintext and ciphertext hashes, sizes, PG version, and retention policy.
  5. Pluggable private storage backends:
       - `local-vault` : Private off-repo directory (e.g. `data/backups/pg_encrypted/`, strictly gitignored & `.vercelignore`d).
       - `s3`          : Private S3-compatible object storage (Cloudflare R2 / AWS S3 / Backblaze B2) signed with AWS SigV4
                         using stdlib `hmac`/`hashlib` + `requests` (zero heavy boto3 dependency).
     NEVER writes backups to the public Git repository or public GitHub Actions artifacts.
  6. Automated retention pruning (enforces minimum 30-day retention).
  7. End-to-end `restore-verify`: verifies ciphertext SHA-256, decrypts AES-256-GCM (detects tampering/wrong key),
     verifies plaintext SHA-256, restores into an isolated verification DB via `pg_restore`, and asserts financial/FK integrity.
  8. Optional webhook notification (`BACKUP_ALERT_WEBHOOK_URL`) — never simulates delivery when unconfigured.
"""

from __future__ import annotations

import abc
import argparse
import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, urlparse

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import requests
from sqlalchemy import create_engine, text

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.core import get_direct_database_url, is_postgres_url, normalize_database_url
from scripts.migrate_to_postgres import _libpq_env

MAGIC_HEADER = b"PSXBK1"  # 6-byte format magic + 12-byte nonce + AES-256-GCM ciphertext+tag
NONCE_BYTES = 12
MIN_RETENTION_DAYS = 30


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _derive_aes256_key(raw_key: str) -> bytes:
    """
    Derive a 32-byte AES-256 key from `BACKUP_ENCRYPTION_KEY`.
    Accepts either a URL-safe/standard base64-encoded 32-byte key or a strong passphrase (>=24 chars).
    """
    val = (raw_key or "").strip()
    if not val:
        raise ValueError("BACKUP_ENCRYPTION_KEY is required and cannot be empty.")
    try:
        decoded = base64.b64decode(val, validate=True)
        if len(decoded) == 32:
            return decoded
    except Exception:
        pass
    try:
        decoded_u = base64.urlsafe_b64decode(val)
        if len(decoded_u) == 32:
            return decoded_u
    except Exception:
        pass
    if len(val) < 24:
        raise ValueError("BACKUP_ENCRYPTION_KEY must be a 32-byte base64 key or a passphrase of at least 24 characters.")
    return hashlib.sha256(val.encode("utf-8")).digest()


def encrypt_file_aes256_gcm(src_path: Path, dst_path: Path, raw_key: str, *, aad: bytes = b"psx-kmi30-pg-backup-v1") -> Dict[str, Any]:
    """Encrypt `src_path` to `dst_path` using AES-256-GCM with CSPRNG 96-bit nonce and AAD binding."""
    key = _derive_aes256_key(raw_key)
    nonce = secrets.token_bytes(NONCE_BYTES)
    plaintext = src_path.read_bytes()
    plaintext_sha = hashlib.sha256(plaintext).hexdigest()
    ct = AESGCM(key).encrypt(nonce, plaintext, aad)
    payload = MAGIC_HEADER + nonce + ct
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    dst_path.write_bytes(payload)
    ciphertext_sha = hashlib.sha256(payload).hexdigest()
    return {
        "plaintext_bytes": len(plaintext),
        "plaintext_sha256": plaintext_sha,
        "ciphertext_bytes": len(payload),
        "ciphertext_sha256": ciphertext_sha,
        "encryption_algorithm": "AES-256-GCM",
    }


def decrypt_file_aes256_gcm(
    enc_path: Path,
    dst_path: Path,
    raw_key: str,
    *,
    expected_ciphertext_sha256: Optional[str] = None,
    expected_plaintext_sha256: Optional[str] = None,
    aad: bytes = b"psx-kmi30-pg-backup-v1",
) -> Dict[str, Any]:
    """Verify SHA-256 integrity, decrypt AES-256-GCM archive, and assert plaintext SHA-256 match."""
    key = _derive_aes256_key(raw_key)
    blob = enc_path.read_bytes()
    actual_ct_sha = hashlib.sha256(blob).hexdigest()
    if expected_ciphertext_sha256 and actual_ct_sha != expected_ciphertext_sha256:
        raise ValueError("Ciphertext SHA-256 mismatch — backup archive corrupted or tampered.")
    if len(blob) <= len(MAGIC_HEADER) + NONCE_BYTES + 16 or not blob.startswith(MAGIC_HEADER):
        raise ValueError("Invalid encrypted backup header (expected PSXBK1).")
    nonce = blob[len(MAGIC_HEADER) : len(MAGIC_HEADER) + NONCE_BYTES]
    ct = blob[len(MAGIC_HEADER) + NONCE_BYTES :]
    plaintext = AESGCM(key).decrypt(nonce, ct, aad)  # Raises InvalidTag on tamper or wrong key
    actual_pt_sha = hashlib.sha256(plaintext).hexdigest()
    if expected_plaintext_sha256 and actual_pt_sha != expected_plaintext_sha256:
        raise ValueError("Plaintext SHA-256 mismatch after decryption.")
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    dst_path.write_bytes(plaintext)
    return {
        "ciphertext_sha256": actual_ct_sha,
        "plaintext_sha256": actual_pt_sha,
        "plaintext_bytes": len(plaintext),
    }


class BackupStorageBackend(abc.ABC):
    """Abstract private off-database storage destination for encrypted PostgreSQL backups."""

    backend_name: str = "abstract"

    @abc.abstractmethod
    def put_backup(self, backup_id: str, enc_path: Path, manifest_path: Path) -> Dict[str, Any]:
        raise NotImplementedError

    @abc.abstractmethod
    def list_backups(self) -> List[Dict[str, Any]]:
        raise NotImplementedError

    @abc.abstractmethod
    def get_backup(self, backup_id: str, dst_dir: Path) -> Tuple[Path, Path]:
        raise NotImplementedError

    @abc.abstractmethod
    def prune_older_than(self, retention_days: int) -> List[str]:
        raise NotImplementedError


class LocalEncryptedVaultStorage(BackupStorageBackend):
    """Private local filesystem encrypted vault (strictly gitignored & .vercelignore'd)."""

    backend_name = "local_encrypted_vault"

    def __init__(self, vault_dir: Path):
        self.vault_dir = vault_dir
        self.vault_dir.mkdir(parents=True, exist_ok=True)

    def put_backup(self, backup_id: str, enc_path: Path, manifest_path: Path) -> Dict[str, Any]:
        dst_enc = self.vault_dir / f"{backup_id}.dump.enc"
        dst_man = self.vault_dir / f"{backup_id}.manifest.json"
        if enc_path.resolve() != dst_enc.resolve():
            shutil.copy2(enc_path, dst_enc)
        if manifest_path.resolve() != dst_man.resolve():
            shutil.copy2(manifest_path, dst_man)
        return {
            "storage_backend": self.backend_name,
            "remote_uploaded": False,
            "encrypted_file": str(dst_enc),
            "manifest_file": str(dst_man),
        }

    def list_backups(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        for mf in sorted(self.vault_dir.glob("*.manifest.json")):
            try:
                data = json.loads(mf.read_text(encoding="utf-8"))
                items.append(data)
            except Exception:
                continue
        return items

    def get_backup(self, backup_id: str, dst_dir: Path) -> Tuple[Path, Path]:
        src_enc = self.vault_dir / f"{backup_id}.dump.enc"
        src_man = self.vault_dir / f"{backup_id}.manifest.json"
        if not src_enc.exists() or not src_man.exists():
            raise FileNotFoundError(f"Backup '{backup_id}' not found in local encrypted vault.")
        dst_dir.mkdir(parents=True, exist_ok=True)
        out_enc = dst_dir / src_enc.name
        out_man = dst_dir / src_man.name
        if src_enc.resolve() != out_enc.resolve():
            shutil.copy2(src_enc, out_enc)
        if src_man.resolve() != out_man.resolve():
            shutil.copy2(src_man, out_man)
        return out_enc, out_man

    def prune_older_than(self, retention_days: int) -> List[str]:
        keep_days = max(MIN_RETENTION_DAYS, int(retention_days))
        cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=keep_days)
        pruned: List[str] = []
        for mf in sorted(self.vault_dir.glob("*.manifest.json")):
            try:
                data = json.loads(mf.read_text(encoding="utf-8"))
                created = dt.datetime.fromisoformat(str(data["created_at_utc"]).replace("Z", "+00:00"))
                if created < cutoff:
                    bid = data.get("backup_id") or mf.name.replace(".manifest.json", "")
                    enc_f = self.vault_dir / f"{bid}.dump.enc"
                    if enc_f.exists():
                        enc_f.unlink()
                    mf.unlink()
                    pruned.append(bid)
            except Exception:
                continue
        return pruned


class S3CompatiblePrivateStorage(BackupStorageBackend):
    """
    Private S3-compatible off-site object storage (Cloudflare R2, AWS S3, Backblaze B2)
    implemented with standard AWS Signature Version 4 over HTTPS (no boto3 dependency).
    """

    backend_name = "s3_compatible_private"

    def __init__(
        self,
        *,
        bucket: str,
        endpoint_url: str,
        access_key_id: str,
        secret_access_key: str,
        region: str = "auto",
        prefix: str = "psx-kmi30-backups",
    ):
        if not all([bucket, endpoint_url, access_key_id, secret_access_key]):
            raise ValueError(
                "Incomplete S3-compatible off-site storage configuration. Required env vars: "
                "BACKUP_S3_BUCKET, BACKUP_S3_ENDPOINT_URL, BACKUP_S3_ACCESS_KEY_ID, BACKUP_S3_SECRET_ACCESS_KEY."
            )
        self.bucket = bucket.strip()
        self.endpoint_url = endpoint_url.strip().rstrip("/")
        self.access_key_id = access_key_id.strip()
        self.secret_access_key = secret_access_key.strip()
        self.region = (region or "auto").strip()
        self.prefix = prefix.strip().strip("/")

    @classmethod
    def from_env(cls) -> Optional["S3CompatiblePrivateStorage"]:
        bucket = os.environ.get("BACKUP_S3_BUCKET", "").strip()
        endpoint = os.environ.get("BACKUP_S3_ENDPOINT_URL", "").strip()
        ak = os.environ.get("BACKUP_S3_ACCESS_KEY_ID", "").strip()
        sk = os.environ.get("BACKUP_S3_SECRET_ACCESS_KEY", "").strip()
        if not all([bucket, endpoint, ak, sk]):
            return None
        return cls(
            bucket=bucket,
            endpoint_url=endpoint,
            access_key_id=ak,
            secret_access_key=sk,
            region=os.environ.get("BACKUP_S3_REGION", "auto"),
            prefix=os.environ.get("BACKUP_S3_PREFIX", "psx-kmi30-backups"),
        )

    def _sign_and_request(
        self,
        method: str,
        key_path: str,
        *,
        query_params: Optional[Dict[str, str]] = None,
        body: bytes = b"",
        content_type: Optional[str] = None,
    ) -> requests.Response:
        now = dt.datetime.now(dt.timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        parsed = urlparse(self.endpoint_url)
        host = parsed.netloc
        norm_key = key_path.lstrip("/")
        canonical_uri = f"/{quote(self.bucket, safe='')}" + (f"/{quote(norm_key, safe='/')}" if norm_key else "")
        q_items = sorted((query_params or {}).items())
        canonical_qs = "&".join(f"{quote(k, safe='')}={quote(v, safe='')}" for k, v in q_items)
        payload_hash = hashlib.sha256(body).hexdigest()

        headers_to_sign: Dict[str, str] = {
            "host": host,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }
        if content_type:
            headers_to_sign["content-type"] = content_type

        signed_headers = ";".join(sorted(headers_to_sign.keys()))
        canonical_headers = "".join(f"{k}:{headers_to_sign[k]}\n" for k in sorted(headers_to_sign.keys()))
        canonical_req = f"{method}\n{canonical_uri}\n{canonical_qs}\n{canonical_headers}\n{signed_headers}\n{payload_hash}"

        scope = f"{date_stamp}/{self.region}/s3/aws4_request"
        string_to_sign = f"AWS4-HMAC-SHA256\n{amz_date}\n{scope}\n{hashlib.sha256(canonical_req.encode('utf-8')).hexdigest()}"

        def _hmac(k: bytes, m: str) -> bytes:
            return hmac.new(k, m.encode("utf-8"), hashlib.sha256).digest()

        k_date = _hmac(f"AWS4{self.secret_access_key}".encode("utf-8"), date_stamp)
        k_region = _hmac(k_date, self.region)
        k_service = _hmac(k_region, "s3")
        k_signing = _hmac(k_service, "aws4_request")
        signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

        auth = f"AWS4-HMAC-SHA256 Credential={self.access_key_id}/{scope}, SignedHeaders={signed_headers}, Signature={signature}"
        req_headers = {
            "x-amz-date": amz_date,
            "x-amz-content-sha256": payload_hash,
            "Authorization": auth,
        }
        if content_type:
            req_headers["Content-Type"] = content_type
        url = f"{self.endpoint_url}{canonical_uri}" + (f"?{canonical_qs}" if canonical_qs else "")
        resp = requests.request(method, url, headers=req_headers, data=body if body else None, timeout=60)
        if resp.status_code >= 400:
            raise RuntimeError(f"S3-compatible storage {method} failed with HTTP {resp.status_code}")
        return resp

    def put_backup(self, backup_id: str, enc_path: Path, manifest_path: Path) -> Dict[str, Any]:
        enc_key = f"{self.prefix}/{backup_id}.dump.enc"
        man_key = f"{self.prefix}/{backup_id}.manifest.json"
        self._sign_and_request("PUT", enc_key, body=enc_path.read_bytes(), content_type="application/octet-stream")
        self._sign_and_request("PUT", man_key, body=manifest_path.read_bytes(), content_type="application/json")
        return {
            "storage_backend": self.backend_name,
            "remote_uploaded": True,
            "bucket": self.bucket,
            "encrypted_key": enc_key,
            "manifest_key": man_key,
        }

    def list_backups(self) -> List[Dict[str, Any]]:
        resp = self._sign_and_request("GET", "", query_params={"list-type": "2", "prefix": f"{self.prefix}/"})
        root = ET.fromstring(resp.text)
        ns = {"s3": root.tag.split("}")[0].strip("{")} if "}" in root.tag else {}
        keys = [el.text for el in root.findall(".//s3:Key" if ns else ".//Key", ns) if el.text]
        manifests: List[Dict[str, Any]] = []
        for k in sorted(k for k in keys if k.endswith(".manifest.json")):
            m_resp = self._sign_and_request("GET", k)
            manifests.append(m_resp.json())
        return manifests

    def get_backup(self, backup_id: str, dst_dir: Path) -> Tuple[Path, Path]:
        dst_dir.mkdir(parents=True, exist_ok=True)
        enc_resp = self._sign_and_request("GET", f"{self.prefix}/{backup_id}.dump.enc")
        man_resp = self._sign_and_request("GET", f"{self.prefix}/{backup_id}.manifest.json")
        out_enc = dst_dir / f"{backup_id}.dump.enc"
        out_man = dst_dir / f"{backup_id}.manifest.json"
        out_enc.write_bytes(enc_resp.content)
        out_man.write_bytes(man_resp.content)
        return out_enc, out_man

    def prune_older_than(self, retention_days: int) -> List[str]:
        keep_days = max(MIN_RETENTION_DAYS, int(retention_days))
        cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=keep_days)
        pruned: List[str] = []
        for m in self.list_backups():
            created = dt.datetime.fromisoformat(str(m["created_at_utc"]).replace("Z", "+00:00"))
            if created < cutoff:
                bid = m["backup_id"]
                self._sign_and_request("DELETE", f"{self.prefix}/{bid}.dump.enc")
                self._sign_and_request("DELETE", f"{self.prefix}/{bid}.manifest.json")
                pruned.append(bid)
        return pruned


def _send_optional_webhook(event_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    webhook = os.environ.get("BACKUP_ALERT_WEBHOOK_URL", "").strip()
    if not webhook:
        return {"external_notification_sent": False, "reason": "BACKUP_ALERT_WEBHOOK_URL not configured"}
    try:
        resp = requests.post(
            webhook,
            json={"event": event_type, "service": "psx-kmi30-pg-backup", "summary": payload},
            timeout=15,
        )
        return {"external_notification_sent": resp.status_code < 400, "http_status": resp.status_code}
    except Exception as exc:
        return {"external_notification_sent": False, "reason": f"Webhook delivery error ({type(exc).__name__})"}


def _find_pg_tool(name: str, pg_bin_dir: Optional[Path] = None) -> str:
    if pg_bin_dir is not None:
        exe = pg_bin_dir / (f"{name}.exe" if os.name == "nt" else name)
        if exe.exists():
            return str(exe)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"PostgreSQL CLI '{name}' not found. Pass --pg-bin or install postgresql-client.")


def run_encrypted_backup(
    *,
    target_url: str,
    encryption_key: str,
    storage: BackupStorageBackend,
    environment_label: str = "staging",
    retention_days: int = MIN_RETENTION_DAYS,
    pg_bin_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run pg_dump --format=custom --compress=9, verify TOC, AES-256-GCM encrypt, persist & enforce >=30d retention."""
    if not is_postgres_url(target_url):
        raise ValueError("Target URL must be a PostgreSQL URL.")
    keep_days = max(MIN_RETENTION_DAYS, int(retention_days))
    pg_dump = _find_pg_tool("pg_dump", pg_bin_dir)
    pg_restore = _find_pg_tool("pg_restore", pg_bin_dir)

    # Probe server version via SQLAlchemy without logging URL
    norm_url = normalize_database_url(target_url, enforce_tls=True)
    eng = create_engine(norm_url, pool_pre_ping=True, connect_args={"connect_timeout": 30})
    with eng.connect() as conn:
        pg_version = str(conn.execute(text("SHOW server_version")).scalar() or "unknown")
    eng.dispose()

    now = dt.datetime.now(dt.timezone.utc)
    backup_id = f"psx_kmi30_{environment_label}_{now.strftime('%Y%m%d_%H%M%SZ')}"
    env = _libpq_env(norm_url)

    with tempfile.TemporaryDirectory(prefix="psx_pg_bak_") as td:
        tmp = Path(td)
        raw_dump = tmp / f"{backup_id}.dump"
        enc_dump = tmp / f"{backup_id}.dump.enc"
        man_path = tmp / f"{backup_id}.manifest.json"

        proc = subprocess.run(
            [pg_dump, "--format=custom", "--compress=9", "--no-owner", "--no-privileges", "-f", str(raw_dump)],
            env=env,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0 or not raw_dump.exists() or raw_dump.stat().st_size == 0:
            raise RuntimeError(f"pg_dump failed with exit code {proc.returncode}")

        # Verify custom-format archive TOC before encrypting
        toc = subprocess.run([pg_restore, "--list", str(raw_dump)], capture_output=True, text=True)
        if toc.returncode != 0:
            raise RuntimeError(f"pg_restore --list integrity check failed (exit {toc.returncode})")
        toc_entries = sum(1 for ln in toc.stdout.splitlines() if ln.strip() and not ln.lstrip().startswith(";"))
        if toc_entries < 15:
            raise RuntimeError(f"Unexpectedly small pg_dump TOC ({toc_entries} entries)")

        enc_meta = encrypt_file_aes256_gcm(raw_dump, enc_dump, encryption_key)
        # Wipe plaintext dump immediately after encryption
        raw_dump.unlink(missing_ok=True)

        manifest = {
            "schema_version": "1.0.0",
            "backup_id": backup_id,
            "environment": environment_label,
            "created_at_utc": now.isoformat(),
            "pg_server_version": pg_version,
            "dump_format": "custom",
            "compression": "gzip-9",
            "toc_entries": toc_entries,
            "retention_days": keep_days,
            **enc_meta,
            "storage_backend": storage.backend_name,
        }
        man_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        put_res = storage.put_backup(backup_id, enc_dump, man_path)
        pruned = storage.prune_older_than(keep_days)

    result = {
        "status": "BACKUP_VERIFIED",
        "backup_id": backup_id,
        "environment": environment_label,
        "pg_server_version": pg_version,
        "toc_entries": toc_entries,
        "plaintext_bytes": enc_meta["plaintext_bytes"],
        "ciphertext_bytes": enc_meta["ciphertext_bytes"],
        "plaintext_sha256": enc_meta["plaintext_sha256"],
        "ciphertext_sha256": enc_meta["ciphertext_sha256"],
        "encryption_algorithm": "AES-256-GCM",
        "retention_days": keep_days,
        "pruned_expired_backups": pruned,
        "storage": put_res,
    }
    result["notification"] = _send_optional_webhook("backup_succeeded", result)
    return result


def run_restore_verification(
    *,
    backup_id: str,
    encryption_key: str,
    storage: BackupStorageBackend,
    restore_target_url: str,
    pg_bin_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Download/load encrypted backup, validate manifest & AES-256-GCM integrity, restore to isolated PG DB, and verify financial & FK invariants."""
    pg_restore = _find_pg_tool("pg_restore", pg_bin_dir)
    norm_restore = normalize_database_url(restore_target_url, enforce_tls=False)
    env = _libpq_env(norm_restore)
    dbname = env.get("PGDATABASE", "postgres")

    with tempfile.TemporaryDirectory(prefix="psx_pg_res_") as td:
        tmp = Path(td)
        enc_path, man_path = storage.get_backup(backup_id, tmp)
        manifest = json.loads(man_path.read_text(encoding="utf-8"))
        dec_dump = tmp / f"{backup_id}.dump"

        dec_meta = decrypt_file_aes256_gcm(
            enc_path,
            dec_dump,
            encryption_key,
            expected_ciphertext_sha256=manifest.get("ciphertext_sha256"),
            expected_plaintext_sha256=manifest.get("plaintext_sha256"),
        )

        proc = subprocess.run(
            [pg_restore, "--clean", "--if-exists", "--no-owner", "--no-privileges", "-d", dbname, str(dec_dump)],
            env=env,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"pg_restore failed with exit code {proc.returncode}")

        eng = create_engine(norm_restore, pool_pre_ping=True)
        try:
            with eng.connect() as conn:
                companies = int(conn.execute(text("SELECT COUNT(*) FROM companies")).scalar() or 0)
                stmts_total = int(conn.execute(text("SELECT COUNT(*) FROM financial_statements")).scalar() or 0)
                stmts_ver = int(conn.execute(text("SELECT COUNT(*) FROM financial_statements WHERE validation_status='VERIFIED'")).scalar() or 0)
                obs = int(conn.execute(text("SELECT COUNT(*) FROM market_observations")).scalar() or 0)
                max_px = conn.execute(text("SELECT MAX(observation_date) FROM market_observations")).scalar()
                arts = int(conn.execute(text("SELECT COUNT(*) FROM pipeline_artifacts")).scalar() or 0)
                orphan_li = int(
                    conn.execute(
                        text(
                            "SELECT COUNT(*) FROM financial_line_items li "
                            "LEFT JOIN financial_statements fs ON li.statement_id=fs.id WHERE fs.id IS NULL"
                        )
                    ).scalar()
                    or 0
                )
                orphan_mo = int(
                    conn.execute(
                        text(
                            "SELECT COUNT(*) FROM market_observations mo "
                            "LEFT JOIN companies c ON mo.company_id=c.id WHERE c.id IS NULL"
                        )
                    ).scalar()
                    or 0
                )
        finally:
            eng.dispose()

    ok = (
        companies == 30
        and stmts_ver >= 3000
        and obs > 39000
        and arts >= 8
        and orphan_li == 0
        and orphan_mo == 0
    )
    return {
        "restore_verified": ok,
        "backup_id": backup_id,
        "ciphertext_sha256_verified": True,
        "plaintext_sha256_verified": True,
        "plaintext_bytes": dec_meta["plaintext_bytes"],
        "companies": companies,
        "statements_total": stmts_total,
        "statements_verified": stmts_ver,
        "market_observations": obs,
        "latest_price_date": str(max_px) if max_px else None,
        "pipeline_artifacts": arts,
        "fk_orphans": orphan_li + orphan_mo,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="PSX KMI-30 Encrypted PostgreSQL Backup & Restore Utility")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_bak = sub.add_parser("backup")
    p_bak.add_argument("--target", default=None, help="Direct PostgreSQL URL (defaults to DATABASE_URL_DIRECT)")
    p_bak.add_argument("--storage", choices=("auto", "s3", "local-vault"), default="auto")
    p_bak.add_argument("--vault-dir", default=str(ROOT_DIR / "data/backups/pg_encrypted"))
    p_bak.add_argument("--env-label", default="staging")
    p_bak.add_argument("--retention-days", type=int, default=MIN_RETENTION_DAYS)
    p_bak.add_argument("--pg-bin", default=None)
    p_bak.add_argument("--require-remote", action="store_true")

    p_res = sub.add_parser("restore-verify")
    p_res.add_argument("--backup-id", required=True)
    p_res.add_argument("--restore-target", required=True)
    p_res.add_argument("--storage", choices=("auto", "s3", "local-vault"), default="auto")
    p_res.add_argument("--vault-dir", default=str(ROOT_DIR / "data/backups/pg_encrypted"))
    p_res.add_argument("--pg-bin", default=None)

    args = parser.parse_args()
    enc_key = os.environ.get("BACKUP_ENCRYPTION_KEY", "").strip()
    if not enc_key:
        print(json.dumps({"status": "CONFIG_MISSING", "error": "BACKUP_ENCRYPTION_KEY is not set"}))
        return 2

    s3 = S3CompatiblePrivateStorage.from_env()
    if args.storage == "s3":
        if s3 is None:
            print(json.dumps({"status": "CONFIG_MISSING", "error": "S3-compatible backup credentials not configured"}))
            return 2
        storage: BackupStorageBackend = s3
    elif args.storage == "auto" and s3 is not None:
        storage = s3
    else:
        if getattr(args, "require_remote", False):
            print(json.dumps({"status": "CONFIG_MISSING", "error": "Remote private off-site S3/R2 storage not configured"}))
            return 2
        storage = LocalEncryptedVaultStorage(Path(args.vault_dir))

    pg_bin = Path(args.pg_bin) if args.pg_bin else None

    if args.cmd == "backup":
        target = args.target or get_direct_database_url()
        res = run_encrypted_backup(
            target_url=target,
            encryption_key=enc_key,
            storage=storage,
            environment_label=args.env_label,
            retention_days=args.retention_days,
            pg_bin_dir=pg_bin,
        )
        print(json.dumps(res, indent=2))
        return 0

    res = run_restore_verification(
        backup_id=args.backup_id,
        encryption_key=enc_key,
        storage=storage,
        restore_target_url=args.restore_target,
        pg_bin_dir=pg_bin,
    )
    print(json.dumps(res, indent=2))
    return 0 if res["restore_verified"] else 1


if __name__ == "__main__":
    sys.exit(main())
