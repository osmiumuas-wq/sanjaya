"""Non-destructive synthetic persistence probe; run inside the dev container.

Seed with a unique ID, recreate/restart containers without deleting volumes,
then verify with that same ID. Never prints credentials or connection errors.
"""

import argparse
import re
import sys

import psycopg
from dagster import DagsterInstance
from redis import Redis

from sanjaya.core.logging import configure_logging
from sanjaya.core.object_store import ObjectStore
from sanjaya.core.settings import Settings, SettingsError, load_settings
from sanjaya.orchestration.definitions import foundation_smoke


def check(mode: str, check_id: str, settings: Settings) -> None:
    if re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", check_id) is None:
        raise ValueError("Invalid check ID")
    if not settings.postgres_password.get_secret_value():
        raise SettingsError("Database credential is required for the persistence probe")
    store = ObjectStore(settings.raw_store_root)
    cache = Redis(host=settings.valkey_host, socket_timeout=10)
    payload = f"Synthetic persistence check: {check_id}\n".encode()
    with (
        psycopg.connect(
            host=settings.postgres_host,
            port=settings.postgres_port,
            user=settings.postgres_user,
            password=settings.postgres_password.get_secret_value(),
            dbname=settings.postgres_db,
            connect_timeout=10,
        ) as connection,
        DagsterInstance.get() as instance,
        connection.cursor() as cursor,
    ):
        cursor.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        if cursor.fetchone() is None:
            raise RuntimeError("pgvector extension unavailable")
        cursor.execute("SHOW server_version_num")
        version = cursor.fetchone()
        if version is None or not 170000 <= int(version[0]) < 180000:
            raise RuntimeError("PostgreSQL major must be 17")
        if mode == "seed":
            ref = store.put([payload])
            result = foundation_smoke.execute_in_process(instance=instance)
            if not result.success:
                raise RuntimeError("Dagster probe failed")
            # Object publication completes before any manifest is committed.
            cursor.execute(
                "INSERT INTO raw.objects (digest, byte_size) VALUES (%s, %s) "
                "ON CONFLICT (digest) DO NOTHING",
                (ref.digest, ref.size),
            )
            cursor.execute(
                "INSERT INTO raw.development_checks (check_id, digest, dagster_run_id) "
                "VALUES (%s, %s, %s)",
                (check_id, ref.digest, result.run_id),
            )
            cache.set(f"sanjaya:foundation:{check_id}", ref.digest)
        else:
            cursor.execute(
                "SELECT c.digest, o.byte_size, c.dagster_run_id "
                "FROM raw.development_checks c JOIN raw.objects o USING (digest) "
                "WHERE c.check_id = %s",
                (check_id,),
            )
            row = cursor.fetchone()
            if row is None:
                raise RuntimeError("Missing probe manifest")
            digest, byte_size, run_id = row
            if store.get(digest) != payload or byte_size != len(payload):
                raise RuntimeError("Object differs from manifest")
            if cache.get(f"sanjaya:foundation:{check_id}") != digest.encode():
                raise RuntimeError("Cache marker missing")
            run = instance.get_run_by_id(run_id)
            if run is None or run.status.value != "SUCCESS":
                raise RuntimeError("Dagster run history missing")
            # Check all raw-object manifests, including any older probe.
            cursor.execute("SELECT digest, byte_size FROM raw.objects")
            for object_digest, expected_size in cursor.fetchall():
                if len(store.get(object_digest)) != expected_size:
                    raise RuntimeError("Manifest size mismatch")
    cache.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["seed", "verify"])
    parser.add_argument("check_id")
    args = parser.parse_args()
    try:
        settings = load_settings()
        configure_logging(settings)
        check(args.mode, args.check_id, settings)
    except Exception as error:
        # Connection exceptions can contain sensitive configuration. Never echo them.
        print(
            f"Foundation check FAILED ({type(error).__name__}); inspect locally.", file=sys.stderr
        )
        return 1
    print(f"Foundation {args.mode} PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
