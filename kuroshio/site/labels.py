"""Every user-visible string `kuroshio book` and `kuroshio site` print, keyed by language.

`labels(lang)` is the only accessor: it falls back to English for an unknown language and
for a key a translation forgot, so a half-translated table can never render a blank cell.
Values with `{}` placeholders are `str.format` templates — the placeholder names are part
of the contract, so a translation must keep them (tests/test_site.py checks both).
"""

from __future__ import annotations

LABELS: dict[str, dict[str, str]] = {
    "en": {
        "install": "Install",
        "install_title": "Install Kuroshio",
        "install_android": "Open the Chrome menu and choose Install app or Add to Home screen.",
        "install_ios": "Tap Share, then Add to Home Screen. Turn on Open as Web App and tap Add.",
        "install_network": "Open the link in a browser outside chat. Account data requires a connection.",
        "install_close": "Close",
        "mask": "Hide balance",
        "market_us": "US",
        "market_tw": "Taiwan",
        "book_targets": "Book holdings",
        "account_nav": "Account net value",
        "nav_note": "Change in account value includes deposits and withdrawals.",
        "index_note": "Price returns on Book selections, rebased to 100. Excludes cash and locked positions.",
        "strategy_index": "Book strategy index",
        "sizing_nav": "Book sizing NAV",
        "nav_empty": "The curve needs at least two dated observations.",
        "week": "1W", "month": "1M", "quarter": "3M", "ytd": "YTD", "all_time": "All",
        "inspect_date": "Explore the curve by date",
        "sort_by": "Sort by",
        "search_symbol": "Find ticker",
        "no_match": "No matching rows.",
        "read_report": "Full report",
        "risk": "Risk",
        "summary": "Summary",
        "next_name": "Next",
        "back_list": "Back to results",
        "details": "All columns",
        "compact": "Summary columns",
        "track_empty": "The chart needs at least two trading days.",
        # --- shared ---
        "html_lang": "en",
        "lang_switch": "中文",  # the header toggle names the language it switches TO
        "disclaimer": (
            "Mechanical output, not investment advice. Kuroshio proposes; it never places an order. "
            "Whether to trade any of this is your decision."
        ),
        "none": "(none)",
        "na": "n/a",
        "all": "all",
        "generated": "generated {when}",
        # --- book.md ---
        "book_title": "Kuroshio book — screen as of {asof}",
        "rules_head": "Build rules",
        "rule_core": (
            "Core: up to {core_n} names down the screen ranking, theme = industry, "
            "at most {per_theme} per theme."
        ),
        "rule_veto": (
            "Agent veto: the newest rating within {ttl} days of the screen date. Sell / Underweight "
            "and unrated names are dropped, and a rating dies at the first earnings print after it."
        ),
        "rule_weight": (
            "Weight = min({base:.0%} base, caps.position_pct, percent-risk = {risk:.0%} of NAV "
            "divided by the entry-to-stop distance), times the PM size multiplier."
        ),
        "rule_attack": (
            "Attack budget {budget:.0%}: a theme-cap overflow name enters only at or above "
            "{floor}; it uses twice base and twice the risk budget, capped by the IPS position limit, "
            "PM size multiplier, and remaining attack/theme budgets. "
            "The highest-ranked core names at or above the same {floor} floor are raised "
            "to twice their own weight, at most {double:.0%} (so at most twice the per-position "
            "risk budget); unused budget stays in cash. Yesterday's attack names keep their slot "
            "while they qualify and rank inside twice the slot count. Concentration, not leverage."
        ),
        "rule_cash": "Cash: whatever is left.",
        "holdings_head": "Holdings",
        "sleeve": "Sleeve",
        "core": "core",
        "attack": "attack",
        "locked": "locked",
        "locked_not_resized": "locked, not resized",
        "owner": "owner",
        "rank": "#",
        "ticker": "Ticker",
        "industry": "Industry",
        "sector": "Sector",
        "rating": "Rating",
        "weight": "Weight",
        "cap": "Binding cap",
        "entry": "Entry",
        "stop": "Stop",
        "stop_dist": "Stop distance",
        "target": "Target",
        "rr": "R:R",
        "mom": "12-1",
        "vol": "1y vol",
        "vs_ma50": "vs MA50",
        "sleeve_totals": "Core {core:.1%} · attack {attack:.1%} · locked {locked:.1%} · cash {cash:.1%}",
        "concentration_head": "Concentration",
        "book_vol_head": "Book volatility",
        "book_vol_line": (
            "Realized volatility of the held names over the last {window} sessions: "
            "{vol:.0f}% annualized."
        ),
        "proposals_head": "Proposals",
        "no_proposals": "No proposals — portfolio is within policy.",
        "skipped_head": "Vetoed, unrated, and below the cut",
        "risks_head": "What this book is really risking",
        "risk_factor": (
            "These are not {n} independent bets — they are one momentum factor. The per-theme cap "
            "limits a single industry; the sector table is the exposure that actually matters."
        ),
        "risk_stops": (
            "Stops and targets come from the research ratings and have no hit-rate record yet; the "
            "percent-risk cap sizes on them anyway. The ledger is what will settle that."
        ),
        "risk_entry": "Entry prices are the {asof} close — real fills will differ.",
        # --- alloc.md / alloc page ---
        "reduction_title": "Reduction ticket for a cash withdrawal",
        "reduction_lede": (
            "Withdraw **{withdraw:,.0f}** against cash **{cash:,.0f}**. Pro-rata over non-locked, "
            "non-option longs, whole shares rounded up, at the positions file's value per share. "
            "Output only: no orders are placed."
        ),
        "reduction_none": "No sale is needed: the cash on hand covers the withdraw.",
        "reduction_need": "Cash to raise **{need:,.0f}** = {frac:.2%} of every sellable position.",
        "reduction_usd": "approx_usd",
        "reduction_total": "Total approx **{total:,.0f}** (needed {need:,.0f}).",
        "alloc_title": "Book allocation on NAV — screen {asof}",
        "portfolio_head": "Target positions",
        "alloc_lede": (
            "NAV **{nav:,.0f}** from the positions file you passed. Shares = floor(NAV x weight / "
            "the {asof} close). Mechanical output, not investment advice."
        ),
        "nav": "NAV",
        "cash": "Cash",
        "cash_now": "Cash (now)",
        "cash_after": "Cash after buying",
        "invested": "Book invested",
        "target_usd": "Target",
        "close": "Close",
        "shares": "Shares",
        "actual_usd": "Actual",
        "held_usd": "Held now",
        "delta_usd": "Difference",
        "locked_head": "Locked positions",
        "locked_lede": (
            "Positions you told the book not to touch; still counted in exposure and concentration."
        ),
        "symbol": "Symbol",
        "asset_type": "Type",
        "market_value": "Market value",
        "avg_cost": "Avg cost",
        "theme": "Theme",
        "qty": "Qty",
        "disposals_head": "Held but not in the book",
        "disposals_lede": "What a full reset to the book would sell, {total:,.0f} in total.",
        "queue_head": "Research queue",
        "unmapped_attack_head": "Attack names without a 2x ETF mapping",
        "unrated_head": "Unrated in the screened top names",
        "nominated_head": "Nominated by an event chain (needs a rating before entry)",
        "review_head": ("Due for a re-rating (older than {days} days, "
                        "earnings within {warn} days, or macro events)"),
        # --- site ---
        "nav_page_title": "Allocation",
        "book_page_title": "Overview",
        "reports_page_title": "Research reports",
        "methodology_page_title": "Methodology",
        "methodology_toc": "Contents",
        "track_page_title": "Track record",
        "track_book": "Book, cumulative",
        "track_core": "Core sleeve",
        "track_attack": "Attack sleeve",
        "track_bench": "Benchmark {bench}",
        "track_^SOX": "Philadelphia Semiconductor (SOX)",
        "track_^IXIC": "Nasdaq Composite (IXIC)",
        "track_hit": "{sleeve} hit rate · {n} positions · avg {avg}",
        "track_chart": "Cumulative raw return",
        "track_chart_lede": "Held from each book's close until the next book replaces it.",
        "track_eps_head": "Every recommended position",
        "track_eps_lede": (
            "Entered at the close of the first book that carried the name, exited at the close "
            "of the first book that dropped it; still-held names are marked to the latest close."
        ),
        "track_sleeve": "Sleeve",
        "track_entry_date": "In since",
        "track_entry": "Entry",
        "track_exit_date": "Out",
        "track_exit": "Exit / last",
        "track_books": "Books",
        "track_ret": "Return",
        "track_open": "held",
        "track_rules_head": "How the attack sleeve works",
        "track_rules_lede": (
            "Overflow names use twice base and twice the risk budget, subject to position, PM size, "
            "and remaining attack/theme limits, plus the top core names "
            "the leftover budget doubles. Both require the minimum rating; unused budget stays in cash. "
            "Rebuilt every day, but yesterday's attack names keep "
            "their slot while they still qualify and rank inside the buffer."
        ),
        "track_rule_slots": "Overflow slots",
        "track_rule_budget": "Attack budget",
        "track_rule_floor": "Minimum rating (overflow and core top-ups)",
        "track_rule_double": "Top-up weight (core names meeting the floor)",
        "track_rule_double_v": "2x its own weight, at most {cap:.0f}%",
        "track_rule_risk": "Risk per attack name",
        "track_rule_risk_v": "at most {risk:g}% of NAV",
        "track_rule_buffer": "Slot kept while ranked inside",
        "track_rule_buffer_v": "{mult} x the slot count",
        "track_rule_hold": "Holding period",
        "track_rule_hold_v": (
            "none — kept while qualifying inside the buffer; a broken stop, a rating below the floor "
            "or void, or a full theme budget removes it the same day"
        ),
        "report_lede": "Full research report.",
        "book_names": "Book names",
        "gross": "Gross exposure",
        "gross_capital": "Gross capital",
        "exposure": "Exposure",
        "rule_leverage": (
            "Mapped attack rows buy 2x ETFs at unchanged capital weight. Exposure and loss-at-stop "
            "are about twice what the caps charge; daily resets drift from 2x over multi-day holds. "
            "Stops and targets remain underlying prices."
        ),
        "alloc_vehicle_note": (
            "Buy the tagged ETF. Shares use its book-date close; n/a means no ETF quote. "
            "For unquoted ETFs, actual USD, delta and cash-after reserve target capital "
            "before share rounding."
        ),
        "locked_weight": "Locked",
        "book_vol_stat": "Book volatility",
        "sort_hint": "screen {asof} · entry = the {asof} close · click a column to sort",
        "ips_head": "IPS · {name}",
        "position_cap": "position cap",
        "hard_cap": "hard cap / name",
        "theme_budget": "theme budget",
        "theme_cap": "theme cap · {theme}",
        "risk_budget": "risk budget / name",
        "forced_decision": "forced decision",
        "turnover_hurdle": "turnover hurdle",
        "verdict_floor": "verdict floor",
        "max_swaps": "max swaps / week",
        "step_holdings": "Step 1 · Holdings",
        "step_policy": "Step 2 · Policy",
        "step_vetoes": "Step 3 · Vetoes",
        "policy_head": "Concentration and IPS",
        "policy_lede": (
            "Theme budgets and the per-name cap come from your IPS; the cards are what propose "
            "says about this book."
        ),
        "holdings_lede": (
            "Core names walk the screen ranking under the per-theme cap; attack names are the "
            "overflow leaders; locked names are yours."
        ),
        "skipped_lede": "Screened names that did not make the book.",
        "filter_veto": "vetoed",
        "filter_unrated": "unrated",
        "filter_cut": "below the cut",
        "date": "Date",
        "in_book": "In book",
        "last_close": "last close",
        "next_earnings": "next earnings",
        "other_dates": "Other dates",
        "stale_report": "On {date} the rating was updated to {rating}; this report is an older version.",
        "reports_count": "{reports} report(s) · {names} name(s)",
        "no_report": "(no report)",
        # --- report page (the tabbed per-report layout) ---
        "synthesis": "Synthesis",
        "committee_rating": "Committee rating",
        "executive_thesis": "Executive thesis",
        "no_summary": "This report carries no executive summary.",
        "coverage": "Coverage",
        "included": "included",
        "not_included": "not included",
        "final_posture": "Final posture",
        "reference_close": "Reference close",
        "rr_from_close": "R:R from close",
        "sizing_dates": "Sizing & dates",
        "rating_date": "rating date",
        "analyst_lenses": "Analyst lenses",
        "lenses_lede": "One card per analyst file, split into blocks at each section heading.",
        "lens": "Lens",
        "research_desk": "Research desk",
        "bull_vs_bear": "Bull vs bear",
        "risk_committee": "Risk committee",
        "risk_postures": "Risk postures",
        "decision_trail": "Decision trail",
        "decision_lede": "Research plan, then the trader, then the final call.",
        "stage": "Stage",
        "research_plan": "Research plan",
        "trader_decision": "Trader decision",
        "final_decision": "Final decision",
        "tab_overview": "Overview",
        "tab_research": "Research",
        "tab_debates": "Debates",
        "tab_decision": "Decision",
        "tab_raw": "Raw report",
        "empty_head": "Nothing to show here",
        "empty_lede": "This report tree carries no file for this tab — only the raw report.",
        "role_market": "Market",
        "role_sentiment": "Sentiment",
        "role_news": "News",
        "role_fundamentals": "Fundamentals",
        "role_bull": "Bull",
        "role_bear": "Bear",
        "role_manager": "Research manager",
        "role_trader": "Trader",
        "role_aggressive": "Aggressive",
        "role_neutral": "Neutral",
        "role_conservative": "Conservative",
        "role_decision": "Portfolio manager",
    },
    "zh": {
        "install": "安裝 App",
        "install_title": "安裝 Kuroshio",
        "install_android": "點右上角 ⋮，選「安裝應用程式」或「加到主畫面」，再點「安裝」。",
        "install_ios": "點「分享」→「加入主畫面」，開啟「打開為網頁 App」，再點「加入」。",
        "install_network": "請用手機瀏覽器開啟，避開聊天內建瀏覽器。查看帳戶資料時需要連線。",
        "install_close": "關閉",
        "mask": "隱藏淨值",
        "market_us": "美股",
        "market_tw": "台股",
        "book_targets": "Book 目標持倉",
        "account_nav": "投資組合淨值",
        "nav_note": "淨值變動包含入金與出金。",
        "index_note": "策略指數以 100 為基期，僅計入 Book 選股的價格報酬，排除現金與鎖定部位。",
        "strategy_index": "Book 策略指數",
        "sizing_nav": "Book 配置基準淨值",
        "nav_empty": "累積兩個日期的資料後即可查看曲線。",
        "week": "一週", "month": "一個月", "quarter": "三個月", "ytd": "今年", "all_time": "全部",
        "inspect_date": "依日期查看曲線",
        "sort_by": "排序",
        "search_symbol": "搜尋代號",
        "no_match": "沒有符合的資料。",
        "read_report": "完整報告",
        "risk": "風險",
        "summary": "摘要",
        "next_name": "下一檔",
        "back_list": "返回清單",
        "details": "全部欄位",
        "compact": "精簡欄位",
        "track_empty": "累積兩個交易日後即可查看曲線。",
        "html_lang": "zh-Hant",
        "lang_switch": "EN",
        "disclaimer": "機械輸出，不是投資建議。Kuroshio 只提案，從不下單；下不下單是你的決定。",
        "none": "（無）",
        "na": "n/a",
        "all": "全部",
        "generated": "產生於 {when}",
        "book_title": "Kuroshio book — 篩選日 {asof}",
        "rules_head": "建構規則",
        "rule_core": "核心：沿篩選排名最多 {core_n} 檔，theme = industry，每個 theme 最多 {per_theme} 檔。",
        "rule_veto": (
            "評級否決：取篩選日前 {ttl} 天內最新的一筆評級。Sell / Underweight 與未評級剔除；"
            "評級在它之後的第一次財報就失效。"
        ),
        "rule_weight": (
            "權重 = min({base:.0%} 基礎, caps.position_pct, percent-risk = {risk:.0%} NAV ÷ 進場到停損距離)，"
            "再乘 PM 的倉位係數。"
        ),
        "rule_attack": (
            "攻擊預算 {budget:.0%}：被 theme 上限擠出的名字，評級須達 {floor} 以上才能進場，"
            "以兩倍基礎權重及兩倍風險預算計算，受 IPS 單檔上限、PM 倍率及攻擊／主題剩餘預算限制。"
            "剩餘預算把同樣達 {floor} 以上、排名最高的核心名字加碼到自身權重的兩倍、最多 {double:.0%}"
            "（即單檔風險最多為風險預算的兩倍），未用預算留作現金。前一天已在攻擊倉的名字，只要仍符合條件且排名在名額數"
            "兩倍以內就保留名額。集中而非槓桿。"
        ),
        "rule_cash": "現金：剩下的。",
        "holdings_head": "持倉",
        "sleeve": "部位",
        "core": "核心",
        "attack": "攻擊",
        "locked": "鎖定",
        "locked_not_resized": "鎖定，不調整",
        "owner": "owner",
        "rank": "排名",
        "ticker": "Ticker",
        "industry": "Industry",
        "sector": "Sector",
        "rating": "評級",
        "weight": "權重",
        "cap": "綁住的 cap",
        "entry": "進場",
        "stop": "停損",
        "stop_dist": "停損距離",
        "target": "目標",
        "rr": "R:R",
        "mom": "12-1",
        "vol": "1y vol",
        "vs_ma50": "現價 vs MA50",
        "sleeve_totals": "核心 {core:.1%} · 攻擊 {attack:.1%} · 鎖定 {locked:.1%} · 現金 {cash:.1%}",
        "concentration_head": "集中度",
        "book_vol_head": "帳戶波動",
        "book_vol_line": "持股（現金不計）近 {window} 個交易日實現波動：{vol:.0f}% 年化。",
        "proposals_head": "propose 卡片",
        "no_proposals": "沒有提案 — 目前在政策範圍內。",
        "skipped_head": "被否決、未評級、額滿之後",
        "risks_head": "這個 book 的真實風險",
        "risk_factor": (
            "這不是 {n} 個獨立的部位，是一個動能因子。每個 theme 的上限只擋單一 industry，"
            "sector 集中度表才是真的曝險。"
        ),
        "risk_stops": (
            "停損與目標來自研究評級，還沒有任何命中率紀錄；percent-risk cap 仍然拿它算權重。"
            "帳本會把這件事記下來。"
        ),
        "risk_entry": "進場價是 {asof} 收盤，實際成交會不同。",
        "reduction_title": "提款減碼清單",
        "reduction_lede": (
            "提款 **{withdraw:,.0f}**，現金 **{cash:,.0f}**。對未鎖定、非選擇權的多頭部位按比例賣出，"
            "股數無條件進位，以部位檔的每股市值估算。僅輸出，不下單。"
        ),
        "reduction_none": "不需賣出：現有現金已足夠提款。",
        "reduction_need": "需籌措現金 **{need:,.0f}** = 每個可賣部位的 {frac:.2%}。",
        "reduction_usd": "約略金額",
        "reduction_total": "合計約 **{total:,.0f}**（需 {need:,.0f}）。",
        "alloc_title": "Book 在 NAV 上的分配 — 篩選日 {asof}",
        "portfolio_head": "目標部位",
        "alloc_lede": (
            "NAV **{nav:,.0f}**，來自你傳入的持倉檔。股數 = floor(NAV × 權重 ÷ {asof} 收盤)。"
            "機械輸出，不是投資建議。"
        ),
        "nav": "NAV",
        "cash": "現金",
        "cash_now": "現金（現在）",
        "cash_after": "建倉後現金",
        "invested": "book 投入",
        "target_usd": "目標金額",
        "close": "收盤",
        "shares": "股數",
        "actual_usd": "實際金額",
        "held_usd": "現持有",
        "delta_usd": "差額",
        "locked_head": "鎖定部位",
        "locked_lede": "你說不動的部位；book 不調整，但算進曝險與集中度。",
        "symbol": "Symbol",
        "asset_type": "類型",
        "market_value": "市值",
        "avg_cost": "均價",
        "theme": "theme",
        "qty": "股數",
        "disposals_head": "現持有但不在 book",
        "disposals_lede": "完全照 book 重建會處分的部位，合計 {total:,.0f}。",
        "queue_head": "研究佇列",
        "unmapped_attack_head": "攻擊倉裡沒有 2x ETF 對照的名字",
        "unrated_head": "篩選前段裡尚未評級的名字",
        "nominated_head": "事件鏈提名（進場前仍需評級）",
        "review_head": "該重評的（評級超過 {days} 天、{warn} 天內財報，或總經事件）",
        "nav_page_title": "目標配置",
        "book_page_title": "總覽",
        "reports_page_title": "研究報告",
        "methodology_page_title": "方法論",
        "methodology_toc": "目錄",
        "track_page_title": "績效",
        "track_book": "整體 book 累積",
        "track_core": "核心倉",
        "track_attack": "攻擊倉",
        "track_bench": "基準 {bench}",
        "track_^SOX": "費半 (SOX)",
        "track_^IXIC": "那指 (IXIC)",
        "track_hit": "{sleeve}勝率 · {n} 筆 · 平均 {avg}",
        "track_chart": "累積原始報酬",
        "track_chart_lede": "每份 book 從它的收盤持有到下一份 book 取代它為止。",
        "track_eps_head": "每一筆建議部位",
        "track_eps_lede": (
            "進場 = 第一份列入它的 book 當天收盤；出場 = 第一份把它剔除的 book 當天收盤；"
            "仍在 book 的用最新收盤計。"
        ),
        "track_sleeve": "倉別",
        "track_entry_date": "進入",
        "track_entry": "進場價",
        "track_exit_date": "出場",
        "track_exit": "出場／現價",
        "track_books": "天數（份）",
        "track_ret": "報酬",
        "track_open": "持有中",
        "track_rules_head": "攻擊倉怎麼運作",
        "track_rules_lede": (
            "被同主題上限擠出核心的名字，以兩倍基礎權重及兩倍風險預算計算，"
            "受單檔上限、PM 倍率及攻擊／主題剩餘額度限制；"
            "再用剩餘預算加倍前段核心名字。兩者都須達最低評級，未用預算留作現金。每天重建，"
            "但前一天已在攻擊倉的名字，只要仍符合資格且排名在緩衝範圍內就保留名額。"
        ),
        "track_rule_slots": "溢出名額",
        "track_rule_budget": "攻擊預算",
        "track_rule_floor": "最低評級（溢出及核心加碼）",
        "track_rule_double": "加倍後權重（達評級門檻的核心名字）",
        "track_rule_double_v": "自身權重的 2 倍，最多 {cap:.0f}%",
        "track_rule_risk": "攻擊倉單檔風險",
        "track_rule_risk_v": "最多 {risk:g}% NAV",
        "track_rule_buffer": "名額保留範圍",
        "track_rule_buffer_v": "排名在名額數的 {mult} 倍以內",
        "track_rule_hold": "持有期間",
        "track_rule_hold_v": (
            "沒有固定期間 — 符合資格且在緩衝範圍內就保留；"
            "跌破停損、評級低於門檻或失效、主題額度不夠時當天移出"
        ),
        "report_lede": "完整研究報告。",
        "book_names": "持股檔數",
        "gross": "總曝險",
        "gross_capital": "總投入資本",
        "exposure": "曝險",
        "rule_leverage": (
            "對照表中的進攻部位以原資本權重買入 2 倍 ETF。曝險與停損損失約為上限計入值的兩倍；"
            "每日重設使多日持有報酬偏離兩倍。停損與目標價仍為原標的價格。"
        ),
        "alloc_vehicle_note": (
            "買入標籤所示 ETF，股數依配置當日 ETF 收盤價計算；n/a 表示缺少 ETF 報價。"
            "未報價 ETF 的實際金額、差額與配置後現金按目標資本預留，尚未取整股數。"
        ),
        "locked_weight": "鎖定部位",
        "book_vol_stat": "帳戶波動",
        "sort_hint": "篩選日 {asof} · 進場價採 {asof} 收盤",
        "ips_head": "IPS · {name}",
        "position_cap": "單一部位上限",
        "hard_cap": "單一部位硬上限",
        "theme_budget": "theme 預算",
        "theme_cap": "theme 上限 · {theme}",
        "risk_budget": "單一部位風險預算",
        "forced_decision": "強制決策點",
        "turnover_hurdle": "換股門檻",
        "verdict_floor": "評級下限",
        "max_swaps": "每週最多換股",
        "step_holdings": "步驟 1 · 持倉",
        "step_policy": "步驟 2 · 政策",
        "step_vetoes": "步驟 3 · 否決",
        "policy_head": "集中度與 IPS",
        "policy_lede": "theme 預算與單一部位上限來自你的 IPS；卡片是 propose 對這本 book 的意見。",
        "holdings_lede": "核心倉依篩選排名和主題上限配置。攻擊倉集中在領先股，鎖定部位保留原持股。",
        "skipped_lede": "篩選到但沒進 book 的名字。",
        "filter_veto": "被否決",
        "filter_unrated": "未評級",
        "filter_cut": "額滿之後",
        "date": "日期",
        "in_book": "在 book",
        "last_close": "收盤",
        "next_earnings": "下次財報",
        "other_dates": "其他日期",
        "stale_report": "評級已於 {date} 更新為 {rating}，此報告為舊版。",
        "reports_count": "{reports} 份 · {names} 檔",
        "no_report": "（無報告）",
        "synthesis": "綜合",
        "committee_rating": "委員會評級",
        "executive_thesis": "執行論點",
        "no_summary": "這份報告沒有寫執行論點。",
        "coverage": "涵蓋",
        "included": "已納入",
        "not_included": "未納入",
        "final_posture": "最終立場",
        "reference_close": "參考收盤",
        "rr_from_close": "從收盤算 R:R",
        "sizing_dates": "倉位與日期",
        "rating_date": "評級日期",
        "analyst_lenses": "分析師視角",
        "lenses_lede": "每個分析師檔案一張卡片，依章節標題切成區塊。",
        "lens": "視角",
        "research_desk": "研究台",
        "bull_vs_bear": "多空辯論",
        "risk_committee": "風控委員會",
        "risk_postures": "風險立場",
        "decision_trail": "決策歷程",
        "decision_lede": "研究計畫、交易員、最後拍板。",
        "stage": "階段",
        "research_plan": "研究計畫",
        "trader_decision": "交易員決定",
        "final_decision": "最終決定",
        "tab_overview": "總覽",
        "tab_research": "研究",
        "tab_debates": "辯論",
        "tab_decision": "決策",
        "tab_raw": "原始報告",
        "empty_head": "這裡沒有東西",
        "empty_lede": "這個報告目錄沒有這一頁要的檔案，只有原始報告。",
        "role_market": "市場",
        "role_sentiment": "情緒",
        "role_news": "新聞",
        "role_fundamentals": "基本面",
        "role_bull": "多方",
        "role_bear": "空方",
        "role_manager": "研究主管",
        "role_trader": "交易員",
        "role_aggressive": "積極",
        "role_neutral": "中性",
        "role_conservative": "保守",
        "role_decision": "Portfolio Manager",
    },
}


def labels(lang: str | None) -> dict[str, str]:
    """The label table for `lang`, English-backed: an unknown language is English, and a
    key a translation is missing falls through to the English string."""
    lang = (lang or "en").lower().replace("_", "-")
    table = LABELS.get(lang) or LABELS.get(lang.split("-")[0]) or {}
    return {**LABELS["en"], **table}
