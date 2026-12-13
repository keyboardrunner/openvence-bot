# Openvence deployment (single VPS)

This is the first-pilot deployment: one Telegram bot process using long polling. It requires no public inbound ports, reverse proxy, database, or domain.

## Requirements

- A small Linux VPS with Docker Engine and the Docker Compose plugin.
- Git installed.
- Repository access.
- Telegram, Tavily, and Polza credentials stored only in the server's `.env` file.

## Configure

1. Clone the repository and enter its directory.
2. Copy `.env.example` to `.env`.
3. Set `TELEGRAM_BOT_TOKEN`, `TAVILY_API_KEY`, and `POLZA_API_KEY`.
4. Keep `POLZA_ANALYSIS_MODEL=anthropic/claude-sonnet-5.5` and `POLZA_FAST_MODEL=deepseek/deepseek-v4.1-flash`.
5. Restrict the env file: `chmod 600 .env`.

The Compose file enables the intended hybrid pipeline: DeepSeek handles claim extraction and search planning; Sonnet handles evidence synthesis and the final assessment. Semantic and causal side-paths remain disabled. Search providers remain the source of evidence; neither model can create citations or source URLs.

## Start and inspect

```bash
docker compose build
docker compose up -d
docker compose ps
docker compose logs --tail=100 -f openvence
```

Open Telegram and send `/start` to the bot. Then test a short factual claim and a public article URL. In a group, reply to a specific message with `/check`.

## Update

```bash
git pull
docker compose build
docker compose up -d
docker compose ps
```

## Stop

```bash
docker compose down
```

## Operational notes

- The container runs as a non-root user, has a read-only root filesystem, drops Linux capabilities, and restarts after process failure.
- Long polling needs outbound HTTPS access to Telegram, Polza, search providers, and public article hosts. No inbound firewall port is required.
- Do not expose `.env`, add it to Git, or paste its contents into chat.
- This is a single-instance pilot. Do not run two polling instances with the same Telegram token.
- Backups are not needed for application state yet because the MVP does not persist user data or check history. Preserve the deployment configuration securely.
- Container restart is not a substitute for application-level monitoring. Check logs and Telegram delivery during the closed pilot.
