import logging

import aiomysql

log = logging.getLogger("db")

_pool: aiomysql.Pool | None = None

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS claimed_keys (
    app_id     VARCHAR(64)      NOT NULL,
    key_value  VARCHAR(256)     NOT NULL,
    user_id    BIGINT UNSIGNED  NOT NULL,
    claimed_at TIMESTAMP        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (app_id, key_value)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

async def init(host: str, port: int, user: str, password: str, db: str) -> None:
    global _pool
    _pool = await aiomysql.create_pool(host=host,port=port,user=user,password=password,db=db,autocommit=True,minsize=2,maxsize=10,charset="utf8mb4",connect_timeout=10,)
    async with _pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(_CREATE_TABLE)
    log.info("DB pool ready (%s@%s:%d/%s)", user, host, port, db)

async def close() -> None:
    global _pool
    if _pool:
        _pool.close()
        await _pool.wait_closed()
        _pool = None


def get() -> aiomysql.Pool:
    if _pool is None:
        raise RuntimeError("DB pool not initialized")
    return _pool