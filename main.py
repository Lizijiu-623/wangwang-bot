import os
import json
import datetime
import asyncio
import re
from aiohttp import web
import discord
from discord import app_commands
from discord.ext import commands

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
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

def parse_message_link(link: str):
    # 匹配 https://discord.com/channels/服务器ID/频道ID/消息ID
    m = re.match(r"https?://discord\.com/channels/(\d+)/(\d+)/(\d+)", link.strip())
    if not m:
        return None, None, None
    return int(m.group(1)), int(m.group(2)), int(m.group(3))

async def has_reacted(message: discord.Message, user_id: int) -> bool:
    # 重新获取消息，保证拿到最新反应
    fresh = await message.channel.fetch_message(message.id)
    for reaction in fresh.reactions:
        async for user in reaction.users():
            if user.id == user_id:
                return True
    return False

class ClaimButton(discord.ui.View):
    def __init__(self, source_channel_id: int, source_message_id: int):
        super().__init__(timeout=None)
        self.source_channel_id = source_channel_id
        self.source_message_id = source_message_id

    @discord.ui.button(label="领取附件", style=discord.ButtonStyle.success)
    async def claim(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=True)

        # 1. 检查是否给本帖卡片首楼点了表情反应
        reacted = await has_reacted(interaction.message, interaction.user.id)
        if not reacted:
            await interaction.followup.send("请先给本帖首楼点一个任意表情（比如 👍），再点击领取！", ephemeral=True)
            return

        # 2. 去源帖子实时读取最新附件（你编辑源帖子后会自动拿最新）
        source_channel = bot.get_channel(self.source_channel_id)
        if not source_channel:
            try:
                source_channel = await bot.fetch_channel(self.source_channel_id)
            except Exception:
                await interaction.followup.send("找不到存放附件的源帖子频道，请联系管理员。", ephemeral=True)
                return

        try:
            source_msg = await source_channel.fetch_message(self.source_message_id)
        except Exception:
            await interaction.followup.send("找不到源帖子，可能被删除了，请联系管理员。", ephemeral=True)
            return

        attachments = source_msg.attachments
        if not attachments:
            await interaction.followup.send("源帖子里没有附件，请联系管理员重新编辑上传。", ephemeral=True)
            return

        # 3. 校验每日领取次数
        today = datetime.date.today().isoformat()
        user_id = str(interaction.user.id)
        post_id = str(self.source_message_id)
        key = f"{user_id}_{post_id}_{today}"

        records = load_records()
        count = records.get(key, 0)
        if count >= LIMIT_PER_DAY:
            await interaction.followup.send(f"你今天在这个帖子已经领满 {LIMIT_PER_DAY} 次啦，明天再来吧～", ephemeral=True)
            return

        # 4. 把源帖子的附件转成文件私信发给本人
        try:
            files = [await att.to_file() for att in attachments]
            await interaction.user.send("这是您领取的附件，请保存：", files=files)
            records[key] = count + 1
            save_records(records)
            await interaction.followup.send("已通过私信发送全部附件，请去私信查收！", ephemeral=True)
        except discord.Forbidden:
            await interaction.followup.send("私信发送失败！请先在服务器隐私设置里允许接收私信，然后再点一次。", ephemeral=True)
        except Exception as e:
            print("发送失败:", e)
            await interaction.followup.send("发送时出错了，请联系管理员查看日志。", ephemeral=True)

@bot.event
async def on_ready():
    print(f"旺旺已上线：{bot.user}")
    try:
        await bot.tree.sync()
    except Exception as e:
        print("同步命令失败:", e)

@bot.tree.command(name="发帖", description="根据你发的文件源帖生成一张领取卡片")
@app_commands.describe(源帖子链接="长按你放文件的那条消息 -> 复制消息链接，粘贴到这里", 版本="显示在卡片上的版本号")
@app_commands.default_permissions(administrator=True)
async def post_panel(interaction: discord.Interaction, 源帖子链接: str, 版本: str = "ver1"):
    guild_id, channel_id, message_id = parse_message_link(源帖子链接)
    if not channel_id or not message_id:
        await interaction.response.send_message("链接格式不对，请复制 Discord 消息链接（以 https://discord.com/channels/ 开头）", ephemeral=True)
        return

    try:
        source_channel = bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)
        source_msg = await source_channel.fetch_message(message_id)
    except Exception:
        await interaction.response.send_message("读取不到源帖子，请确认机器人有权限看到那个频道。", ephemeral=True)
        return

    attachments = source_msg.attachments
    file_list = "\n".join([f"• {a.filename}" for a in attachments]) if attachments else "• 源帖子暂无附件"

    embed = discord.Embed(
        title=f"附件领取帖（{版本}）",
        description=(
            "先给本帖首楼作出任意反应（如 👍），再点击下方按钮领取。\n\n"
            "旺旺会把全部附件发送到你的私信，请在私信中下载保存。\n\n"
            f"**附件名称（{len(attachments)}个）**\n{file_list}\n\n"
            f"**当前版本**\n{版本}\n\n"
            f"**每人每帖每天最多领取 {LIMIT_PER_DAY} 次 · 一次领取全部附件**"
        ),
        color=0xF5A623
    )
    view = ClaimButton(channel_id, message_id)
    await interaction.response.send_message(embed=embed, view=view)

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
        await bot.start(os.environ["DISCORD_TOKEN"])

if __name__ == "__main__":
    asyncio.run(main())
