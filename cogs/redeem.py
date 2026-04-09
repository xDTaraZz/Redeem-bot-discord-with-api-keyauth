import asyncio
import logging
import time

import discord
from discord.ext import commands

from utils.keyauth import fetch_app, verify as keyauth_verify
from utils.storage import claim, sellerkeys_for_user

log = logging.getLogger("redeem")

_COOLDOWN = 5.0
_cd: dict[int, float] = {}

def _normalize_key(text: str) -> str:
    cleaned = "".join(ch for ch in text.strip() if ch.isalnum() or ch in "-_")
    return cleaned.upper()

def _remaining(uid: int) -> float:
    left = _COOLDOWN - (time.monotonic() - _cd.get(uid, 0))
    return left if left > 0 else 0.0

def _touch(uid: int) -> None:
    _cd[uid] = time.monotonic()

def _embed_err(msg: str) -> discord.Embed:
    color = 0xE74C3C if msg.startswith("❌") else 0xF39C12
    return discord.Embed(description=msg, color=color)

def _embed_redeem() -> discord.Embed:
    embed = discord.Embed(title="🔑  Redeem Key", color=0x5865F2)
    embed.description = (
        "เลือก App ที่ต้องการ redeem จาก dropdown ด้านล่าง\n"
        "─────────────────────────────\n"
        "**📋  วิธีการใช้งาน**\n"
        "> **❶** เลือก App จาก dropdown\n"
        "> **❷** กรอก key ที่ได้รับในช่องที่ปรากฏ\n"
        "> **❸** กด **Submit** เพื่อยืนยัน\n"
        "─────────────────────────────\n"
        "```\n⚠️ Key แต่ละตัวสามารถใช้ได้เพียงครั้งเดียว\n```"
    )
    embed.set_footer(text="Redeem System  •  ติดต่อ Admin หากมีปัญหา")
    embed.timestamp = discord.utils.utcnow()
    return embed

async def _clear_channel(channel: discord.TextChannel, limit: int) -> None:
    count = 0
    bot_id = channel.guild.me.id if channel.guild.me else 0
    history_limit = None if limit <= 0 else limit
    async for message in channel.history(limit=history_limit):
        if limit > 0 and count >= limit:
            break
        if bot_id and message.author.id != bot_id:
            continue
        try:
            await message.delete()
            count += 1
        except (discord.Forbidden, discord.HTTPException):
            continue

def _parse_role_ids(entry: dict) -> list[int]:
    raw = entry.get("role_ids")
    if not isinstance(raw, list):
        return []
    return [rid for rid in raw[:2] if isinstance(rid, int) and rid != 0]

