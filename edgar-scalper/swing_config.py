"""
EDGAR BOUNCE · config  (long-only Bollinger-bounce trading on a separate IBKR account)

.env on the OREN Mac:
  POLYGON_API_KEY        Massive/Polygon key (daily bars for signals)
  IBKR_ACCOUNT           the NEW Edgar account id, e.g. U1234567  (safety check: must match the gateway login)
  IBKR_HOST              default 127.0.0.1
  IBKR_PORT              IB Gateway live = 4001 (paper = 4002)
  IBKR_CLIENT_ID         default 17
  EDGAR_LIVE             "true" to send real orders; anything else = dry run (logs what it WOULD do)
  EDGAR_BUDGET_EUR       optional hard cap on capital Edgar may use (default: whole Edgar account)
  EDGAR_MAX_OPEN         max positions at once (default 5; use 3 for accounts under ~$2,000)
  EDGAR_UNIVERSE         30 (default) = the original 30 stocks · 70 = TURBO list (30 + 40 more large US stocks)
  EDGAR_BB_K             Bollinger band width for the entry (default 2.0 · TURBO = 1.75 → more setups)
                         TURBO (edgar_turbo_lab.py, 14 years): 70 stocks · 3 slots · 1.75σ → ~2× the trades of the default.
  EDGAR_SECOND_RSI       second entry rule that only fills slots the main rule leaves empty: uptrend AND RSI(2) below this
                         value (5 = winner of edgar_combo_lab.py: about +5 points a year in every set-up). Not set → off.
  EDGAR_STOP_PCT         disaster stop as a fixed distance below the signal close, e.g. 0.25 = −25 % (edgar_stop_park_lab.py:
                         wide stops cost ~nothing, the old 3×ATR stop cost ~3 points a year). Not set → 3×ATR as before.

  EDGAR_STRATEGY         bounce (default) · momentum = buy the strongest tech/niche stocks instead (momentum_strategy.py,
                         tested in edgar_momentum_lab.py). Positions bought under the other strategy are still sold by its rules.
  EDGAR_MOM_MODE         breakout (default) | rotation
  EDGAR_MOM_HIGH         breakout: new closing high of the last N days (20 | 50 | 100, default 100)
  EDGAR_MOM_TREND        slow (default): close > MA50 > MA200 · fast: close > MA20 > MA50 (RODEO, edgar_rodeo_lab.py)
  EDGAR_MOM_RANK         126 (default) = strongest 6-month return first · 63 = strongest 3-month return first (RODEO)
  EDGAR_FLOOR_USD        hard floor: no new buys at all while Edgar's capital is below this many dollars (0 = off)
  EDGAR_MOM_EXIT         breakout: ma20 | ma50 (default) | trail
  EDGAR_MOM_TRAIL        breakout with EXIT=trail: sell this far below the highest close since entry (default 0.25)
  EDGAR_MOM_KEEP         rotation: keep a stock while it is in the top MAX_OPEN × KEEP (default 3)
  EDGAR_MOM_FILTER       true → no new buys while QQQ is under its 200-day average (default false)
  EDGAR_MOM_STOP         emergency stop below the signal close (default 0.20)
  EDGAR_DD_HALT          stop opening trades when capital is this far below its high (default 0.20; momentum swings wider)
"""
from __future__ import annotations
import os
from dotenv import load_dotenv

load_dotenv()


POLYGON_KEY  = os.getenv("POLYGON_API_KEY") or os.getenv("MASSIVE_API_KEY") or ""
IBKR_ACCOUNT = os.getenv("IBKR_ACCOUNT", "").strip()
IBKR_HOST    = os.getenv("IBKR_HOST", "127.0.0.1")
IBKR_PORT    = int(os.getenv("IBKR_PORT", "4001"))
IBKR_CLIENT  = int(os.getenv("IBKR_CLIENT_ID", "17"))
LIVE         = os.getenv("EDGAR_LIVE", "false").lower() == "true"
BUDGET_EUR   = float(os.getenv("EDGAR_BUDGET_EUR", "0") or 0)

