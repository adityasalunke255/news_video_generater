import feedparser
from typing import List, Dict

# India-focused + Global reputable sources (RSS)
RSS_SOURCES = [
    # India
    "https://timesofindia.indiatimes.com/rssfeedstopstories.cms",
    "https://www.thehindu.com/news/national/feeder/default.rss",
    "https://indianexpress.com/section/india/feed/",
    "https://www.ndtv.com/rss",
    "https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml",
    "https://www.livemint.com/rss/news",
    "https://economictimes.indiatimes.com/rssfeedsdefault.cms",
    "https://www.indiatoday.in/rss/home",
    "https://www.moneycontrol.com/rss/latestnews.xml",
    # Global
    "https://rss.nytimes.com/services/xml/rss/nyt/World.xml",
    "https://feeds.bbci.co.uk/news/world/rss.xml",
    "https://feeds.bbci.co.uk/news/technology/rss.xml",
    "https://www.aljazeera.com/xml/rss/all.xml",
    "https://www.theguardian.com/world/rss",
    "https://www.ft.com/rss/world",
    "https://feeds.a.dj.com/rss/RSSWorldNews.xml",
    "https://www.reuters.com/world/rss",
    "https://apnews.com/hub/ap-top-news?utm_source=apnews.com&utm_medium=referral&utm_campaign=aprss",
    "https://www.cnn.com/rss/edition_world.rss",
    "https://www.bloomberg.com/feed/podcast/bloomberg-daybreak-asia.xml",  # news-focused feed
    "https://www.scmp.com/rss/91/feed",
    "https://www.globaltimes.cn/rss/1.xml",
]

def fetch_news(category: str, limit: int = 5) -> List[Dict[str, str]]:
    category_lower = (category or "").lower()
    results: List[Dict[str, str]] = []
    for url in RSS_SOURCES:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:limit * 2]:
                title = getattr(entry, "title", "")
                summary = getattr(entry, "summary", getattr(entry, "description", ""))
                if not category_lower or category_lower in title.lower() or category_lower in summary.lower():
                    results.append({"title": title, "summary": summary})
                    if len(results) >= limit:
                        return results
        except Exception:
            continue
    # Fallback generic content
    if not results:
        results.append({
            "title": f"Latest {category} news",
            "summary": "No specific items matched; using generic placeholder summary."
        })
    return results