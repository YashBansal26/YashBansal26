#!/usr/bin/env python3
"""Rebuild the "Projects" section of the profile README from your public repos.

Which repos appear:
  * the repos in PINNED below, in that order (forks allowed: the card uses the original repo's
    language, topics and link, and says whose project it is)
  * then every public, non-fork repo with the topic `showcase`, newest push first
  * if both are empty, your 6 most recently pushed repos
Each one gets a themed SVG card in assets/auto/, and the README is rewritten
between <!-- SHOWCASE:START --> and <!-- SHOWCASE:END -->.

Description: the repo's "About" text, or else the first real paragraph of its README.
Standard library only, so the workflow needs no pip install.
"""
import base64, datetime as dt, html, json, os, re, sys, urllib.request

USER = os.environ.get("GH_USER", "YashBansal26")
TOPIC = os.environ.get("SHOWCASE_TOPIC", "showcase")
MAX_CARDS = int(os.environ.get("SHOWCASE_MAX", "8"))
FALLBACK_COUNT = 6
# Always shown, in this order (forks allowed, e.g. team projects). Any repo tagged
# `showcase` is added after these. Edit this list or leave it empty to rely on tags only.
PINNED = ["JanCare-AI", "TrustPrint", "Blinkit-Quick-Commerce-Performance-Dashboard",
          "Hospital-OPD-Time-Series-Analysis", "DataPrompt"]
# Repos that already have a hand-made section at the top of the README.
EXCLUDE = {USER.lower(), "fundsense", "votesaathi", "g119-mp299-fuel-sales-mlops"}  # last one: older copy of -2
TOKEN = os.environ.get("GITHUB_TOKEN", "")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
README = os.path.join(ROOT, "README.md")
OUTDIR = os.path.join(ROOT, "assets", "auto")
START, END = "<!-- SHOWCASE:START -->", "<!-- SHOWCASE:END -->"

# Theme (matches the hand-made assets)
BG, PANEL, BORDER, TXT, MUT = "#0D1117", "#161B22", "#30363D", "#E6EDF3", "#8B949E"
ACCENTS = ["#EC4899", "#A855F7", "#A3E635"]
FONT = "font-family=\"'Segoe UI', Ubuntu, 'Helvetica Neue', Arial, sans-serif\""
MONO = "font-family=\"'JetBrains Mono', 'Fira Code', Consolas, monospace\""
LANG_COLORS = {"Python": "#3572A5", "JavaScript": "#F1E05A", "TypeScript": "#3178C6", "Java": "#B07219",
               "Jupyter Notebook": "#DA5B0B", "HTML": "#E34C26", "CSS": "#663399", "C++": "#F34B7D",
               "C": "#555555", "Go": "#00ADD8", "Rust": "#DEA584", "Shell": "#89E051", "Kotlin": "#A97BFF"}


def get(url, raw=False):
    req = urllib.request.Request(url, headers={"User-Agent": "profile-showcase",
                                               "Accept": "application/vnd.github.raw" if raw else "application/vnd.github+json"})
    if TOKEN and "api.github.com" in url:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read().decode("utf-8", "replace")
    return data if raw else json.loads(data)


def list_repos():
    if os.environ.get("SHOWCASE_JSON"):  # local testing
        return json.load(open(os.environ["SHOWCASE_JSON"]))
    repos, page = [], 1
    while True:
        batch = get(f"https://api.github.com/users/{USER}/repos?per_page=100&page={page}&sort=pushed")
        repos += batch
        if len(batch) < 100:
            return repos
        page += 1