class KeyModal(discord.ui.Modal):
    key = discord.ui.TextInput(
        label="Redeem Key",
        placeholder="กรอก key ที่ได้รับ...",
        min_length=4,
        max_length=128,
        style=discord.TextStyle.short,
    )

    def __init__(self, app: dict, role_ids: list[int], cog: "Redeem"):
        super().__init__(title=f"🔑  {app['name'][:40]}")
        self.app = app
        self.role_ids = role_ids
        self.cog = cog

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(embed=_embed_err("❌ ใช้งานได้เฉพาะในเซิร์ฟเวอร์เท่านั้น"), ephemeral=True,)
            return

        if not _guild_allowed(interaction.guild.id, self.cog.bot.cfg):
            await interaction.response.send_message(embed=_embed_err("❌ ไม่สามารถใช้งานในเซิร์ฟเวอร์นี้ได้"),ephemeral=True,)
            return

        uid = interaction.user.id
        wait = _remaining(uid)
        if wait > 0:
            await interaction.response.send_message(f"⏳  รอ **{wait:.1f}** วินาทีก่อนลองใหม่", ephemeral=True)
            return

        lock = self.cog.user_locks.setdefault(uid, asyncio.Lock())
        if lock.locked():
            await interaction.response.send_message(embed=_embed_err("⚠️ กำลังประมวลผลคำขอก่อนหน้าอยู่"), ephemeral=True)
            return

        async with lock:
            _touch(uid)
            await interaction.response.defer(ephemeral=True)

            raw_key = _normalize_key(self.key.value)
            if len(raw_key) < 4:
                await interaction.followup.send(embed=_embed_err("❌ รูปแบบคีย์ไม่ถูกต้อง"), ephemeral=True)
                return

            ok, msg = await keyauth_verify(raw_key, self.app)

            if not ok:
                if msg in ("network_error", "unknown_error"):
                    err = "❌  ไม่สามารถเชื่อมต่อ API ได้ กรุณาลองใหม่ภายหลัง"
                else:
                    err = f"❌  Redeem ไม่ผ่าน: {msg}"
                await interaction.followup.send(embed=_embed_err(err), ephemeral=True)
                return

            app_id = str(self.app.get("sellerkey", "")).strip() or str(self.app.get("name", "unknown"))
            if not await claim(app_id, raw_key, uid):
                await interaction.followup.send(embed=_embed_err("⚠️  Key นี้ถูกใช้ไปแล้ว"), ephemeral=True)
                return

            roles = _assignable_roles(interaction.guild, self.role_ids)
            if roles:
                try:
                    await interaction.user.add_roles(*roles, reason="key redeem")
                except discord.Forbidden:
                    log.warning("Cannot add roles to %s: missing permissions", uid)
                    await interaction.followup.send(embed=_embed_err("✅  Key ถูกต้อง แต่บอทไม่มีสิทธิ์ให้ Role กรุณาติดต่อ Admin"), ephemeral=True)
                    return

            embed = discord.Embed(title="✅  Redeem สำเร็จ!", color=0x2ECC71)
            embed.description = f"**{self.app['name']}** — Key ถูก activate แล้ว"
            if roles:
                embed.description += "\nคุณได้รับ " + ", ".join(r.mention for r in roles) + " แล้ว 🎉"
            embed.timestamp = discord.utils.utcnow()
            await interaction.followup.send(embed=embed, ephemeral=True)

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("KeyModal.on_error uid=%s app=%s", getattr(interaction.user, "id", "?"), self.app.get("name"))
        try:
            await interaction.followup.send(embed=_embed_err("❌  เกิดข้อผิดพลาดภายใน กรุณาลองใหม่"), ephemeral=True)
        except Exception:
            pass


class _AppSelect(discord.ui.Select):
    def __init__(self, apps: list[dict], cog: "Redeem"):
        options = [
            discord.SelectOption(
                label=str(app.get("alias") or app["name"])[:25],
                value=app["sellerkey"],
                description=f"Redeem key สำหรับ {app['name']}"[:50],
            )
            for app in apps[:25]
        ]
        options.append(
            discord.SelectOption(
                label="🔄 Reset",
                value="__reset__",
                description="รีเซ็ตการเลือกใหม่",
            )
        )
        super().__init__(
            placeholder="🔽  เลือก App ที่ต้องการ redeem...",
            options=options,
            custom_id="redeem:app_select",
            min_values=1,
            max_values=1,
        )
        self.cog = cog

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None or not _guild_allowed(interaction.guild.id, self.cog.bot.cfg):
            await interaction.response.send_message(embed=_embed_err("❌ ไม่สามารถใช้งานในเซิร์ฟเวอร์นี้ได้"), ephemeral=True)
            return

        wait = _remaining(interaction.user.id)
        if wait > 0:
            await interaction.response.send_message(f"⏳  รอ **{wait:.1f}** วินาทีก่อนลองใหม่", ephemeral=True)
            return

        if self.values[0] == "__reset__":
            await interaction.response.send_message("รีเซ็ตแล้ว เลือกใหม่ได้เลย", ephemeral=True)
            return

        app, role_ids = await self.cog.get_app(self.values[0])
        if not app:
            await interaction.response.send_message(embed=_embed_err("❌  ไม่สามารถโหลดข้อมูล App ได้ กรุณาลองใหม่"), ephemeral=True)
            return

        await interaction.response.send_modal(KeyModal(app, role_ids, self.cog))


class _PersistentAppSelect(discord.ui.Select):
    def __init__(self, cog: "Redeem"):
        super().__init__(
            placeholder="🔽  เลือก App ที่ต้องการ redeem...",
            custom_id="redeem:app_select",
            options=[
                discord.SelectOption(label="—", value="—"),
                discord.SelectOption(label="Reset", value="__reset__"),
            ],
            min_values=1,
            max_values=1,
        )
        self.cog = cog

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None or not _guild_allowed(interaction.guild.id, self.cog.bot.cfg):
            await interaction.response.send_message(embed=_embed_err("❌ ไม่สามารถใช้งานในเซิร์ฟเวอร์นี้ได้"), ephemeral=True)
            return

        sellerkey = self.values[0]
        if sellerkey == "—":
            return
        if sellerkey == "__reset__":
            await interaction.response.send_message("รีเซ็ตแล้ว เลือกใหม่ได้เลย", ephemeral=True)
            return

        wait = _remaining(interaction.user.id)
        if wait > 0:
            await interaction.response.send_message(f"⏳  รอ **{wait:.1f}** วินาทีก่อนลองใหม่", ephemeral=True)
            return

        app, role_ids = await self.cog.get_app(sellerkey)
        if not app:
            await interaction.response.send_message(embed=_embed_err("❌  ไม่สามารถโหลดข้อมูล App ได้ กรุณาลองใหม่"), ephemeral=True)
            return

        await interaction.response.send_modal(KeyModal(app, role_ids, self.cog))


