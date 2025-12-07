# Moderation Bot / Бот-модератор

This repository contains a Telegram moderation bot implemented with Aiogram and Google Gemini (genai). The bot supports basic moderation commands, AI-assisted automoderation, and Redis-backed storage for state.

Этот репозиторий содержит Telegram бота-модератора, реализованного на Aiogram с использованием Google Gemini (genai). Бот поддерживает базовые команды модерации, автомодерацию с помощью ИИ и хранение состояния в Redis.

**Features / Возможности**
- **Automoderation**: AI-assisted analysis of recent messages to detect clear rule violations and mute offenders. / Автомодерация: анализ сообщений ИИ для выявления явных нарушений и выдачи мута.
- **Admin commands**: warn, mute, unmute, ban, unban, clear warnings, toggling automoderation. / Команды админа: warn, mute, unmute, ban, unban, clearwarns, включение/выключение автомодерации.
- **Redis storage**: warnings, mutes, member cache and message queue are stored in Redis. / Хранение в Redis: предупреждения, мьюты, кэш участников и очередь сообщений.
- **Docker-ready**: includes `Dockerfile` and `docker-compose.yml` for easy deployment. / Готов к Docker: содержит `Dockerfile` и `docker-compose.yml`.

**Requirements / Зависимости**
- Python 3.11+ (recommended). / Python 3.11+
- See `requirements.txt` for exact Python packages. / Смотрите `requirements.txt` для списка пакетов.

**Configuration / Конфигурация**
Open `bot.py` and set the following constants (or configure via environment when running in Docker):

- `BOT_TOKEN` - Telegram bot token.
- `GEMINI_API_KEY` - Google Gemini / genai API key (optional; required for automoderation).
- `REDIS_URL` - Redis URL (defaults in repo point to `redis://redis:6379` for compose).
- `GROUP_ID` - Telegram group ID where the bot operates.
- `ADMIN_IDS` - List of admin Telegram user IDs allowed to use admin commands.

Note: The file currently contains placeholder values. Replace them with real values before running. / В файле `bot.py` стоят заглушки — замените их на реальные значения перед запуском.

**Run with Docker / Запуск в Docker**
The repository includes `Dockerfile` and `docker-compose.yml`. By default `REDIS_URL` points to a `redis` service expected in compose.

Start with Docker Compose (PowerShell):

```powershell
docker-compose up --build -d
```

Check logs:

```powershell
docker-compose logs -f
```

Stop:

```powershell
docker-compose down
```

**Bot Commands / Команды бота**
- `/rules` - show chat rules. / показать правила
- `/help` - help (different view for admins). / помощь
- `/warn` - issue a warning (reply to a user's message). / выдать предупреждение (ответ на сообщение)
- `/mute [time] [reason]` - mute a user (reply). Time examples: `30m`, `2h`, `1d`. / замутить пользователя
- `/unmute` - unmute a user (reply). / размутить
- `/ban` - ban user permanently (reply). / забанить
- `/unban` - unban by reply or by ID. / разбанить
- `/automoder on/off` - enable/disable AI automoderation. / включить/выключить автомодерацию
- `/status` - show bot status. / статус бота
- `/callalld` - mention collected members (admins only). / упомянуть участников

**Notes & Security / Заметки и безопасность**
- Keep `BOT_TOKEN` and `GEMINI_API_KEY` secret. Do not commit real keys to source control. / Храните токены в безопасности.
- The AI analysis code expects strict JSON-only responses from the model; if you change the model or prompt, validate parsing. / Код для ИИ ожидает JSON — проверяйте корректность ответов модели.
- This README is a minimal guide. Adapt configuration to your environment and consider reading Aiogram and genai docs for production hardening. / README — минимальное руководство. Настройте окружение и прочитайте документацию Aiogram и genai для production.

**Contributing / Контрибуция**
- Feel free to open issues or PRs to improve features, docs or fixes. / Открывайте issues или PR для улучшений.

**License / Лицензия**
- No license specified. Add a `LICENSE` file if you plan to publish under a specific license. / Лицензия не указана.