# ─── universe: liquid US stocks (whitelist — Edgar trades NOTHING else) ───
# EU retail clients cannot buy US-domiciled ETFs at IBKR (PRIIPs/KID rule) → single stocks.
# Same 30 names the strategy was stress-tested on (bounce_stress.py).
UNIVERSE_30 = [
    "NEM", "AEM", "WPM", "FCX", "XOM", "CCJ",
    "NVDA", "AMD", "AVGO", "TSM", "MSFT", "AMZN", "META", "GOOGL",
    "AAPL", "NFLX", "ORCL", "PLTR", "UBER", "SHOP", "CRWD", "ANET", "MU", "LRCX", "VRT",
    "CAT", "GE", "JPM", "LLY", "COST",
]
# TURBO: + 40 more large US stocks, deliberately incl. laggards (same list as the 14-year labs)
UNIVERSE_70 = sorted(set(UNIVERSE_30 + [
    "INTC", "BA", "PFE", "NKE", "DIS", "PYPL", "MMM", "VZ", "T", "F", "GM", "KHC", "CVS", "WBD", "BAC", "C", "WFC",
    "KO", "PEP", "MCD", "SBUX", "TGT", "WMT", "HD", "LOW", "UNH", "JNJ", "MRK", "ABBV", "CSCO", "IBM", "QCOM",
    "TXN", "ADBE", "CRM", "BABA", "SNAP", "ZM", "ROKU", "ETSY",
]))
# MOMENTUM: tech, AI, chips, software, EV, space, quantum, crypto, biotech — the list edgar_momentum_lab.py was run on
UNIVERSE_TECH = sorted(set((
    "NVDA AMD AVGO TSM ASML MU LRCX AMAT KLAC QCOM INTC TXN MRVL ON NXPI ADI MCHP SMCI ARM MPWR ENTG TER WOLF SWKS QRVO LSCC ALAB CRDO "
    "MSFT ORCL CRM ADBE NOW SNOW DDOG NET CRWD ZS PANW FTNT OKTA MDB TEAM WDAY HUBS TWLO DOCU ZM U PATH AI PLTR APP TTD SHOP "
    "PYPL AFRM UPST SOFI HOOD COIN MSTR MARA RIOT "
    "META GOOGL AMZN NFLX UBER ABNB DASH PINS SNAP ROKU SPOT RBLX ETSY EBAY LYFT BABA PDD JD SE MELI BIDU "
    "AAPL DELL HPE ANET VRT CSCO IBM PSTG NTAP WDC STX "
    "TSLA RIVN LCID NIO XPEV LI ENPH SEDG FSLR PLUG RUN CHPT QS "
    "RKLB ASTS LUNR IONQ RGTI QBTS SOUN BBAI JOBY ACHR OKLO SMR CCJ "
    "MRNA BNTX CRSP NTLA BEAM TDOC ILMN ISRG DXCM HIMS "
    "PTON FSLY BYND CVNA W OPEN DKNG CHWY").split()))

STRATEGY = "momentum" if os.getenv("EDGAR_STRATEGY", "bounce").strip().lower() == "momentum" else "bounce"
MOM_MODE   = "rotation" if os.getenv("EDGAR_MOM_MODE", "breakout").strip().lower() == "rotation" else "breakout"
MOM_HIGH   = {"20": 20, "50": 50}.get(os.getenv("EDGAR_MOM_HIGH", "100").strip(), 100)
MOM_TREND  = "fast" if os.getenv("EDGAR_MOM_TREND", "slow").strip().lower() == "fast" else "slow"
MOM_RANK   = 63 if os.getenv("EDGAR_MOM_RANK", "126").strip() == "63" else 126
FLOOR_USD  = max(0.0, float(os.getenv("EDGAR_FLOOR_USD", "0") or 0))
MOM_EXIT   = (os.getenv("EDGAR_MOM_EXIT", "ma50").strip().lower() or "ma50")
MOM_EXIT   = MOM_EXIT if MOM_EXIT in ("ma20", "ma50", "trail") else "ma50"
MOM_TRAIL  = float(os.getenv("EDGAR_MOM_TRAIL", "0.25") or 0.25) if MOM_EXIT == "trail" else 0.0
MOM_KEEP   = max(1, int(os.getenv("EDGAR_MOM_KEEP", "3") or 3))
MOM_FILTER = os.getenv("EDGAR_MOM_FILTER", "false").lower() == "true"
MOM_STOP   = min(0.5, max(0.05, float(os.getenv("EDGAR_MOM_STOP", "0.20") or 0.20)))
MOM_GAP_MAX = 0.05             # limit-on-open: skip if a momentum stock opens > 5 % above the signal close

