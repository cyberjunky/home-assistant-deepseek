# Changelog

## 0.1.1

**After updating:** nothing to do. Entities you already have keep their ids; to get the shorter ones, rename them (the entity → ⚙️ → Entity ID) or remove and add DeepSeek again.

- **Shorter entity ids:** a new conversation agent and AI Task are called just *DeepSeek*, so their ids are `conversation.deepseek` and `ai_task.deepseek` (with the area in front when they have one, such as `ai_task.ai_deepseek`). They were `…_conversation` and `…_ai_task`, repeating the entity's domain.

## 0.1.0

**After installing:** add the integration with an API key from platform.deepseek.com. A conversation agent, an AI Task and a balance sensor come with it.

- First version. DeepSeek's models (`deepseek-flash`, `deepseek-v4-pro`) through DeepSeek's own API: conversation agents for Assist that can control Home Assistant, AI Tasks for free text and structured data (every structured answer checked against the structure, with one retry), thinking off/low/high/max per agent or task, streaming, the account balance as a sensor, a new key asked for when DeepSeek stops accepting the old one, and diagnostics without the key.