class RestoreRolesButton(discord.ui.Button):
    def __init__(self, cog: "Redeem"):
        super().__init__(
            label="♻️ กู้คืนยศ",
            style=discord.ButtonStyle.secondary,
            custom_id="redeem:restore_roles",
        )
        self.cog = cog

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(embed=_embed_err("❌ ใช้งานได้เฉพาะในเซิร์ฟเวอร์เท่านั้น"), ephemeral=True)
            return

        if not _guild_allowed(interaction.guild.id, self.cog.bot.cfg):
            await interaction.response.send_message(embed=_embed_err("❌ ไม่สามารถใช้งานในเซิร์ฟเวอร์นี้ได้"), ephemeral=True)
            return

        uid = interaction.user.id
        wait = _remaining(uid)
        if wait > 0:
            await interaction.response.send_message(f"⏳  รอ **{wait:.1f}** วินาทีก่อนลองใหม่", ephemeral=True)
            return

        _touch(uid)
        await interaction.response.defer(ephemeral=True)

        owned = await sellerkeys_for_user(uid)
        if not owned:
            await interaction.followup.send(embed=_embed_err("❌  ไม่พบประวัติการ redeem กับบัญชี Discord นี้"), ephemeral=True)
            return

        seen: set[int] = set()
        raw_role_ids: list[int] = []
        for entry in self.cog.bot.cfg.get("sellerkey_apps", []):
            sk = str(entry.get("sellerkey", "")).strip()
            if sk not in owned:
                continue
            for rid in _parse_role_ids(entry):
                if rid not in seen:
                    seen.add(rid)
                    raw_role_ids.append(rid)

        if not raw_role_ids:
            await interaction.followup.send(embed=_embed_err("⚠️  ไม่มียศที่ผูกกับแอปในประวัติของคุณ กรุณาติดต่อ Admin"), ephemeral=True)
            return

        guild = interaction.guild
        member = interaction.user
        roles = _assignable_roles(guild, raw_role_ids)
        to_add = [r for r in roles if r not in member.roles]

        if not to_add:
            await interaction.followup.send(
                embed=discord.Embed(description="✅  คุณมียศครบจากประวัติ redeem อยู่แล้ว", color=0x2ECC71), ephemeral=True)
            return

        try:
            await member.add_roles(*to_add, reason="redeem role restore")
        except discord.Forbidden:
            log.warning("Cannot restore roles for %s: missing permissions", uid)
            await interaction.followup.send(embed=_embed_err("❌  บอทไม่มีสิทธิ์ให้ยศ กรุณาติดต่อ Admin"), ephemeral=True)
            return

        embed = discord.Embed(title="✅  กู้คืนยศแล้ว", color=0x2ECC71)
        embed.description = "คืนยศจากประวัติการ redeem:\n" + ", ".join(r.mention for r in to_add)
        embed.timestamp = discord.utils.utcnow()
        await interaction.followup.send(embed=embed, ephemeral=True)


class AppSelectView(discord.ui.View):
    def __init__(self, apps: list[dict], cog: "Redeem"):
        super().__init__(timeout=None)
        self.add_item(_AppSelect(apps, cog))
        self.add_item(RestoreRolesButton(cog))


class PersistentRedeemView(discord.ui.View):
    def __init__(self, cog: "Redeem"):
        super().__init__(timeout=None)
        self.add_item(_PersistentAppSelect(cog))
        self.add_item(RestoreRolesButton(cog))


def _guild_allowed(guild_id: int, cfg: dict) -> bool:
    allowed = int(cfg.get("guild_id", 0))
    return allowed == 0 or guild_id == allowed


