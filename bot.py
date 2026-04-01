import os
import asyncio
import logging
from datetime import datetime
import httpx
from telegram import Bot
from telegram.constants import ParseMode
import yfinance as yf
import pandas as pd

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]

# Vanguard ETF tickers (LSE-listed, GBP)
TICKERS = {
    "Vanguard S&P 500 ETF (VUSA)": {"ticker": "VUSA.L", "monthly_amount": 1000},
    "Vanguard FTSE All-World ETF (VWRL)": {"ticker": "VWRL.L", "monthly_amount": 300},
}

def analyze_ticker(symbol: str) -> dict:
    """Fetch price data and compute indicators."""
    tk = yf.Ticker(symbol)
    hist = tk.history(period="6mo", interval="1d")

    if hist.empty:
        return None

    close = hist["Close"]
    current_price = close.iloc[-1]

    # Moving averages
    ma50 = close.rolling(50).mean().iloc[-1]
    ma200 = close.rolling(200).mean().iloc[-1] if len(close) >= 200 else None

    # RSI (14-day)
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    rs = gain / loss
    rsi = (100 - (100 / (1 + rs))).iloc[-1]

    # Price vs 52-week high/low
    high_52w = close.rolling(252).max().iloc[-1] if len(close) >= 252 else close.max()
    low_52w = close.rolling(252).min().iloc[-1] if len(close) >= 252 else close.min()
    pct_from_high = ((current_price - high_52w) / high_52w) * 100
    pct_from_low = ((current_price - low_52w) / low_52w) * 100

    # 1-month return
    month_ago_price = close.iloc[-22] if len(close) >= 22 else close.iloc[0]
    monthly_return = ((current_price - month_ago_price) / month_ago_price) * 100

    # Signal scoring
    score = 0
    reasons = []

    # Above MA50 = trend is up
    if current_price > ma50:
        score += 1
        reasons.append("✅ Price above 50-day MA (uptrend)")
    else:
        score -= 1
        reasons.append("⚠️ Price below 50-day MA (downtrend)")

    # RSI: oversold is a buying opportunity
    if rsi < 40:
        score += 2
        reasons.append(f"✅ RSI oversold at {rsi:.1f} — strong buy signal")
    elif rsi < 55:
        score += 1
        reasons.append(f"✅ RSI neutral at {rsi:.1f} — fair entry")
    elif rsi > 70:
        score -= 1
        reasons.append(f"⚠️ RSI overbought at {rsi:.1f} — consider waiting")
    else:
        reasons.append(f"➡️ RSI at {rsi:.1f} — neutral")

    # Price near 52-week low = good entry
    if pct_from_high < -15:
        score += 1
        reasons.append(f"✅ Price is {abs(pct_from_high):.1f}% below 52w high — potential dip")
    elif pct_from_high > -5:
        score -= 1
        reasons.append(f"⚠️ Price near 52w high ({abs(pct_from_high):.1f}% below) — elevated")

    # Determine recommendation
    if score >= 3:
        recommendation = "🟢 STRONG BUY"
    elif score >= 1:
        recommendation = "🟡 GOOD TIME TO BUY"
    elif score == 0:
        recommendation = "🟠 NEUTRAL — Dollar-cost average as planned"
    else:
        recommendation = "🔴 WAIT IF POSSIBLE — Market looks stretched"

    return {
        "current_price": current_price,
        "ma50": ma50,
        "rsi": rsi,
        "pct_from_high": pct_from_high,
        "pct_from_low": pct_from_low,
        "monthly_return": monthly_return,
        "score": score,
        "recommendation": recommendation,
        "reasons": reasons,
    }


def build_message() -> str:
    now = datetime.now().strftime("%A, %d %B %Y")
    lines = [
        f"📊 *Daily Vanguard Investment Report*",
        f"_{now}_",
        "",
        "━━━━━━━━━━━━━━━━━━━━",
    ]

    for name, info in TICKERS.items():
        data = analyze_ticker(info["ticker"])
        monthly = info["monthly_amount"]

        lines.append(f"\n*{name}*")
        lines.append(f"💰 Your monthly budget: £{monthly:,}")

        if data is None:
            lines.append("❌ Could not fetch data today. Try again later.")
            continue

        lines.append(f"📈 Price: £{data['current_price']:.2f}")
        lines.append(f"📉 1-month return: {data['monthly_return']:+.1f}%")
        lines.append(f"📊 RSI (14d): {data['rsi']:.1f}")
        lines.append(f"📍 vs 52w High: {data['pct_from_high']:.1f}%")
        lines.append("")
        lines.append(f"*{data['recommendation']}*")
        lines.append("")
        lines.append("*Signals:*")
        for r in data["reasons"]:
            lines.append(f"  {r}")
        lines.append("\n━━━━━━━━━━━━━━━━━━━━")

    lines += [
        "",
        "💡 *Reminder:* Dollar-cost averaging every month beats trying to time the market for most investors. These signals are informational, not financial advice.",
        "",
        f"_Next update tomorrow morning_ 🕗",
    ]
    return "\n".join(lines)


async def send_daily_update():
    bot = Bot(token=TELEGRAM_TOKEN)
    msg = build_message()
    await bot.send_message(chat_id=CHAT_ID, text=msg, parse_mode=ParseMode.MARKDOWN)
    logger.info("Daily update sent.")


async def main():
    logger.info("Bot started. Sending daily updates at 08:00 UK time.")
    # Send once immediately on startup so you can verify it works
    await send_daily_update()

    while True:
        now = datetime.utcnow()
        # Wait until next 08:00 UTC (approx 09:00 UK BST)
        next_run = now.replace(hour=8, minute=0, second=0, microsecond=0)
        if now >= next_run:
            next_run = next_run.replace(day=next_run.day + 1)
        wait_seconds = (next_run - now).total_seconds()
        logger.info(f"Next update in {wait_seconds/3600:.1f} hours")
        await asyncio.sleep(wait_seconds)
        await send_daily_update()


if __name__ == "__main__":
    asyncio.run(main())
