"""Refresh dates of manually selected projects and render only the marked README gallery.

Public repo opt-in: add "public_repo": "OWNER/REPO" and optionally
"commit_path": "relative/file/path" to an entry. Never place private
repo identifiers, tokens or credentials in this public manifest.
For outside or private projects, use a manually verified date or null.
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from datetime import date, datetime
from html import escape
from urllib.parse import urlencode, quote, urlsplit
from urllib.request import Request, urlopen
import argparse, hashlib, io, json, re, sys

ROOT=Path(__file__).resolve().parent
BEGIN='<!-- PROJECT-CARDS:START -->'
END='<!-- PROJECT-CARDS:END -->'

def github_date(item):
    repo=item.get("public_repo")
    if not repo:
        return item.get("updated")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",repo):
        raise ValueError("Invalid public repo")
    query={"per_page":1}
    if item.get("commit_path"):
        query["path"]=item["commit_path"]
    uri="https://api.github.com/repos/"+"/".join(quote(p,safe="") for p in repo.split("/"))+"/commits?"+urlencode(query)
    # No auth header: cannot read private repos even by accident.
    response=urlopen(Request(uri,headers={"Accept":"application/vnd.github+json","User-Agent":"Avilian-project-gallery"}),timeout=20)
    with response:
        commits=json.load(response)
    if not isinstance(commits,list) or not commits:
        raise ValueError("No commits found")
    return datetime.fromisoformat(commits[0]["commit"]["committer"]["date"].replace("Z","+00:00")).date().isoformat()

def draw_mobile(base, item, stamp):
    """Use the original artwork and reflow the caption for narrow columns."""
    card = Image.new("RGBA", (600, 720))
    draw = ImageDraw.Draw(card)
    draw.rounded_rectangle((7, 7, 592, 712), radius=24, fill="#141a20",
                           outline="#30363d", width=4)
    card.paste(base.crop((18, 19, 582, 336)), (18, 19))

    title = item["title"]
    for size in range(56, 32, -1):
        font = ImageFont.load_default(size=size)
        if font.getlength(title) <= 530:
            break
    draw.text((32, 391), title, font=font, anchor="lm", stroke_width=1,
              fill="#e6edf3")

    # Balance the two lines instead of leaving a single word on line two.
    body = ImageFont.load_default(size=46)
    words = item.get("description", "").split()
    splits = [(" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))]
    lines = min(splits, key=lambda pair: max(map(body.getlength, pair)),
                default=(" ".join(words), ""))
    for i, line in enumerate(lines):
        draw.text((32, 465 + 54*i), line, font=body, anchor="lm", fill="#b1bdc8")

    draw.line((32, 574, 568, 574), fill="#30363d", width=3)
    blue = "#58a6ff"
    link = ImageFont.load_default(size=44)
    draw.text((32, 618), "Case study", font=link, anchor="lm", fill=blue)
    x = round(32 + link.getlength("Case study")) + 18
    draw.line((x, 632, x+26, 606), fill=blue, width=4)
    draw.line((x+3, 606, x+26, 606, x+26, 629), fill=blue, width=4)
    draw.text((32, 673), stamp, font=ImageFont.load_default(size=41),
              anchor="lm", fill="#a8b5c1")
    return card


def save_card(canvas, ident):
    buffer = io.BytesIO()
    canvas.save(buffer, format="PNG", optimize=True)
    content = buffer.getvalue()
    digest = hashlib.sha256(content).hexdigest()[:12]
    filename = f"card-{ident}-{digest}.png"
    (ROOT/filename).write_bytes(content)
    return f"./{filename}"


def render(item):
    ident = item["id"]
    if not re.fullmatch(r"[a-z0-9-]+", ident):
        raise ValueError("Invalid card id")
    url = item["url"]
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.netloc:
        raise ValueError("Project links must be HTTPS")

    stamp = "Date not listed"
    if item.get("updated"):
        updated = date.fromisoformat(item["updated"])
        stamp = f"Updated {updated:%b} {updated.day}, {updated.year}"

    canvas = Image.open(ROOT/f"base-{ident}.png").convert("RGBA")
    mobile = save_card(draw_mobile(canvas, item, stamp), f"{ident}-mobile")
    draw = ImageDraw.Draw(canvas)
    draw.text((canvas.width-27, 496), stamp, font=ImageFont.load_default(size=30),
              anchor="rm", fill="#a8b5c1")
    desktop = save_card(canvas, ident)

    # GitHub adds a profile sidebar at 768px. Select larger type when
    # the available column is narrow, but always size against the README.
    narrow = "(max-width: 559px), (min-width: 768px) and (max-width: 849px)"
    alt = f'{item["title"]} — {item.get("description", "")} — {stamp} — Case study'
    return (f'<a href="{escape(url, quote=True)}"><picture>'
            f'<source media="{narrow}" srcset="{mobile}">'
            f'<img width="49%" src="{desktop}" alt="{escape(alt, quote=True)}">'
            '</picture></a>')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--offline",action="store_true",help="Render cached/manually verified dates; no network")
    args=parser.parse_args()
    manifest=ROOT/"projects.json"
    data=json.loads(manifest.read_text())
    ids=[item["id"] for item in data]
    if len(ids)!=len(set(ids)): raise ValueError("Duplicate cards")
    if not args.offline:
        for item in data:
            if not item.get("public_repo"):
                continue
            try:
                item["updated"]=github_date(item)
            except (OSError,ValueError,KeyError,IndexError,TypeError) as exc:
                print(f"Could not refresh {item['id']}; retaining existing date ({type(exc).__name__})",file=sys.stderr)
    ordered=sorted(data,key=lambda item:item.get("updated") or "",reverse=True)
    gallery='<p align="center">\n'+'\n'.join(render(item) for item in ordered)+"\n</p>"
    readme=ROOT/"README.md"
    text=readme.read_text()
    if text.count(BEGIN)!=1 or text.count(END)!=1:
        raise ValueError("README gallery markers must occur exactly once")
    before,rest=text.split(BEGIN)
    _,after=rest.split(END)
    readme.write_text(before+BEGIN+"\n"+gallery+"\n"+END+after)
    manifest.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
    print(f"Rendered {len(ordered)} selected cards")

if __name__=="__main__": main()
