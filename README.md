[![GitHub Release][releases-shield]][releases]
[![GitHub Activity][commits-shield]][commits]
[![License][license-shield]](LICENSE)
![Project Maintenance][maintenance-shield]

[![Donate via PayPal](https://img.shields.io/badge/Donate-PayPal-blue.svg?style=for-the-badge&logo=paypal)](https://www.paypal.me/cyberjunkynl/)
[![Sponsor on GitHub](https://img.shields.io/badge/Sponsor-GitHub-red.svg?style=for-the-badge&logo=github)](https://github.com/sponsors/cyberjunky)

# DeepSeek

<img src="custom_components/deepseek/brand/icon.png" alt="DeepSeek" width="128" align="right">

DeepSeek's language models in Home Assistant, straight from DeepSeek's own API: a **conversation
agent** for Assist that can control your home, and an **AI Task** for automations and apps that
need text or structured data, such as sorting a link into a category with tags. DeepSeek is one of
the cheapest capable models there is, and this integration pays DeepSeek directly, with no
middleman's fee on top.

It is built the way Home Assistant's own OpenAI, Anthropic and OpenRouter integrations are:
conversation agents and AI Tasks as parts of one integration, streaming answers, Home Assistant's
tools, and errors that say what to do.

## What you get

| | |
|---|---|
| **Conversation agent** | For Assist: answers in your language, streamed as it writes. With *Control Home Assistant* on, it can see and control what you expose to Assist |
| **AI Task** | For `ai_task.generate_data`: free text, or data in a structure you give (a category from a list, tags, a date, ...). Every structured answer is checked against the structure; an answer that doesn't fit is asked for once more before it counts as an error |
| **Balance** | A sensor with what is left on your DeepSeek account (in USD or CNY), read every quarter of an hour, so an automation can warn you before it runs out |

One of each comes with the integration. You can add more, each with its own model and settings,
for example a conversation agent that thinks before it answers next to a fast one.

**Thinking.** DeepSeek's models can think before they answer. *Off* (the default) answers at once:
right for Assist and for sorting data. *Low*, *High* and *Maximum* are better on hard questions, but
slower, and the thinking is paid as output.

## Costs

DeepSeek charges per million tokens, at the prices on [its pricing page](https://api-docs.deepseek.com/quick_start/pricing).
In November 2026, for `deepseek-flash` (the default):

| | Off-peak | Peak |
|---|---|---|
| Input | $0.15 | $0.30 |
| Input that DeepSeek has cached | $0.003 | $0.006 |
| Output | $0.60 | $1.20 |

Peak is 01:00–04:00 and 06:00–10:00 UTC on weekdays; the rest is off-peak, at half the price.
Sorting one link (about 1,500 tokens in, 150 out) costs roughly $0.0003, so **a thousand items cost
about 30 cents**. `deepseek-v4-pro` costs three to four times as much.

## Installation

Through HACS: add `https://github.com/cyberjunky/home-assistant-deepseek` as a custom repository of
the type *Integration*, install **DeepSeek**, and restart Home Assistant.

## Setup

1. At [platform.deepseek.com](https://platform.deepseek.com): sign up, put some credit on the
   account (**Top up**; a few dollars lasts a long time), and make a key under **API keys**.
2. In Home Assistant: **Settings → Devices & services → Add integration → DeepSeek**, and paste the
   key.

That adds `conversation.deepseek`, `ai_task.deepseek` and `sensor.deepseek_account_balance`.
Home Assistant puts the area in front when you give the devices one: in an area *AI* they are
`ai_task.ai_deepseek` and so on.

- **Assist:** **Settings → Voice assistants**, pick an assistant, and choose *DeepSeek* as its
  conversation agent.
- **Apps and automations that use AI Task** find `ai_task.deepseek` by themselves, or name it as
  their AI Task entity. In **Settings → System → General → AI suggestions** you can make
  it Home Assistant's default AI Task.

### Settings per conversation agent or AI Task

**Settings → Devices & services → DeepSeek**, then the ⋮ of a conversation agent or AI Task →
*Reconfigure*:

| Setting | Default | |
|---|---|---|
| Model | `deepseek-flash` | The models your key can use, as DeepSeek lists them. `deepseek-flash` is fast and cheap, `deepseek-v4-pro` the large one |
| Thinking | Off | Off, Low, High or Maximum (see above) |
| Instructions | Home Assistant's default | Conversation only: how the agent behaves. Templates work |
| Control Home Assistant | Assist | Conversation only: what it may see and control. Empty: it only talks |
| Temperature | 1.0 | Conversation only: higher is more varied. Only used with thinking off |
| Maximum answer length | 4096 tokens | Longer answers are cut off at this length |

A new API key: the ⋮ of the integration → *Reconfigure*. When DeepSeek stops accepting the key,
Home Assistant asks for a new one by itself.

## When something goes wrong

The error says what is up:

| It says | |
|---|---|
| The DeepSeek account is out of credit | Top up at platform.deepseek.com. The *Balance* sensor shows it coming |
| DeepSeek is getting too many requests / is overloaded | DeepSeek is busy; each request is already tried three times. Try again shortly |
| DeepSeek doesn't accept the API key | The key was deleted or is wrong; Home Assistant asks for a new one |
| The answer did not fit the requested structure | DeepSeek answered twice with something that isn't the asked structure. A clearer instruction usually helps |

**Diagnostics:** the ⋮ of the integration → *Download diagnostics* gives the settings, the models and
the balance. The API key is left out.

## Privacy

What you ask, the instructions, and with *Control Home Assistant* on the names and states of what you
expose to Assist, go to DeepSeek, whose servers are in China (see the privacy policy on
deepseek.com). Expose to Assist only what you are happy to send.

## Development

```bash
uv venv --python 3.14
uv pip install -r requirements_test.txt
uv run pytest -q
uvx ruff check custom_components tests
```

The tests run against a fake DeepSeek that answers from a script (text, thinking and tool calls),
so no key or credit is needed.

## 💖 Support This Project

If you find this integration useful, please consider supporting its continued development:

[![Donate via PayPal](https://img.shields.io/badge/Donate-PayPal-blue.svg?style=for-the-badge&logo=paypal)](https://www.paypal.me/cyberjunkynl/)
[![Sponsor on GitHub](https://img.shields.io/badge/Sponsor-GitHub-red.svg?style=for-the-badge&logo=github)](https://github.com/sponsors/cyberjunky)

## License

MIT, see [LICENSE](LICENSE). It talks to DeepSeek with the [OpenAI Python library](https://github.com/openai/openai-python),
which DeepSeek's API is compatible with. Not affiliated with DeepSeek.

---

[releases-shield]: https://img.shields.io/github/release/cyberjunky/home-assistant-deepseek.svg?style=for-the-badge
[releases]: https://github.com/cyberjunky/home-assistant-deepseek/releases
[commits-shield]: https://img.shields.io/github/commit-activity/y/cyberjunky/home-assistant-deepseek.svg?style=for-the-badge
[commits]: https://github.com/cyberjunky/home-assistant-deepseek/commits/main
[license-shield]: https://img.shields.io/github/license/cyberjunky/home-assistant-deepseek.svg?style=for-the-badge
[maintenance-shield]: https://img.shields.io/badge/maintainer-cyberjunky-blue.svg?style=for-the-badge
