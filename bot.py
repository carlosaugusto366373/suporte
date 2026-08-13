import os
import threading
import datetime
import io
from http.server import HTTPServer, BaseHTTPRequestHandler
import discord
from discord.ext import commands
from discord.ui import Select, View, Button

# --- Mini Servidor Web para o Render ---
class SimpleHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running!")

def run_server():
    port = int(os.getenv("PORT", 10000))
    server = HTTPServer(('0.0.0.0', port), SimpleHandler)
    server.serve_forever()

threading.Thread(target=run_server, daemon=True).start()
# ---------------------------------------

intents = discord.Intents.default()
intents.message_content = True
intents.guilds = True
intents.members = True

bot = commands.Bot(command_prefix="!", intents=intents)

CARGO_EQUIPE_ID = 1531979346745626664  # ID do cargo da equipe
CANAL_LOG_ID = 1510263387940978738    # ID do canal de histórico/logs de tickets

# Palavras-chave proibidas que fecham o ticket imediatamente se ditas por membros
PALAVRAS_PROIBIDAS = ["painel gratis", "xit gratis", "cheat gratis", "hacker gratis", "painel grátis", "xit grátis", "cheat grátis"]

# Dicionário temporário para armazenar quem abriu cada ticket e quando
ticket_info_cache = {}

# --- Função Auxiliar para Gerar o Log Compacto ---
async def gerar_e_enviar_log(channel: discord.TextChannel, closed_by: discord.Member, motivo: str = "No reason provided"):
    guild = channel.guild
    canal_log = guild.get_channel(CANAL_LOG_ID)
    
    info = ticket_info_cache.get(channel.id, {})
    author = info.get("author", "Desconhecido")
    open_date = info.get("open_date", "Data desconhecida")
    
    staff_msg_count = 0
    transcript_lines = []
    cargo_equipe = guild.get_role(CARGO_EQUIPE_ID)

    async for msg in channel.history(limit=None, oldest_first=True):
        is_staff = False
        if isinstance(msg.author, discord.Member):
            is_staff = (cargo_equipe in msg.author.roles) or msg.author.guild_permissions.administrator
            if is_staff:
                staff_msg_count += 1
                
        timestamp_str = msg.created_at.strftime("%d/%m/%Y %H:%M")
        transcript_lines.append(f"[{timestamp_str}] {msg.author} (#{msg.author.id}): {msg.content}")

    close_date_formatted = datetime.datetime.now().strftime("%d de agosto de %Y às %H:%M")

    # Gera o arquivo txt contendo o histórico completo
    transcript_conteudo = "\n".join(transcript_lines)
    transcript_file = discord.File(io.BytesIO(transcript_conteudo.encode("utf-8")), filename=f"transcript-{channel.name}.txt")

    # Embed compacto simulando exatamente o formato solicitado na imagem
    embed = discord.Embed(
        title="Ticket Closed",
        color=discord.Color.from_rgb(40, 40, 45),
        timestamp=datetime.datetime.utcnow()
    )
    
    embed.add_field(name="Ticket Name", value=channel.name, inline=True)
    embed.add_field(name="Ticket Author", value=f"{author.mention}" if isinstance(author, discord.Member) else str(author), inline=True)
    embed.add_field(name="Closed By", value=closed_by.mention, inline=True)
    
    embed.add_field(name="Open Date", value=open_date, inline=True)
    embed.add_field(name="Close Date", value=close_date_formatted, inline=True)
    embed.add_field(name="\u200b", value="\u200b", inline=True)
    
    embed.add_field(name="Ticket Close Reason", value=motivo, inline=False)
    
    staff_mention_str = f"[{staff_msg_count}] - {closed_by.mention}" if staff_msg_count > 0 else f"[0] - {closed_by.mention}"
    embed.add_field(name="Staff Message Count", value=staff_mention_str, inline=False)

    if canal_log:
        class DownloadTranscriptView(View):
            def __init__(self, f: discord.File):
                super().__init__(timeout=None)
                self.f = f

            @discord.ui.button(label="View Transcript", style=discord.ButtonStyle.secondary, emoji="📄", custom_id=f"transcript_{channel.id}_{datetime.datetime.now().timestamp()}")
            async def baixar_transcript(self, interaction: discord.Interaction, button: Button):
                novo_arquivo = discord.File(io.BytesIO(transcript_conteudo.encode("utf-8")), filename=f"transcript-{channel.name}.txt")
                await interaction.response.send_message("📄 Aqui está o histórico completo (transcript) deste atendimento:", file=novo_arquivo, ephemeral=True)

        view = DownloadTranscriptView(transcript_file)
        await canal_log.send(embed=embed, file=transcript_file, view=view)

    if channel.id in ticket_info_cache:
        del ticket_info_cache[channel.id]