def readme_blurb(name):
    text = None
    for url, raw in [(f"https://api.github.com/repos/{USER}/{name}/readme", True),
                     (f"https://raw.githubusercontent.com/{USER}/{name}/main/README.md", True),
                     (f"https://raw.githubusercontent.com/{USER}/{name}/master/README.md", True)]:
        try:
            text = get(url, raw=raw)
            break
        except Exception:
            continue
    if not text:
        return ""
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    for para in re.split(r"\n\s*\n", text):
        p = " ".join(l.strip() for l in para.strip().splitlines())
        if not p or p[0] in "#|>![<-*" or p.startswith(("**Team", "**Live", "Live demo")) or "AI assistance" in p or (p.endswith(":") and len(p) < 120):
            continue
        p = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", p)
        p = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", p)
        p = re.sub(r"\*\*|__|`|(?<!\w)[*_](?=\S)|(?<=\S)[*_](?!\w)", "", p).strip()
        pathy = [t for t in p.split() if re.search(r"\.(csv|py|json|ya?ml|db|txt)\b|\w/\S*/", t)]
        if len(p) >= 40 and len(pathy) < 2:
            return p
    return ""


def enrich_fork(r):
    """Use the original repo's details for a fork (team projects)."""
    parent = r.get("parent")
    if parent is None:
        try:
            parent = get(f"https://api.github.com/repos/{USER}/{r['name']}").get("parent")
        except Exception:
            parent = None
    if not parent:
        return
    r["language"] = r.get("language") or parent.get("language")
    r["description"] = r.get("description") or parent.get("description")
    r["topics"] = (r.get("topics") or []) or [t for t in (parent.get("topics") or [])][:4]
    r["homepage"] = r.get("homepage") or parent.get("homepage")
    r["stargazers_count"] = parent.get("stargazers_count", 0)
    r["html_url"] = parent.get("html_url") or r["html_url"]
    r["team_owner"] = (parent.get("full_name") or "").split("/")[0]


def wrap(s, width, lines):
    words, out, cur = s.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width:
            out.append(cur)
            cur = w
            if len(out) == lines:
                break
        else:
            cur = (cur + " " + w).strip()
    else:
        out.append(cur)
    if len(out) > lines:
        out = out[:lines]
    if len(out) == lines and len(" ".join(out)) < len(s) - 1:
        last = out[-1] if len(out[-1]) < width - 1 else out[-1].rsplit(" ", 1)[0]
        out[-1] = last.rstrip(".,;: ") + "…"
    return out


def e(s):
    return html.escape(s, quote=True)


