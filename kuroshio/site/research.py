"""Private, static daily research cards. All narrative is untrusted text."""

from html import escape

from kuroshio.site.focus import research_brief


def research_panel(data, zh):
    def t(a, b):
        return a if zh else b

    paper = data["mode"] == "paper"

    def money(cents):
        return f"{cents / 100:,.2f}"

    reasons = {
        "unscored": ("缺評分，待研究", "Research missing"),
        "expired": ("評分失效，待更新", "Review expired"),
        "review": ("需人工覆核", "Review needed"),
        "stop": ("已到停損區，暫停加碼", "Stop zone"),
        "band": ("已達目標或差額不足淨值 1%", "At target or below 1% band"),
        "price": ("高於試算上限", "Above ceiling"),
        "wait": ("等待進場條件", "Await entry confirmation"),
        "blocked": ("資料待更新", "Blocked"),
        "cash": ("現金不足", "Insufficient cash"),
        "cap": ("已達部位或主題限制", "Risk cap"),
        "conflict": ("持倉或工具待覆核", "Holding or vehicle review"),
        "unpriced": ("缺價格", "No price"),
        "ready": ("模擬配置" if paper else "符合試算條件", "Paper" if paper else "Eligible"),
        "locked": ("鎖定，不調整", "Locked"),
        "hold": ("續抱", "Hold"),
        "exit": ("Book 出場訊號", "Book exit signal"),
        "research_exit": ("研究建議退出", "Research exit"),
        "risk": ("按風險預算減碼", "Risk reduction"),
        "trim": ("減至目標", "Reduce to target"),
        "old_account": ("帳戶快照已逾 36 小時", "Snapshot older than 36 hours"),
        "unchecked": ("未能確認同一批持倉的出場檢查", "Exit check not current"),
        "paper_mismatch": ("快照與模擬版本不同", "Paper inputs out of sync"),
        "paper_failed": ("當日研究或行情未齊，保留上次模擬", "Last paper run retained"),
        "research_failed": ("研究來源未通過檢查", "Source check failed"),
        "old_book": ("Book 日期過舊", "Stale Book"),
        "no_cash": ("現金資料不足", "Cash unavailable"),
    }

    def label(key):
        return t(*reasons[key])

    lines = []
    put = lines.append
    items = data["items"]
    additions = [r for r in items if r["allocated"]]
    put("<section class='daily' id='review'>")
    title = t("每日研究與資金配置", "Daily research and allocation")
    put(f"<h2>{title}</h2>")
    tag = t("獨立模擬", "Paper only") if paper else t("建議試算", "Advisory")
    put(f"<p>{escape(data['day'])} · {tag} · {escape(data['currency'])} · {t('未送單', 'No orders')}</p>")
    if data["warnings"]:
        warnings = " · ".join(label(reason) for reason in data["warnings"])
        put(f"<p class='dr-warning'>{warnings}。{t('暫停新增配置。', 'Additions on hold.')}</p>")
    if data.get("check") in ("snapshot", "independent"):
        put(
            "<p>"
            + t(
                "出場檢查採用同一快照的獨立覆核，正式流程當次跳過。",
                "Using the matching snapshot review. Scheduled check skipped.",
            )
            + "</p>"
        )
    if data.get("alerts"):
        put("<details><summary>" + t("風險及監控缺口", "Risk and monitoring gaps") + "</summary>")
        for line in data["alerts"]:
            put(f"<p>{escape(line)}</p>")
        put("</details>")
    if data.get("quotes_at"):
        put(f"<p>{t('報價截至', 'Quote snapshot')} {escape(data['quotes_at'])}</p>")
    elif not paper:
        put(
            "<p>"
            + t("採 Book 收盤參考價與持倉快照，未取即時委託簿。", "Book closes and portfolio marks only.")
            + "</p>"
        )
    put("<div class='dr-box'>")
    count = (
        t(f"本輪配置 {len(additions)} 檔", f"{len(additions)} allocations")
        if additions else t("暫不新增部位", "No additions")
    )
    put(f"<div class='as-heading'>{t('資金試算', 'Cash estimate')}<small>{count}</small></div>")
    put("<dl>")
    for key, value in [
        (t("模擬起始資金" if paper else "快照現金", "Budget"), data["budget_cents"]),
        (t("試算占用", "Reserved"), data["budget_cents"] - data["remaining_cents"]),
        (t("剩餘現金", "Remaining"), data["remaining_cents"]),
    ]:
        put(f"<dt>{key}</dt><dd>{money(value)}</dd>")
    put("</dl>")
    if paper:
        put(
            "<p>"
            + t(
                "按現股淨值獨立試算。帳戶實股和期貨只供比對。",
                "Independent cash simulation. Actual holdings and futures are comparison only.",
            )
            + "</p>"
        )
    else:
        put(
            "<p>"
            + t(
                "未把預期賣出款算入現金。股數不含稅費、滑價與交割限制。",
                "No assumed sale proceeds. Excludes fees, slippage and settlement.",
            )
            + "</p>"
        )
    put("</div>")
    if data["positions"]:
        put("<h3>" + t("持倉覆核 · 現有 → 建議保留", "Holdings · current → proposed") + "</h3>")
        for row in data["positions"]:
            put(
                f"<details><summary><b>{escape(row['symbol'])}</b>　"
                f"{row['held']:,} → {row['retain']:,}　{label(row['kind'])}</summary>"
            )
            if row["note"]:
                put(f"<p>{escape(row['note'])}</p>")
                put(
                    f"<p>{t('研究日期', 'Reviewed')} {escape(row['date'])} · "
                    f"{t('有效至', 'Through')} {escape(row['until'])}</p>"
                )
            if row["kind"] == "risk":
                put(
                    "<p>"
                    + t("以原持有成本至失效價估計單檔風險。失效價 ", "Risk from cost to invalidation ")
                    + escape(str(row["stop"]))
                    + "</p>"
                )
            elif not row["note"]:
                put("<p>" + t("依本次 Book 及持倉檢查。", "Based on Book and holding checks.") + "</p>")
            put("</details>")
    put("<h3>" + t("研究優先順序", "Research priority") + "</h3>")
    put(
        "<p>"
        + t(
            "分數用來排資金順序，通過進場與風險條件才分配。點選查看論點及股數。",
            "Scores rank capital. Expand for evidence and constraints.",
        )
        + "</p>"
    )
    if items:
        put(
            "<div class='as-grid as-head' aria-hidden='true'>"
            f"<div>{t('標的', 'Symbol')}</div><div>{t('分數', 'Score')}</div>"
            f"<div>{t('配置股數', 'Shares')}</div></div>"
        )
    for row in items:
        score = "—" if row["score"] is None else f"{row['score']:.2f}"
        symbol, name = escape(row["symbol"]), escape(row["name"])
        qty = f"{row['allocated']:+,}" if row["allocated"] else "0"
        status = label(row["reason"])
        desc = f"{symbol} {name}, {t('分數', 'Score')} {score}, {t('配置股數', 'Shares')} {qty}, {status}"
        put(
            f"<details class='as-item'><summary class='as-grid as-row' aria-label='{desc}'>"
            f"<span class='as-id'>{symbol}<small>{name}</small></span>"
            f"<span class='as-num'>{score}</span><span class='as-qty'>{qty}<small>{status}</small></span>"
            "</summary>"
        )
        put(research_brief(row, zh))
        if row["thesis"]:
            pts = " / ".join(str(x) for x in row["thesis"])
            put(f"<p>{t('需求／獲利品質／能見度', 'Demand / earnings / visibility')}　{escape(pts)}</p>")
        for text in (row["note"], row["counter"], row["trigger"]):
            if text:
                put(f"<p>{escape(text)}</p>")
        if row["date"]:
            put(
                f"<p>{t('研究日期', 'Reviewed')} {escape(row['date'])} · "
                f"{t('有效至', 'Through')} {escape(row['until'])}</p>"
            )
        screen = "—" if row["screen"] is None else f"{row['screen']:.2%}"
        put(
            f"<p>{escape(row['rating'])} · {escape(row['rating_date'] or '—')} · "
            f"{t('篩選', 'Screen')} {screen}</p>"
        )
        if row["close"]:
            put(
                f"<p>{t('收盤參考', 'Close')} {row['close']:,.2f}　"
                f"{t('試算上限', 'Ceiling')} {money(row['cap_cents'])}</p>"
            )
        if row["ask"]:
            put(f"<p>{t('賣價', 'Ask')} {row['ask']:,.2f}</p>")
        put(
            f"<p>{t('目標缺口', 'Gap')} {row['requested']:,} · "
            f"{t('僅按分數', 'Score only')} {row['theoretical']:,} · "
            f"{t('本輪配置', 'Allocated')} {row['allocated']:,}</p>"
        )
        put("</div></details></div></details>")
    put("<details><summary>" + t("計分方式與限制", "Scoring and limits") + "</summary>")
    put(
        "<p>"
        + t(
            "論點 60%（三項各 0–4），評級 25%，篩選百分位 15%。同分按需求金額比例分配，整股取整。"
            "僅按分數欄未套用進場與風險條件。缺少或過期的研究不分配。",
            "60% thesis (three 0–4 scores), 25% rating, 15% screen. Ties are pro rata. "
            "Score-only ignores entry and risk gates. Missing or stale reviews are excluded.",
        )
        + "</p>"
    )
    if paper:
        put(
            "<p>"
            + t(
                "Watch 是模擬名單，評級及缺少的篩選百分位各按中性 50 分，並非正式投資評級。",
                "Watch and missing screen use a neutral 50 for paper only.",
            )
            + "</p>"
        )
    else:
        put(
            "<p>"
            + t(
                "美股買價上限為參考價加 2%。未達淨值 1% 的新增差額略過。下方原始 Book 差額未套用本次限制。",
                "US ceiling is close +2%. Additions below 1% of NAV are skipped. "
                "Raw Book gaps below are unfiltered.",
            )
            + "</p>"
        )
    put("</details></section>")
    return "".join(lines)
