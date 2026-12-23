"""Shared connection schema and webhook password verification."""

import hashlib
import hmac
import secrets

DDL = """
CREATE TABLE IF NOT EXISTS gcp_connections(
 id uuid PRIMARY KEY, owner_user_id text NOT NULL REFERENCES user_profiles(owner_user_id),
 project_id text NOT NULL, region text NOT NULL, target_service_account text NOT NULL,
 webhook_secret_hash text NOT NULL, status text NOT NULL DEFAULT 'PENDING',
 last_verified_at timestamptz, last_error text, UNIQUE(owner_user_id,project_id,region));
ALTER TABLE gcp_connections ADD COLUMN IF NOT EXISTS checks jsonb NOT NULL DEFAULT '{}';
CREATE TABLE IF NOT EXISTS github_connect_states (
 nonce text PRIMARY KEY, owner_user_id text NOT NULL, expires_at timestamptz NOT NULL);
CREATE TABLE IF NOT EXISTS github_connections (
 installation bigint PRIMARY KEY, account bigint NOT NULL UNIQUE, account_login text NOT NULL,
 owner_user_id text NOT NULL UNIQUE, verified_at timestamptz NOT NULL DEFAULT now());
"""


def password_hash(password):
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
    return salt + ":" + digest.hex()


def verify_password(password, stored):
    try:
        salt, expected = stored.split(":")
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
        return hmac.compare_digest(digest.hex(), expected)
    except (ValueError, TypeError):
        return False
