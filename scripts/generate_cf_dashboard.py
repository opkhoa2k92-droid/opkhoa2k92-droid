import html
import json
import math
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone

HANDLE = os.environ.get("CF_HANDLE", "").strip()
OUT_PATH = os.environ.get("OUT_PATH", "assets/cf-dashboard.svg")

TIERS = [
    (0, 1200, "Newbie", "#94a3b8"),
    (1200, 1400, "Pupil", "#4ade80"),
    (1400, 1600, "Specialist", "#22d3ee"),
    (1600, 1900, "Expert", "#60a5fa"),
    (1900, 2100, "Candidate Master", "#c084fc"),
    (2100, 2300, "Master", "#fbbf24"),
    (2300, 2400, "Intl. Master", "#fb923c"),
    (2400, 3500, "Grandmaster", "#f87171"),
]

MILESTONES = [
    (1200, "PUPIL", "#4ade80"),
    (1400, "SPEC", "#22d3ee"),
    (1600, "EXPERT", "#60a5fa"),
    (1900, "CM", "#c084fc"),
    (2100, "MASTER", "#fbbf24"),
    (2300, "IM", "#fb923c"),
    (2400, "GM", "#f87171"),
]


def fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "cf-dashboard-bot/1.0"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if data.get("status") != "OK":
        raise RuntimeError(f"Codeforces API error for {url}: {data}")
    return data


def tier_info(rating: int):
    for i, (lo, hi, name, color) in enumerate(TIERS):
        if lo <= rating < hi:
            nxt = TIERS[i + 1] if i + 1 < len(TIERS) else None
            return (lo, hi, name, color), nxt
    return TIERS[-1], None


def esc(text) -> str:
    return html.escape(str(text), quote=True)