MANAGED = sorted(set(UNIVERSE_70 + UNIVERSE_TECH))   # every stock Edgar may ever hold → open positions are still managed after switching lists
UNIVERSE = UNIVERSE_TECH if STRATEGY == "momentum" else (UNIVERSE_70 if os.getenv("EDGAR_UNIVERSE", "30").strip() == "70" else UNIVERSE_30)
MARKET   = "SPY"   # only for the dashboard / reference (the bounce strategy tested best WITHOUT a market filter)

# ─── strategy: Bollinger bounce in uptrend (see bounce_strategy.py) ───
BB_N           = 20
BB_K           = float(os.getenv("EDGAR_BB_K", "2.0") or 2.0)   # lower band = MA20 − BB_K·σ (2.0 default, 1.75 = TURBO)
EXIT_MA        = 10        # sell when close > MA10
MAX_HOLD       = 12        # …or after 12 trading days
STOP_ATR       = 3.0       # disaster stop (GTC at IBKR) = signal close − 3×ATR  (used when STOP_PCT is 0)
SECOND_RSI     = float(os.getenv("EDGAR_SECOND_RSI", "0") or 0)   # e.g. 5 → also buy short dips (RSI2 < 5 in an uptrend) when slots are free
STOP_PCT       = float(os.getenv("EDGAR_STOP_PCT", "0") or 0)   # e.g. 0.25 → stop 25 % below the signal close
ENTRY_GAP_MAX  = 0.03      # limit-on-open: skip if the stock opens > 3% above the signal close

VERSION = ("momentum-1.0-" + (f"rotation-keep{MOM_KEEP}" if MOM_MODE == "rotation" else f"breakout{MOM_HIGH}-{MOM_EXIT}" + (f"{MOM_TRAIL * 100:.0f}" if MOM_EXIT == "trail" else "") + ("-fast" if MOM_TREND == "fast" else "") + ("-r63" if MOM_RANK == 63 else "")) + ("-filter" if MOM_FILTER else "")) if STRATEGY == "momentum" \
    else "bounce-1.2" + ("-turbo" if (len(UNIVERSE) > 30 or BB_K < 2.0) else "") + ("-rsi" if SECOND_RSI > 0 else "")

# ─── risk (hard limits) ───
MAX_OPEN         = int(os.getenv("EDGAR_MAX_OPEN", "5"))   # equal slots: each position ≈ 1/MAX_OPEN of Edgar capital (small account → 3)
MAX_NEW_PER_DAY  = 5
MAX_DRAWDOWN_HALT = min(0.9, max(0.05, float(os.getenv("EDGAR_DD_HALT", "0.20") or 0.20)))   # Edgar stops opening trades if his capital is this far below its high-water mark

# legacy (old swing strategy / swing_backtest.py)
MA_FAST, MA_MID, MA_SLOW = 20, 50, 200
ATR_N, BREAKOUT_LOOKBACK, TARGET_R, TRAIL_ATR, ENTRY_SLIPPAGE = 14, 20, 2.0, 0.5, 0.004
RISK_PER_TRADE, MAX_POSITION_PCT, MAX_DAILY_LOSS = 0.01, 0.35, 0.04

# ─── schedule (New York time) ───
RUN_AFTER_ET   = (16, 20)   # daily cycle after US close
RUN_BEFORE_ET  = (19, 30)
LOOP_MINUTES   = 15
ORDER_REF      = "EDGAR"
