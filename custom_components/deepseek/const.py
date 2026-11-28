"""Constants for the DeepSeek integration."""

import logging

from homeassistant.const import CONF_LLM_HASS_API, CONF_PROMPT
from homeassistant.helpers import llm

DOMAIN = "deepseek"
LOGGER = logging.getLogger(__package__)

BASE_URL = "https://api.deepseek.com"

CONF_REASONING_EFFORT = "reasoning_effort"
CONF_MAX_TOKENS = "max_tokens"
CONF_TEMPERATURE = "temperature"

# Just the name: "AI Task" or "Conversation" would only repeat the entity's domain in its id
DEFAULT_CONVERSATION_NAME = "DeepSeek"
DEFAULT_AI_TASK_NAME = "DeepSeek"

# deepseek-flash is DeepSeek's fast and cheap model (V4.1 Flash); deepseek-v4-pro the large one
DEFAULT_MODEL = "deepseek-flash"
KNOWN_MODELS = ["deepseek-flash", "deepseek-v4-pro"]

# "none" turns thinking off: fast and cheap, right for Assist and for sorting data.
# low, high and max let the model think first, which takes longer and costs more output tokens.
REASONING_EFFORTS = ["none", "low", "high", "max"]
DEFAULT_REASONING_EFFORT = "none"
DEFAULT_MAX_TOKENS = 4096
DEFAULT_TEMPERATURE = 1.0

RECOMMENDED_CONVERSATION_OPTIONS = {
    CONF_LLM_HASS_API: [llm.LLM_API_ASSIST],
    CONF_PROMPT: llm.DEFAULT_INSTRUCTIONS_PROMPT,
    "model": DEFAULT_MODEL,
    CONF_REASONING_EFFORT: DEFAULT_REASONING_EFFORT,
    CONF_MAX_TOKENS: DEFAULT_MAX_TOKENS,
    CONF_TEMPERATURE: DEFAULT_TEMPERATURE,
}
RECOMMENDED_AI_TASK_OPTIONS = {
    "model": DEFAULT_MODEL,
    CONF_REASONING_EFFORT: DEFAULT_REASONING_EFFORT,
    CONF_MAX_TOKENS: DEFAULT_MAX_TOKENS,
}

# Requests that think may take minutes; without thinking an answer comes in seconds
TIMEOUT_THINKING = 300.0
TIMEOUT_DIRECT = 90.0
BALANCE_INTERVAL_MINUTES = 15
