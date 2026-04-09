from utils.db import get as _db

async def claim(app_id: str, key: str, user_id: int) -> bool:
    async with _db().acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("INSERT IGNORE INTO claimed_keys (app_id, key_value, user_id) VALUES (%s, %s, %s)",(app_id, key, user_id))
            return cur.rowcount == 1

async def sellerkeys_for_user(user_id: int) -> set[str]:
    async with _db().acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT DISTINCT app_id FROM claimed_keys WHERE user_id = %s",(user_id,)) 
            rows = await cur.fetchall()
    return {row[0] for row in rows}