def card(repo, accent):
    name = repo["name"]
    title = re.sub(r"[-_]+", " ", name).strip()
    tsize = 22 if len(title) <= 26 else max(14, int(22 * 26 / len(title)))
    desc = repo.get("description") or readme_blurb(name) or "No description yet."
    lines = wrap(desc, 54, 3)
    lang = repo.get("language") or "Markdown"
    lc = LANG_COLORS.get(lang, MUT)
    pushed = dt.datetime.strptime(repo["pushed_at"][:10], "%Y-%m-%d").strftime("%b %Y")
    topics = [t for t in (repo.get("topics") or []) if t != TOPIC][:4]
    homepage = repo.get("homepage") or ""
    live = homepage.startswith("http") and "github.com" not in homepage

    body = "".join(f'<text x="24" y="{104 + i * 22}" {FONT} font-size="14.5" fill="{MUT}">{e(l)}</text>'
                   for i, l in enumerate(lines))
    chips, x = "", 24
    for t in topics:
        w = int(len(t) * 7.4 + 20)
        if x + w > 416:
            break
        chips += (f'<rect x="{x}" y="176" width="{w}" height="24" rx="12" fill="{accent}" fill-opacity="0.12" '
                  f'stroke="{accent}" stroke-opacity="0.5"/><text x="{x + w / 2}" y="192" text-anchor="middle" '
                  f'{MONO} font-size="11.5" fill="{accent}">{e(t)}</text>')
        x += w + 8
    livepill = (f'<rect x="352" y="20" width="64" height="24" rx="8" fill="{accent}"/>'
                f'<text x="384" y="37" text-anchor="middle" {FONT} font-size="12" font-weight="700" fill="{BG}">● LIVE</text>'
                if live else "")
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="440" height="230" viewBox="0 0 440 230">
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{accent}" stop-opacity="0.16"/><stop offset="0.6" stop-color="{PANEL}"/></linearGradient></defs>
<rect x="1" y="1" width="438" height="228" rx="16" fill="url(#g)" stroke="{BORDER}"/>
<rect x="1" y="1" width="438" height="228" rx="16" fill="none" stroke="{accent}" stroke-width="2" stroke-dasharray="1340" stroke-dashoffset="1340" opacity="0.8"><animate attributeName="stroke-dashoffset" values="1340;0;0;1340" keyTimes="0;0.35;0.75;1" dur="7s" repeatCount="indefinite"/></rect>
<text x="24" y="44" {FONT} font-size="{tsize}" font-weight="800" fill="{TXT}">{e(title)}</text>
{livepill}
<circle cx="30" cy="68" r="6" fill="{lc}"/><text x="42" y="73" {FONT} font-size="13" fill="{TXT}">{e(lang)}</text>
<text x="{60 + len(lang) * 7.5:.0f}" y="73" {FONT} font-size="13" fill="{MUT}">★ {repo.get("stargazers_count", 0)}   ·   {("team project with " + e(repo["team_owner"])) if repo.get("team_owner") else "updated " + pushed}</text>
{body}{chips}
<text x="416" y="214" text-anchor="end" {MONO} font-size="11" fill="{MUT}">open repo →</text>
</svg>'''


def main():
    all_repos = [r for r in list_repos() if not r.get("archived") and not r.get("private")]
    by_name = {r["name"].lower(): r for r in all_repos}
    pinned = [by_name[n.lower()] for n in PINNED if n.lower() in by_name and n.lower() not in EXCLUDE]
    own = [r for r in all_repos if not r.get("fork")]
    tagged = [r for r in sorted(own, key=lambda r: r["pushed_at"], reverse=True)
              if TOPIC in (r.get("topics") or []) and r["name"].lower() not in EXCLUDE and r not in pinned]
    curated = bool(pinned or tagged)
    if curated:
        picked = (pinned + tagged)[:MAX_CARDS]
    else:
        picked = [r for r in sorted(own, key=lambda r: r["pushed_at"], reverse=True)
                  if r["name"].lower() not in EXCLUDE][:FALLBACK_COUNT]
    for r in picked:
        if r.get("fork"):
            enrich_fork(r)

    os.makedirs(OUTDIR, exist_ok=True)
    keep = set()
    for i, r in enumerate(picked):
        fn = f"{r['name']}.svg"
        keep.add(fn)
        with open(os.path.join(OUTDIR, fn), "w", encoding="utf-8") as f:
            f.write(card(r, ACCENTS[i % len(ACCENTS)]))
    for fn in os.listdir(OUTDIR):
        if fn.endswith(".svg") and fn not in keep:
            os.remove(os.path.join(OUTDIR, fn))

    imgs = "\n".join(f'<a href="{r["html_url"]}"><img src="assets/auto/{r["name"]}.svg" width="49%" alt="{e(r["name"])}" /></a>'
                     for r in picked)
    note = ("Auto-updated daily." if curated
            else f"Auto-updated daily with my latest repos. Tag a repo <code>{TOPIC}</code> to pin it here.")
    block = f'{START}\n<div align="center">\n\n{imgs}\n\n<sub>{note}</sub>\n\n</div>\n{END}'

    src = open(README, encoding="utf-8").read()
    if START not in src or END not in src:
        sys.exit(f"README.md needs {START} and {END} markers")
    new = re.sub(re.escape(START) + r".*?" + re.escape(END), lambda m: block, src, flags=re.S)
    if new != src:
        open(README, "w", encoding="utf-8").write(new)
    print(f"{len(picked)} cards ({'pinned/tagged' if curated else 'latest repos'}): " + ", ".join(r["name"] for r in picked))


if __name__ == "__main__":
    main()