def build_svg(user: dict, history: list, solved: int, submissions: int) -> str:
    handle = user.get("handle", HANDLE)
    first_name = user.get("firstName", "")
    last_name = user.get("lastName", "")
    display_name = f"{first_name} {last_name}".strip() or handle

    rating = int(user.get("rating", 0))
    max_rating = int(user.get("maxRating", rating))
    rank_label = str(user.get("rank", "unrated")).title()
    contribution = int(user.get("contribution", 0))
    friends = int(user.get("friendOfCount", 0))
    rated_contests = len(history)

    (cur_lo, cur_hi, _, rank_color), next_tier = tier_info(rating)
    if next_tier is not None:
        next_lo, _, next_name, next_color = next_tier
        pts_left = max(0, next_lo - rating)
        pct = 0.0 if rating <= 0 else min(1.0, max(0.0, (rating - cur_lo) / (next_lo - cur_lo)))
        progress_label_left = f"NEXT: {next_name.upper()} ({next_lo})"
        progress_label_right = f"{pts_left} pts left"
    else:
        next_lo = cur_lo
        next_color = rank_color
        pct = 1.0
        progress_label_left = "PEAK TIER REACHED"
        progress_label_right = "MAX"

    if rated_contests > 0:
        last_entry = history[-1]
        last_delta = int(last_entry["newRating"]) - int(last_entry["oldRating"])
        delta_text = f"+{last_delta}" if last_delta > 0 else f"{last_delta}"
        delta_color = "#34d399" if last_delta > 0 else ("#f87171" if last_delta < 0 else "#94a3b8")
        delta_bg = "#064e3b" if last_delta > 0 else ("#450a0a" if last_delta < 0 else "#1e293b")
        raw_contest = last_entry.get("contestName", "")
        last_contest = (raw_contest[:48] + "…") if len(raw_contest) > 51 else raw_contest
    else:
        delta_text = "—"
        delta_color = "#94a3b8"
        delta_bg = "#1e293b"
        last_contest = "No rated contests yet"

    updated_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # Canvas geometry
    W, H = 940, 360
    px1, px2 = 414, 858
    py1, py2 = 86, 294
    pw, ph = px2 - px1, py2 - py1

    chart_elements = []

    if rated_contests > 0:
        ratings = [int(p["newRating"]) for p in history]
        times = [int(p["ratingUpdateTimeSeconds"]) for p in history]
        r_min, r_max = min(ratings), max(ratings)

        y_min = max(0, (r_min // 200) * 200 - 100)
        target_hi = max(r_max + 140, (next_lo + 100) if next_tier else r_max + 140)
        y_max = int(math.ceil(target_hi / 100.0) * 100)
        if y_max - y_min < 400:
            y_max = y_min + 400

        def to_y(val: float) -> float:
            return py1 + (y_max - val) / (y_max - y_min) * ph

        t_min, t_max = min(times), max(times)
        pad_x = 14

        def to_x(i: int, ts: int) -> float:
            if rated_contests == 1 or t_max == t_min:
                return (px1 + px2) / 2.0
            return px1 + pad_x + (ts - t_min) / (t_max - t_min) * (pw - 2 * pad_x)

        # Ultra-subtle background rank bands (inside clipPath)
        for lo, hi, _, t_col in TIERS:
            b_lo = max(lo, y_min)
            b_hi = min(hi, y_max)
            if b_hi > b_lo:
                yb_top = to_y(b_hi)
                yb_bot = to_y(b_lo)
                chart_elements.append(
                    f'<rect x="{px1}" y="{yb_top:.1f}" width="{pw}" height="{(yb_bot - yb_top):.1f}" '
                    f'fill="{t_col}" fill-opacity="0.045" clip-path="url(#plotClip)"/>'
                )

        # Visible rank milestone lines
        vis_milestones = [(mv, ml, mc) for mv, ml, mc in MILESTONES if y_min + 25 <= mv <= y_max - 15]
        step = 200 if (y_max - y_min) <= 1400 else 400
        start_tick = int(math.ceil(y_min / step) * step)
        for tick in range(start_tick, y_max + 1, step):
            ty = to_y(tick)
            is_near_milestone = any(abs(tick - mv) < 55 for mv, _, _ in vis_milestones)
            if not is_near_milestone:
                chart_elements.append(
                    f'<line x1="{px1}" y1="{ty:.1f}" x2="{px2}" y2="{ty:.1f}" '
                    f'stroke="#1e293b" stroke-width="1" stroke-dasharray="3 4"/>'
                )
                chart_elements.append(
                    f'<text x="{px1 - 10}" y="{ty + 3.5:.1f}" text-anchor="end" '
                    f'font-family="\'JetBrains Mono\',Consolas,monospace" font-size="10" fill="#64748b">{tick}</text>'
                )

        for mv, ml, mc in vis_milestones:
            my = to_y(mv)
            chart_elements.append(
                f'<line x1="{px1}" y1="{my:.1f}" x2="{px2}" y2="{my:.1f}" '
                f'stroke="{mc}" stroke-opacity="0.5" stroke-width="1" stroke-dasharray="5 4"/>'
            )
            chart_elements.append(
                f'<text x="{px1 - 10}" y="{my + 3.5:.1f}" text-anchor="end" '
                f'font-family="\'JetBrains Mono\',Consolas,monospace" font-size="10" font-weight="600" fill="{mc}">{mv}</text>'
            )
            chart_elements.append(
                f'<text x="{px2 + 8}" y="{my + 3.5:.1f}" text-anchor="start" '
                f'font-family="\'JetBrains Mono\',Consolas,monospace" font-size="9" font-weight="700" fill="{mc}" letter-spacing="0.6">{ml}</text>'
            )

        # Compute plot points
        pts = [(to_x(i, int(p["ratingUpdateTimeSeconds"])), to_y(int(p["newRating"])), p) for i, p in enumerate(history)]
        line_coords = " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in pts)
        area_coords = f"{pts[0][0]:.1f},{py2} {line_coords} {pts[-1][0]:.1f},{py2}"

        # Area fill under line
        chart_elements.append(
            f'<polygon points="{area_coords}" fill="url(#areaGrad)" clip-path="url(#plotClip)"/>'
        )
        # Glow stroke + sharp stroke
        if rated_contests >= 2:
            chart_elements.append(
                f'<polyline points="{line_coords}" fill="none" stroke="url(#lineGrad)" '
                f'stroke-width="6" stroke-opacity="0.28" stroke-linecap="round" stroke-linejoin="round" filter="url(#neonGlow)"/>'
            )
            chart_elements.append(
                f'<polyline points="{line_coords}" fill="none" stroke="url(#lineGrad)" '
                f'stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>'
            )

        # Determine which points get value badges
        if rated_contests <= 8:
            label_indices = set(range(rated_contests))
        else:
            peak_idx = max(range(rated_contests), key=lambda idx: ratings[idx])
            label_indices = {0, peak_idx, rated_contests - 1}

        prev_lbl_pos = None
        for i, (x, y, p) in enumerate(pts):
            val = int(p["newRating"])
            _, _, _, pt_color = tier_info(val)[0]
            dot_color = "#38bdf8" if val < 1200 else pt_color
            is_last = i == rated_contests - 1
            c_name = esc(p.get("contestName", ""))
            c_rank = esc(p.get("rank", ""))
            c_date = datetime.fromtimestamp(int(p["ratingUpdateTimeSeconds"]), tz=timezone.utc).strftime("%Y-%m-%d")

            if is_last:
                chart_elements.append(
                    f'<circle cx="{x:.1f}" cy="{y:.1f}" r="11" fill="{dot_color}" fill-opacity="0.18"/>'
                )
                chart_elements.append(
                    f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5.5" fill="#0b1120" stroke="{dot_color}" stroke-width="2.6">'
                    f'<title>{c_date} · {c_name} (Rating: {val}, Rank: #{c_rank})</title></circle>'
                )
            else:
                chart_elements.append(
                    f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.8" fill="#0b1120" stroke="{dot_color}" stroke-width="2">'
                    f'<title>{c_date} · {c_name} (Rating: {val}, Rank: #{c_rank})</title></circle>'
                )

            if i in label_indices:
                bw = 38 if val >= 1000 else 32
                bh = 16
                lx = max(px1 + bw / 2 + 2, min(px2 - bw / 2 - 2, x))
                ly = y - 19
                if ly < py1 + 20:
                    ly = y + 20
                if prev_lbl_pos is not None:
                    plx, ply = prev_lbl_pos
                    if abs(lx - plx) < 40 and abs(ly - ply) < 20:
                        ly = y + 22 if ply < y else y - 22
                        ly = max(py1 + 10, min(py2 - 10, ly))
                prev_lbl_pos = (lx, ly)
                badge_stroke = dot_color if is_last else "#334155"
                txt_fill = "#f8fafc" if is_last else "#cbd5e1"
                chart_elements.append(
                    f'<rect x="{lx - bw/2:.1f}" y="{ly - bh/2:.1f}" width="{bw}" height="{bh}" rx="4" '
                    f'fill="#0f172a" stroke="{badge_stroke}" stroke-width="1"/>'
                )
                chart_elements.append(
                    f'<text x="{lx:.1f}" y="{ly + 3.5:.1f}" text-anchor="middle" '
                    f'font-family="\'JetBrains Mono\',Consolas,monospace" font-size="9.5" font-weight="700" fill="{txt_fill}">{val}</text>'
                )

        # X-axis date ticks
        date_indices = [0]
        if rated_contests >= 3:
            date_indices.append(rated_contests // 2)
        if rated_contests >= 2:
            date_indices.append(rated_contests - 1)
        for di in date_indices:
            dx = pts[di][0]
            anchor = "start" if di == 0 and rated_contests > 1 else ("end" if di == rated_contests - 1 and rated_contests > 1 else "middle")
            d_lbl = datetime.fromtimestamp(times[di], tz=timezone.utc).strftime("%b '%y")
            chart_elements.append(
                f'<text x="{dx:.1f}" y="{py2 + 22}" text-anchor="{anchor}" '
                f'font-family="\'JetBrains Mono\',Consolas,monospace" font-size="10" fill="#64748b">{d_lbl}</text>'
            )
    else:
        chart_elements.append(
            f'<line x1="{px1}" y1="{(py1 + py2)/2:.1f}" x2="{px2}" y2="{(py1 + py2)/2:.1f}" '
            f'stroke="#1e293b" stroke-width="1" stroke-dasharray="4 4"/>'
        )
        chart_elements.append(
            f'<text x="{(px1 + px2)/2:.1f}" y="{(py1 + py2)/2 + 4:.1f}" text-anchor="middle" '
            f'font-family="\'JetBrains Mono\',Consolas,monospace" font-size="12" fill="#64748b">No rated contests yet</text>'
        )

    bar_w = max(6, int(round(290 * pct)))
    chart_body = "\n    ".join(chart_elements)

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
  <defs>
    <linearGradient id="cardBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0b1120"/>
      <stop offset="100%" stop-color="#0f172a"/>
    </linearGradient>
    <linearGradient id="topAccent" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#38bdf8"/>
      <stop offset="50%" stop-color="#818cf8"/>
      <stop offset="100%" stop-color="#34d399" stop-opacity="0.6"/>
    </linearGradient>
    <linearGradient id="lineGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#38bdf8"/>
      <stop offset="65%" stop-color="#818cf8"/>
      <stop offset="100%" stop-color="#34d399"/>
    </linearGradient>
    <linearGradient id="areaGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.26"/>
      <stop offset="65%" stop-color="#818cf8" stop-opacity="0.06"/>
      <stop offset="100%" stop-color="#0b1120" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="progGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#38bdf8"/>
      <stop offset="100%" stop-color="{next_color}"/>
    </linearGradient>
    <radialGradient id="ambientGlow" cx="85%" cy="12%" r="45%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.11"/>
      <stop offset="100%" stop-color="#38bdf8" stop-opacity="0"/>
    </radialGradient>
    <filter id="neonGlow" x="-20%" y="-20%" width="140%" height="140%">
      <feGaussianBlur stdDeviation="3.5" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
    <clipPath id="outerClip">
      <rect width="{W}" height="{H}" rx="16"/>
    </clipPath>
    <clipPath id="plotClip">
      <rect x="{px1}" y="{py1}" width="{pw}" height="{ph}" rx="4"/>
    </clipPath>
  </defs>

  <g clip-path="url(#outerClip)">
    <rect width="{W}" height="{H}" fill="url(#cardBg)"/>
    <rect width="{W}" height="{H}" fill="url(#ambientGlow)"/>
    <rect x="0" y="0" width="{W}" height="3" fill="url(#topAccent)"/>

    <!-- LEFT PANEL: STATS TELEMETRY -->
    <g>
      <circle cx="33" cy="40" r="3.5" fill="#38bdf8"/>
      <text x="44" y="44" font-family="'JetBrains Mono','Fira Code',Consolas,monospace" font-size="11" font-weight="600" fill="#7dd3fc" letter-spacing="1.4">CODEFORCES // TELEMETRY</text>

      <text x="28" y="76" font-family="'Segoe UI','Inter','Helvetica Neue',Arial,sans-serif" font-size="22" font-weight="700" fill="#f8fafc">{esc(display_name)}</text>
      <text x="28" y="96" font-family="'JetBrains Mono',Consolas,monospace" font-size="11.5" fill="#94a3b8">@{esc(handle)}  ·  <tspan fill="{rank_color}" font-weight="600">{esc(rank_label)}</tspan></text>

      <!-- Hero Rating -->
      <text x="28" y="148" font-family="'JetBrains Mono','Fira Code',Consolas,monospace" font-size="44" font-weight="800" fill="#f8fafc" letter-spacing="-1">{rating}</text>
      <rect x="158" y="118" width="54" height="22" rx="6" fill="{delta_bg}" stroke="{delta_color}" stroke-opacity="0.4" stroke-width="1"/>
      <text x="185" y="133" text-anchor="middle" font-family="'JetBrains Mono',Consolas,monospace" font-size="11" font-weight="700" fill="{delta_color}">{esc(delta_text)}</text>
      <text x="220" y="133" font-family="'JetBrains Mono',Consolas,monospace" font-size="10.5" fill="#64748b">MAX {max_rating}</text>
      <text x="158" y="148" font-family="'JetBrains Mono',Consolas,monospace" font-size="10" fill="#64748b" letter-spacing="0.6">CURRENT RATING</text>

      <!-- Next Rank Progress Bar -->
      <text x="28" y="177" font-family="'JetBrains Mono',Consolas,monospace" font-size="10" fill="#94a3b8" letter-spacing="0.5">{esc(progress_label_left)}</text>
      <text x="318" y="177" text-anchor="end" font-family="'JetBrains Mono',Consolas,monospace" font-size="10" font-weight="600" fill="{next_color}">{esc(progress_label_right)}</text>
      <rect x="28" y="186" width="290" height="7" rx="3.5" fill="#1e293b"/>
      <rect x="28" y="186" width="{bar_w}" height="7" rx="3.5" fill="url(#progGrad)"/>

      <!-- 2x2 Bento Stat Grid -->
      <rect x="28" y="212" width="140" height="46" rx="8" fill="#111c33" stroke="#1e293b" stroke-width="1"/>
      <text x="40" y="230" font-family="'JetBrains Mono',Consolas,monospace" font-size="9.5" fill="#64748b" letter-spacing="0.8">PROBLEMS SOLVED</text>
      <text x="40" y="249" font-family="'JetBrains Mono',Consolas,monospace" font-size="16" font-weight="700" fill="#e2e8f0">{solved}</text>

      <rect x="178" y="212" width="140" height="46" rx="8" fill="#111c33" stroke="#1e293b" stroke-width="1"/>
      <text x="190" y="230" font-family="'JetBrains Mono',Consolas,monospace" font-size="9.5" fill="#64748b" letter-spacing="0.8">SUBMISSIONS</text>
      <text x="190" y="249" font-family="'JetBrains Mono',Consolas,monospace" font-size="16" font-weight="700" fill="#e2e8f0">{submissions}</text>

      <rect x="28" y="268" width="140" height="46" rx="8" fill="#111c33" stroke="#1e293b" stroke-width="1"/>
      <text x="40" y="286" font-family="'JetBrains Mono',Consolas,monospace" font-size="9.5" fill="#64748b" letter-spacing="0.8">RATED CONTESTS</text>
      <text x="40" y="305" font-family="'JetBrains Mono',Consolas,monospace" font-size="16" font-weight="700" fill="#e2e8f0">{rated_contests}</text>

      <rect x="178" y="268" width="140" height="46" rx="8" fill="#111c33" stroke="#1e293b" stroke-width="1"/>
      <text x="190" y="286" font-family="'JetBrains Mono',Consolas,monospace" font-size="9.5" fill="#64748b" letter-spacing="0.8">CONTRIBUTION</text>
      <text x="190" y="305" font-family="'JetBrains Mono',Consolas,monospace" font-size="16" font-weight="700" fill="#e2e8f0">{contribution:+d}</text>

      <text x="28" y="336" font-family="'JetBrains Mono',Consolas,monospace" font-size="9.5" fill="#475569">FRIENDS: {friends}  ·  UPDATED {updated_str} (UTC)</text>
    </g>

    <!-- DIVIDER -->
    <line x1="342" y1="28" x2="342" y2="332" stroke="#1e293b" stroke-width="1"/>

    <!-- RIGHT PANEL: RATING TRAJECTORY -->
    <g>
      <circle cx="373" cy="40" r="3.5" fill="#818cf8"/>
      <text x="384" y="44" font-family="'JetBrains Mono','Fira Code',Consolas,monospace" font-size="11" font-weight="600" fill="#a5b4fc" letter-spacing="1.4">RATING TRAJECTORY</text>
      <text x="912" y="44" text-anchor="end" font-family="'JetBrains Mono',Consolas,monospace" font-size="10.5" fill="#64748b">PEAK <tspan fill="#e2e8f0" font-weight="700">{max_rating}</tspan>  ·  {rated_contests} ROUNDS</text>
      <text x="368" y="64" font-family="'JetBrains Mono',Consolas,monospace" font-size="10.5" fill="#64748b">Last: {esc(last_contest)}</text>

      <!-- Plot Frame -->
      <rect x="{px1}" y="{py1}" width="{pw}" height="{ph}" rx="4" fill="#080e1a" fill-opacity="0.7" stroke="#1e293b" stroke-width="1"/>

      {chart_body}
    </g>
  </g>

  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="15.5" fill="none" stroke="#1e293b" stroke-width="1"/>
</svg>
'''


def main():
    if not HANDLE:
        raise ValueError("Missing CF_HANDLE environment variable.")

    enc = urllib.parse.quote(HANDLE)
    info = fetch_json(f"https://codeforces.com/api/user.info?handles={enc}")["result"][0]
    rating_history = fetch_json(f"https://codeforces.com/api/user.rating?handle={enc}")["result"]
    status = fetch_json(f"https://codeforces.com/api/user.status?handle={enc}")["result"]

    solved_set = set()
    for sub in status:
        if sub.get("verdict") == "OK":
            prob = sub.get("problem", {})
            cid = prob.get("contestId") or prob.get("problemsetName") or ""
            idx = prob.get("index") or prob.get("name") or ""
            solved_set.add((str(cid), str(idx)))

    svg = build_svg(info, rating_history, len(solved_set), len(status))
    os.makedirs(os.path.dirname(OUT_PATH) or ".", exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"Generated {OUT_PATH} for {HANDLE} ({len(rating_history)} rated contests, {len(solved_set)} solved).")


if __name__ == "__main__":
    main()