# --- Menu de Ações do Staff ---
class StaffActionSelect(Select):
    def __init__(self, staff_member):
        self.staff_member = staff_member
        options = [
            discord.SelectOption(
                label="Pedir mais detalhes", 
                description="Solicita ao usuário mais informações ou prints (Apenas Staff)", 
                emoji="📋", 
                value="pedir_detalhes"
            ),
            discord.SelectOption(
                label="Marcar Responsável", 
                description="Menciona no chat quem assumiu o ticket (Liberado para Membros)", 
                emoji="👤", 
                value="marcar_staff"
            ),
            discord.SelectOption(
                label="Aviso de Pendência", 
                description="Avisa que o ticket está aguardando o usuário (Apenas Staff)", 
                emoji="⏳", 
                value="aviso_pendencia"
            )
        ]
        super().__init__(placeholder="⚙️ Selecione uma ação para o atendimento...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        guild = interaction.guild
        cargo_equipe = guild.get_role(CARGO_EQUIPE_ID)
        
        tem_cargo = cargo_equipe in interaction.user.roles if cargo_equipe else False
        e_admin = interaction.user.guild_permissions.administrator
        e_staff = tem_cargo or e_admin

        escolha = self.values[0]

        if escolha == "marcar_staff":
            await interaction.response.send_message(
                f"📌 **Atualização:** O staff responsável por este atendimento é {self.staff_member.mention}."
            )
            return

        if not e_staff:
            await interaction.response.send_message("❌ Apenas membros da equipe podem usar esta opção específica.", ephemeral=True)
            return

        if escolha == "pedir_detalhes":
            await interaction.response.send_message(
                f"💬 **{interaction.user.mention} solicitou:** Por favor, envie mais detalhes, capturas de tela (prints) ou o comprovante necessário para darmos continuidade ao seu atendimento."
            )
        elif escolha == "aviso_pendencia":
            await interaction.response.send_message(
                f"⏳ **Aviso:** Este atendimento está marcado como pendente aguardando o retorno do usuário."
            )

class StaffActionView(View):
    def __init__(self, staff_member):
        super().__init__(timeout=None)
        self.add_item(StaffActionSelect(staff_member))

# --- View Principal de Controle do Ticket ---
class TicketControlView(View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Assumir Caso", style=discord.ButtonStyle.primary, emoji="🛡️", custom_id="assumir_ticket_persistent")
    async def assumir_ticket(self, interaction: discord.Interaction, button: Button):
        guild = interaction.guild
        cargo_equipe = guild.get_role(CARGO_EQUIPE_ID)
        
        tem_cargo = cargo_equipe in interaction.user.roles if cargo_equipe else False
        e_admin = interaction.user.guild_permissions.administrator

        if not tem_cargo and not e_admin:
            await interaction.response.send_message("❌ Apenas membros autorizados da equipe podem assumir este atendimento.", ephemeral=True)
            return

        button.disabled = True
        button.label = f"Atendido por {interaction.user.display_name}"
        button.style = discord.ButtonStyle.secondary

        try:
            if interaction.message.embeds:
                embed = interaction.message.embeds[0]
                embed.color = discord.Color.blurple()
                embed.add_field(name="💼 Status do Atendimento", value=f"Assumido por: {interaction.user.mention}", inline=False)
                await interaction.response.edit_message(embed=embed, view=self)
            else:
                await interaction.response.edit_message(view=self)
        except Exception:
            await interaction.response.edit_message(view=self)

        await interaction.channel.send(
            f"✅ Atendimento assumido por {interaction.user.mention}!\n"
            f"Utilize o menu abaixo caso precise executar ações rápidas:",
            view=StaffActionView(interaction.user)
        )

    @discord.ui.button(label="Encerrar Atendimento", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="fechar_ticket_persistent")
    async def fechar_ticket(self, interaction: discord.Interaction, button: Button):
        guild = interaction.guild
        cargo_equipe = guild.get_role(CARGO_EQUIPE_ID)
        
        tem_cargo = cargo_equipe in interaction.user.roles if cargo_equipe else False
        e_admin = interaction.user.guild_permissions.administrator

        if not tem_cargo and not e_admin:
            await interaction.response.send_message("❌ Apenas membros da equipe podem fechar este ticket.", ephemeral=True)
            return

        await interaction.response.send_message("⚠️ **Encerrando o ticket, gerando log e apagando o canal em 5 segundos...**")
        await gerar_e_enviar_log(interaction.channel, interaction.user, motivo="Fechado manualmente pela equipe")
        
        await discord.utils.sleep_until(discord.utils.utcnow() + datetime.timedelta(seconds=5))
        await interaction.channel.delete()

class TicketSelect(Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="SUPORTE GERAL", description="Dúvidas ou problemas gerais com a comunidade", emoji="🎟️", value="suporte"),
            discord.SelectOption(label="RESGATE DE PRODUTO", description="Efetuar o resgate de itens adquiridos", emoji="🎁", value="resgatar"),
            discord.SelectOption(label="PARCERIAS", description="Propostas de parcerias com o servidor", emoji="💎", value="parcerias"),
            discord.SelectOption(label="REEMBOLSOS", description="Solicitações e suporte para reembolsos", emoji="💸", value="reembolsos")
        ]
        super().__init__(placeholder="📂 Clique aqui para escolher o departamento...", min_values=1, max_values=1, options=options, custom_id="menu_ticket_principal")

    async def callback(self, interaction: discord.Interaction):
        guild = interaction.guild
        member = interaction.user
        escolha = self.values[0]

        prefixos = {
            "suporte": "suporte",
            "resgatar": "resgatar",
            "parcerias": "parceria",
            "reembolsos": "reembolso"
        }
        nome_canal = f"{prefixos[escolha]}-{member.name.lower()}"

        existing_channel = discord.utils.get(guild.text_channels, name=nome_canal)
        if existing_channel:
            await interaction.response.send_message(f"❌ Você já possui um canal de atendimento aberto em {existing_channel.mention}!", ephemeral=True)
            return

        cargo_equipe = guild.get_role(CARGO_EQUIPE_ID)

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            member: discord.PermissionOverwrite(read_messages=True, send_messages=True, attach_files=True),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
        }

        if cargo_equipe:
            overwrites[cargo_equipe] = discord.PermissionOverwrite(read_messages=True, send_messages=True, attach_files=True)

        ticket_channel = await guild.create_text_channel(
            name=nome_canal,
            overwrites=overwrites,
            topic=f"Departamento: {escolha.upper()} | Aberto por: {member.display_name} (ID: {member.id})"
        )

        open_date_str = datetime.datetime.now().strftime("%d de agosto de %Y às %H:%M")
        ticket_info_cache[ticket_channel.id] = {
            "author": member,
            "open_date": open_date_str
        }

        await interaction.response.send_message(f"✅ Seu canal de atendimento foi criado com sucesso: {ticket_channel.mention}", ephemeral=True)

        cores = {
            "suporte": discord.Color.from_rgb(255, 140, 0),
            "resgatar": discord.Color.from_rgb(46, 204, 113),
            "parcerias": discord.Color.from_rgb(155, 89, 182),
            "reembolsos": discord.Color.from_rgb(231, 76, 60)
        }

        embed = discord.Embed(
            title=f"Painel de Atendimento — {escolha.upper()}",
            description=f"Olá {member.mention}, seja bem-vindo ao seu ticket. Nossa equipe foi notificada e responderá o mais breve possível.",
            color=cores.get(escolha, discord.Color.orange()),
            timestamp=discord.utils.utcnow()
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(
            name="📋 Recomendações Importantes",
            value=(
                "• Descreva o seu problema detalhadamente com prints/provas.\n"
                "• Evite menções desnecessárias aos membros da equipe.\n"
                "• Mantenha a educação e o respeito durante todo o suporte."
            ),
            inline=False
        )
        embed.set_footer(text="QZZ Community • Sistema Profissional de Atendimento", icon_url=guild.icon.url if guild.icon else None)
        
        menor_cargo_texto = f"<@&{CARGO_EQUIPE_ID}>" if cargo_equipe else ""
        await ticket_channel.send(content=menor_cargo_texto, embed=embed, view=TicketControlView())

class TicketView(View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(TicketSelect())

@bot.event
async def on_ready():
    print(f"Bot conectado como {bot.user} e pronto para uso!")

@bot.event
async def on_message(message):
    if message.author.bot:
        return

    if message.channel.name.startswith(("suporte-", "resgatar-", "parceria-", "reembolso-")):
        guild = message.guild
        cargo_equipe = guild.get_role(CARGO_EQUIPE_ID)
        
        e_staff = cargo_equipe in message.author.roles if cargo_equipe else False
        e_admin = message.author.guild_permissions.administrator

        if not e_staff and not e_admin:
            conteudo_minusculo = message.content.lower()
            for palavra in PALAVRAS_PROIBIDAS:
                if palavra in conteudo_minusculo:
                    try:
                        await message.channel.send(
                            f"🚨 **[SEGURANÇA]** {message.author.mention}, termos proibidos detectados. Este ticket será encerrado automaticamente por segurança."
                        )
                        bot_member = guild.me
                        await gerar_e_enviar_log(message.channel, bot_member, motivo="Termos proibidos detectados (Segurança)")
                        
                        await discord.utils.sleep_until(discord.utils.utcnow() + datetime.timedelta(seconds=3))
                        await message.channel.delete()
                    except Exception:
                        pass
                    return

    await bot.process_commands(message)

@bot.command(name="painelticket")
@commands.has_role(CARGO_EQUIPE_ID)
async def painelticket(ctx):
    embed = discord.Embed(
        title="QZZ COMMUNITY — Central de Atendimento",
        description=(
            "Bem-vindo ao sistema oficial de suporte da **QZZ Community**.\n\n"
            "Caso precise de assistência técnica, queira resgatar algum produto, negociar parcerias ou tirar dúvidas sobre reembolsos, selecione a categoria correspondente no menu abaixo.\n\n"
            "🕒 **Horários de Atendimento:**\n"
            "• **Dias Normais:** 08:00 às 23:00\n"
            "• **Sábado e Domingo:** 13:00 às 23:00\n"
            "• **Feriados:** 08:00 às 23:00\n\n"
            "⚠️ *Utilize o sistema com responsabilidade. Evite abrir tickets sem necessidade.*"
        ),
        color=discord.Color.from_rgb(255, 102, 0),
        timestamp=discord.utils.utcnow()
    )
    
    embed.set_image(url="https://cdn.discordapp.com/attachments/1491626518219198639/1533672838253379664/supo.webp?ex=6a7157a2&is=6a700622&hm=741436dec635053ffbe19fa77393270716d6d4e4cdc045e1461ac4e026156424&")
    embed.set_footer(text="QZZ Community © Todos os direitos reservados.", icon_url=ctx.guild.icon.url if ctx.guild.icon else None)
    
    await ctx.send(embed=embed, view=TicketView())

@painelticket.error
async def painelticket_error(ctx, error):
    if isinstance(error, commands.MissingRole):
        await ctx.send("❌ Apenas membros com o cargo autorizado da equipe podem executar este comando.", delete_after=5)
    elif isinstance(error, commands.MissingPermissions):
        await ctx.send("❌ Você não possui permissão para executar este comando.", delete_after=5)

# Pega o token de forma segura através das variáveis de ambiente do Render
TOKEN = os.getenv("DISCORD_TOKEN")
bot.run(TOKEN)