"""Route a question before the main model sees it: no LLM call, well under a millisecond.

1. Small talk ("hi", "thanks", "who are you") gets a fixed reply, so it never waits for the model.
2. Everything else gets the tools its topics need. Topics are matched by keyword, and tools are listed
   in one fixed order, so similar questions send the same prompt prefix and Ollama can reuse its cache.
   When no topic matches, or a short follow-up depends on the conversation, every tool is sent:
   a wrong guess may only cost speed, never the answer.

Narrowing is OFF by default (ASK_NARROW_TOOLS=1 turns it on). Measured with qwen3:8b on Ollama, it made data
questions ~1 s slower: a different tool list breaks Ollama's cached prompt prefix, so the prompt is processed
again (0.4 s -> 3-4 s), and writing the answer, not the prompt, is most of the time. Topics are still recorded.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from ..agent.tools import TOOLS

SMALL_TALK = re.compile(
    r"^\s*(?:hi+|hello|hey+|hiya|yo|howdy|good (?:morning|afternoon|evening)|thanks?(?: you)?(?: so much)?|thx|ty|cheers|"
    r"ok(?:ay)?|cool|great|nice|bye|see you|who are you|what are you|what can you do|help)\b[\s!.?,:)]*"
    r"(?:signal|there|mate)?[\s!.?)]*$",
    re.IGNORECASE)
GREETING = ("Hi! I can answer questions about your sleep, recovery, training and journal, and explain what the "
            "numbers mean. You could ask \"How did I sleep this week?\" or \"What was my training load last week?\"")
THANKS = "You're welcome! Ask me anything else about your sleep, recovery, training or journal."

# Always sent: the lookup and arithmetic tools almost every data question needs.
CORE = ("get_today", "get_day", "get_daily_series", "summarize_metric", "compare_periods", "metric_by_period", "top_days", "convert")
TOPICS: dict[str, tuple[re.Pattern[str], tuple[str, ...]]] = {
    "recovery": (re.compile(r"sleep|slept|nap|bed|wake|woke|hrv|heart rate|\brhr\b|bresting|recover|readiness|body battery|"
                            r"stress|spo2|oxygen|respirat|breath|tired|fatigue|rest\b", re.I),
                 ("get_recovery", "get_weekly_report", "correlate")),
    "training": (re.compile(r"\brun|\bran\b|jog|km\b|kilomet|mile|pace|workout|activit|exercise|train|load|vo2|fitness|race|"
                            r"\b5k\b|\b10k\b|marathon|zone|ride|cycl|bike|swim|walk|hike|sport|session|elevation|cadence|"
                            r"intensity|calorie|personal (?:best|record)|\bpr\b|fastest|longest", re.I),
                 ("get_training", "list_activities", "top_activities", "get_activity", "get_race_results", "get_weekly_report",
                  "correlate")),
    "journal": (re.compile(r"journal|mood|energy|tag|note|felt|feel|alcohol|drink|caffeine|coffee|sick|ill\b|late meal", re.I),
                ("get_journal_entries", "tag_effect", "correlate")),
    "steps": (re.compile(r"step|floors|journey|earth|landmark|achievement|badge|streak|milestone", re.I),
              ("get_journey", "get_achievements")),
    "weather": (re.compile(r"heat|hot\b|weather|temperature|humid|dew|warm|cold\b", re.I),
                ("get_activity_weather", "get_heat_sensitivity", "list_activities")),
    "research": (re.compile(r"\bwhy\b|mean|normal|healthy|good for|bad for|research|stud(?:y|ies)|science|evidence|recommend|"
                            r"necessary|worth it|optimal|ideal|should i|how much .* need|how many .* need|enough|too much|explain|what is|what's a|what are|"
                            r"affect|cause|impact|taper|overtrain|ratio", re.I),
                 ("lookup_science",)),
    "forecast": (re.compile(r"forecast|predict|tomorrow|next week", re.I), ("get_forecasts",)),
}
ORDER = list(TOOLS)  # the registry order, so the same topics always give the same tool list


@dataclass
class Route:
    kind: str                                   # "small_talk" or "data"
    reply: str | None = None                    # the fixed reply for small talk
    topics: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)  # tool names to send, in registry order
    narrowed: bool = False                      # False when every tool is sent


def route(question: str, history: list[dict[str, str]] | None = None) -> Route:
    if SMALL_TALK.match(question):
        thanks = re.match(r"\s*(?:thanks?|thx|ty|cheers)", question, re.IGNORECASE)
        return Route("small_talk", reply=THANKS if thanks else GREETING)
    text = question
    if history and len(question.split()) <= 6:  # "and yesterday?", "i mean last week": the topic is earlier on
        text += " " + " ".join(h["text"] for h in history if h.get("role") == "user")
    topics = [name for name, (pattern, _) in TOPICS.items() if pattern.search(text)]
    data_topics = [t for t in topics if t != "research"]
    if not data_topics and "research" not in topics:
        return Route("data", topics=topics, tools=list(TOOLS))
    if os.getenv("ASK_NARROW_TOOLS", "0").strip().lower() not in ("1", "true", "yes", "on"):
        return Route("data", topics=topics, tools=list(TOOLS))
    wanted = set(CORE) | {tool for name in topics for tool in TOPICS[name][1]}
    tools = [name for name in ORDER if name in wanted]
    return Route("data", topics=topics, tools=tools, narrowed=len(tools) < len(TOOLS))
