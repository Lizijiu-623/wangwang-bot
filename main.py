import os
import json
import datetime
import asyncio
import aiohttp
from aiohttp import web
import discord
from discord import app_commands
from discord.ext import commands

# 1. 这里填你要发的附件文件名（需要把这些文件也上传到仓库根目录）
ATTACHMENT_FILES = [
    "-2.png",
    "bcccb21d7ba13e4a.json"
]

LIMIT_PER_DAY = 5
DATA_FILE = "claim_records.json"

def load_records():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_records(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)

async def has_reacted(message: discord.Message, user_id: int) -> bool:
    for reaction in message.reactions:
        async for user in reaction.users():
            if user.id == user_id:
                return True
    return False

class ClaimButton(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="领取附件", style=discord.ButtonStyle.success, custom_id="claim_attachments_btn")
    async def claim(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=True)

        msg = interaction.message
        user_id = str(interaction.user.id)
        msg_id = str(msg.id)
        today = datetime.date.today().isoformat()

        reacted = await has_reacted(msg, interaction.user.id)
        if not reacted:
            await interaction.followup.send("请先给本帖首楼点一个表情反应（比如 👍），然后再点击领取！", ephemeral=True)
            return

        missing = [f for f in ATTACHMENT_FILES if not os.path.exists(f)]
        if not ATTACHMENT_FILES or missing:
            await interaction.followup.send(f"附件文件未上传完整（缺少：{', '.join(missing)}），请联系管理员。", ephemeral=True)
            return

        records = load_records()
        key = f"{user_id}_{msg_id}_{today}"
        count = records.get(key, 0)
        if count >= LIMIT_PER_DAY:
            await interaction.followup.send(f"你今天在这个帖子已经领取满 {LIMIT_PER_DAY} 次啦，明天再来吧～", ephemeral=True)
            return

        try:
            files = [discord.File(f) for f in ATTACHMENT_FILES]
            await interaction.user.send("这是您领取的附件：", files=files)
            records[key] = count + 1
            save_records(records)
            await interaction.followup.send("已通过私信发送全部附件，请去私信查收保存！", ephemeral=True)
        except discord.Forbidden:
            await interaction.followup.send("私信发送失败！请先在服务器设置里允许接收私信，然后再试。", ephemeral=True)

@bot.event
async def on_ready():
    print(f"机器人已上线：{bot.user}")

@bot.tree.command(name="发帖", description="发布一个带按钮的附件领取帖（管理员用）")
@app_commands.default_permissions(administrator=True)
async def post_panel(interaction: discord.Interaction, 版本: str = "ver1"):
    file_list = "\n".join([f"• {f}" for f in ATTACHMENT_FILES]) or "• 暂无（请先上传文件）"
    embed = discord.Embed(
        title=f"附件领取帖（{版本}）",
        description=(
            "先给本帖首楼作出任意反应（如 👍），再点击下方按钮领取。\n\n"
            "机器人会把全部附件发送到你的私信，请在私信中下载保存。\n\n"
            f"**附件名称（{len(ATTACHMENT_FILES)}个）**\n{file_list}\n\n"
            f"**当前版本**\n{版本}\n\n"
            f"**每人每帖每天最多领取 {LIMIT_PER_DAY} 次 · 一次领取全部附件**"
        ),
        color=0xF5A623
    )
    await interaction.response.send_message(embed=embed, view=ClaimButton())

async def start_web_server():
    async def health(request):
        return web.Response(text="Bot is alive!")

    app = web.Application()
    app.router.add_get("/", health)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    print(f"健康检查服务已启动，端口：{port}")

async def main():
    async with bot:
        await start_web_server()
        bot.add_view(ClaimButton())
        await bot.tree.sync()
        await bot.start(os.environ["DISCORD_TOKEN"])

if __name__ == "__main__":
    asyncio.run(main())
