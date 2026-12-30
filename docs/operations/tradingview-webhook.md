# TradingView alerts: the 5-minute macro bars (ADR 0010)

Eight alerts in your TradingView account send one bar each at every 5-minute close: US 2, 5 and 10-year yields, VIX, the DXY, the Nasdaq 100 futures (NQ1!), and the volume of the two largest spot BTC ETFs, IBIT (BlackRock) and FBTC (Fidelity). A Cloudflare tunnel gives the receiver on this machine an HTTPS address. Your setup takes about 20 minutes; the steps that hold secrets are yours alone.

## 1. The shared token (secret: yours only)

Make a random token of at least 32 characters, for example in a terminal:

    python3 -c "import secrets; print(secrets.token_urlsafe(32))"

Put it in `.env` as `ADL_TV_WEBHOOK_TOKEN=<token>`. Keep it out of the chat and out of the repository.

## 2. The Cloudflare tunnel (secret: yours only)

1. In the Cloudflare dashboard go to Zero Trust › Networks › Tunnels and create a tunnel of type **cloudflared**, for example named `adl-tv`.
2. Copy its token into `.env` as `ADL_CLOUDFLARE_TUNNEL_TOKEN=<token>`. Skip the install step Cloudflare shows: the stack runs cloudflared.
3. Add a public hostname, for example `adl-tv.<your domain>`:
   - **path:** `^/tv$`;
   - **service:** `HTTP`, `tvhook:8010`.

   Add no other route.
4. Ask the PM to run `scripts/deploy.sh start-tvhook`, or run it yourself. `scripts/deploy.sh status` then shows `tvhook` healthy.

You have no domain on Cloudflare? Say so: Tailscale Funnel or ngrok work too (ADR 0010).

## 3. The Pine script (once)

TradingView requires two-factor authentication for webhooks. In the Pine editor, create this indicator and save it as **ADL 5m bar webhook**:

```pine
//@version=6
indicator("ADL 5m bar webhook", overlay = true)
token = input.string("", "ADL token (from .env)")
num(x) => str.tostring(x, "#.######")
vol = na(volume) ? "null" : str.tostring(volume, "#")
if barstate.isconfirmed and timeframe.period == "5"
    msg = '{"token":"' + token + '","symbol":"' + syminfo.prefix + ":" + syminfo.ticker + '","interval":"' + timeframe.period + '","t":' + str.tostring(time) + ',"o":' + num(open) + ',"h":' + num(high) + ',"l":' + num(low) + ',"c":' + num(close) + ',"v":' + vol + '}'
    alert(msg, alert.freq_once_per_bar_close)
```

## 4. The eight alerts

For each of `TVC:US02Y`, `TVC:US05Y`, `TVC:US10Y`, `TVC:VIX`, `TVC:DXY`, `CME_MINI:NQ1!`, `NASDAQ:IBIT` and `FBTC` (Cboe):

1. Open a chart of the symbol at **5 minutes** and add the indicator. In its settings, paste the token.
2. Create an alert:
   - **Condition:** ADL 5m bar webhook, "Any alert() function call";
   - **Expiration:** open-ended;
   - **Notifications:** Webhook URL `https://adl-tv.<your domain>/tv`, and nothing else checked.
3. Check: within 5 minutes during market hours, `scripts/deploy.sh logs tvhook` shows `bar stored: US10Y …`.

For IBIT and FBTC, keep the chart on the **regular session** (not extended hours): the bars are then the 11:30–18:00 BRT session. Eight alerts fit every paid plan's alert limit. Without a CME real-time data subscription, TradingView sends NQ1! as `CME_MINI_DL:NQ1!`, 10 minutes late; it is accepted and stored as NQ1.

The yields, the DXY and NQ1! trade almost 24 hours on weekdays. VIX, IBIT and FBTC trade in US hours. Outside them TradingView sends nothing, and the pane shows the market as closed.

**On the monitor** (#350, the macro panes under the 5 min chart): nothing to switch on. A pane reads `tv/<SYMBOL>/` at each poll (once a minute), so its bars appear by themselves once its alert sends the first one. Until then the yields and ETF panes say "waiting for TradingView alerts", VIX shows UVXY labelled "UVXY (VIX proxy)", and DXY shows the synthetic DXY labelled "synthetic". Once alerts arrive, the real DXY and VIX replace their fallbacks while they are fresh; after 15 minutes without a bar in open hours, the pane goes back to the fallback.

## When something is wrong

| You see | Why | What to do |
|---|---|---|
| `alert refused: bad token` | The token in the indicator and in `.env` differ | Paste the same token in both; restart with `start-tvhook` |
| `symbol not accepted` | Not one of the symbols above, or another exchange prefix | Use the symbols above |
| `interval '1', not 5 minutes` | The chart was not at 5 minutes when the alert was made | Recreate the alert on a 5-minute chart |
| Nothing in the logs | The tunnel or the alert is down | Check `status` and the alert's log in TradingView |

**To rotate the token** (if it leaks): put a new one in `.env`, restart with `scripts/deploy.sh start-tvhook`, and paste the new token in each of the 8 alerts' indicators.