def _assignable_roles(guild: discord.Guild, role_ids: list[int]) -> list[discord.Role]:
    bot_top = guild.me.top_role.position if guild.me else 0
    out: list[discord.Role] = []
    for rid in role_ids:
        role = guild.get_role(rid)
        if role is None or role.is_default() or role.managed:
            continue
        if role.position >= bot_top:
            log.warning("role %s (%d) is above bot top role, skipping", role.name, role.id)
            continue
        out.append(role)
    return out


def _is_admin(member: discord.Member, role_id: int) -> bool:
    if member.guild_permissions.administrator:
        return True
    return role_id != 0 and any(r.id == role_id for r in member.roles)


class Redeem(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.panel_sent = False
        self._app_lock = asyncio.Lock()
        self._app_cache_until = 0.0
        self._apps: list[dict] = []
        self._app_map: dict[str, tuple[dict, list[int]]] = {}
        self.user_locks: dict[int, asyncio.Lock] = {}

    async def _refresh_apps(self, force: bool = False) -> list[dict]:
        now = time.monotonic()
        if not force and now < self._app_cache_until and self._apps:
            return self._apps

        async with self._app_lock:
            now = time.monotonic()
            if not force and now < self._app_cache_until and self._apps:
                return self._apps

            rows: list[tuple[dict, str, list[int]]] = []
            tasks = []
            for entry in self.bot.cfg.get("sellerkey_apps", []):
                sellerkey = str(entry.get("sellerkey", "")).strip()
                if len(sellerkey) != 32:
                    continue
                alias = str(entry.get("label", "")).strip()
                role_ids = _parse_role_ids(entry)
                rows.append((entry, alias, role_ids))
                tasks.append(fetch_app(sellerkey))

            if not tasks:
                self._apps = []
                self._app_map = {}
                self._app_cache_until = now + 30
                return self._apps

            fetched = await asyncio.gather(*tasks, return_exceptions=True)
            apps: list[dict] = []
            app_map: dict[str, tuple[dict, list[int]]] = {}

            for idx, result in enumerate(fetched):
                if not isinstance(result, dict):
                    continue
                _, alias, role_ids = rows[idx]
                app = result.copy()
                if alias:
                    app["alias"] = alias
                apps.append(app)
                app_map[app["sellerkey"]] = (app, role_ids)

            self._apps = apps
            self._app_map = app_map
            self._app_cache_until = now + 120
            return self._apps

    async def get_app(self, sellerkey: str) -> tuple[dict | None, list[int]]:
        await self._refresh_apps()
        data = self._app_map.get(sellerkey)
        if data:
            app, role_ids = data
            return app, role_ids

        await self._refresh_apps(force=True)
        data = self._app_map.get(sellerkey)
        if not data:
            return None, []
        app, role_ids = data
        return app, role_ids

    async def _send_panel(self, channel: discord.TextChannel):
        clear_limit = int(self.bot.cfg.get("redeem_panel_clear_limit", 200))
        await _clear_channel(channel, clear_limit)

        apps = await self._refresh_apps(force=True)
        if not apps:
            await channel.send("❌  ไม่พบ App หรือ sellerkey ไม่ถูกต้อง กรุณาตรวจสอบ config")
            return

        await channel.send(embed=_embed_redeem(), view=AppSelectView(apps, self))

    @commands.Cog.listener()
    async def on_ready(self):
        if self.panel_sent:
            return
        self.panel_sent = True

        channel_id = int(self.bot.cfg.get("redeem_panel_channel_id", 0))
        if channel_id == 0:
            return

        channel = self.bot.get_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            return

        try:
            await self._send_panel(channel)
        except discord.Forbidden:
            log.warning("on_ready: missing permission in channel %d", channel_id)
        except Exception:
            log.exception("on_ready: failed to send panel to channel %d", channel_id)

    @commands.command(name="redeem")
    @commands.guild_only()
    async def redeem(self, ctx: commands.Context):
        if not isinstance(ctx.author, discord.Member):
            return
        if not _is_admin(ctx.author, self.bot.cfg.get("admin_role_id", 0)):
            return
        if not _guild_allowed(ctx.guild.id, self.bot.cfg):
            return

        try:
            await ctx.message.delete()
        except discord.Forbidden:
            pass

        await self._send_panel(ctx.channel)


async def setup(bot: commands.Bot):
    cog = Redeem(bot)
    await bot.add_cog(cog)
    bot.add_view(PersistentRedeemView(cog))