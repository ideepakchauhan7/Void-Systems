from __future__ import annotations

import hashlib
import os
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.shared.agent_base import AgentBase, run_agent_cli
from agents.shared.storage import SQLiteStore
from agents.shared.utils import read_json, write_json


class NewsSentimentAgent(AgentBase):
    FEEDS = [
        "https://www.rbi.org.in/pressreleases_rss.xml",
        "https://www.sebi.gov.in/sebirss.xml",
        "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    ]

    def __init__(self) -> None:
        super().__init__("news_sentiment_agent", 300, market_hours_only=True)
        self.store = SQLiteStore()

    async def run_once(self) -> None:
        seen = set(self.store.get_json("news_seen_hashes", []))
        events = read_json("void-systems/intelligence/agents/signals/news_events.json", {"events": []}).get("events", [])
        if os.getenv("AGENT_TEST_MODE") == "true":
            self.log("INFO", "news_sentiment_test_mode", seen=len(seen), cached_events=len(events))
            return
        fetched = await self._fetch_feeds()
        unseen = []
        for item in fetched:
            key = hashlib.sha256((item.get("link", "") + item.get("title", "")).encode()).hexdigest()
            if key in seen:
                continue
            seen.add(key)
            unseen.append(item)
        new_items = []
        for item in unseen:
            classification = await self.ai_json("Classify this financial news item.", data=item)
            if not classification:
                classification = {"sentiment": "NEUTRAL", "impact": "LOW", "action": "HOLD", "confidence": 50, "reasoning": "No model classification available."}
            event = {**item, **classification, "ts_ns": time.time_ns()}
            events.append(event)
            new_items.append(event)
            if classification.get("impact") == "HIGH":
                await self.alert(f"HIGH impact news: {item.get('title')} action={classification.get('action')}", "CRITICAL")
        self.store.set_json("news_seen_hashes", list(seen)[-5000:])
        write_json("void-systems/intelligence/agents/signals/news_events.json", {"ts_ns": time.time_ns(), "events": events[-500:]})
        self.log("INFO", "news_sentiment", new_items=len(new_items), total_events=len(events[-500:]))

    async def _fetch_feeds(self) -> list[dict]:
        items = []
        try:
            import feedparser
            for feed in self.FEEDS:
                parsed = feedparser.parse(feed)
                for entry in parsed.entries[:20]:
                    items.append({"title": entry.get("title", ""), "summary": entry.get("summary", ""), "link": entry.get("link", ""), "source": feed})
        except Exception:
            return items
        return items


if __name__ == "__main__":
    run_agent_cli(NewsSentimentAgent())
