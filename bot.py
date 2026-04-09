import asyncio
import json
import logging
import os

import discord
from discord.ext import commands
from dotenv import load_dotenv

from utils import db
from utils.keyauth import close_http

load_dotenv()

log = logging.getLogger("bot")

def _env(key: str, default: str = "") -> str:
    return os.getenv(key, default).strip()

def _env_int(key: str, default: int = 0) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except ValueError:
        return default

def _load_cfg() -> dict:
    with open("config.json", encoding="utf-8") as f:
        apps = json.load(f)
    return {"guild_id": _env_int("GUILD_ID"),"admin_role_id": _env_int("ADMIN_ROLE_ID"),"redeem_panel_channel_id": _env_int("PANEL_CHANNEL_ID"),"redeem_panel_clear_limit": _env_int("PANEL_CLEAR_LIMIT", 1),"sellerkey_apps": apps.get("sellerkey_apps", []),}

class RedeemBot(commands.Bot):
    def __init__(self, cfg: dict):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        mentions = discord.AllowedMentions(everyone=False, roles=False, users=True, replied_user=False)
        super().__init__(command_prefix=_env("BOT_PREFIX", "!"), intents=intents, help_command=None, allowed_mentions=mentions,)
        self.cfg = cfg

    async def setup_hook(self):
        await db.init(host=_env("DB_HOST", "127.0.0.1"),port=_env_int("DB_PORT", 3306),user=_env("DB_USER"),password=_env("DB_PASS"),db=_env("DB_NAME"),)
        await self.load_extension("cogs.redeem")

    async def on_ready(self):
        log.info("[Bot] %s (%s) | %d guild(s)", self.user, self.user.id, len(self.guilds))

    async def on_command_error(self, ctx: commands.Context, error: commands.CommandError):
        if isinstance(error, commands.CommandNotFound):
            return
        raise error

    async def close(self):
        await close_http()
        await db.close()
        await super().close()

async def main():
    logging.basicConfig( level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s", datefmt="%H:%M:%S", )
    token = _env("DISCORD_TOKEN")
    if not token:
        raise RuntimeError("DISCORD_TOKEN is not set in .env")
    cfg = _load_cfg()
    bot = RedeemBot(cfg)
    async with bot:
        await bot.start(token)

asyncio.run(main())