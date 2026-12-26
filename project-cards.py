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

def render(item):
    ident=item["id"]
    if not re.fullmatch(r"[a-z0-9-]+",ident):
        raise ValueError("Invalid card id")
    canvas=Image.open(ROOT/f"base-{ident}.png").convert("RGBA")
    w,h=canvas.size
    value=item.get("updated")
    if value:
        month=date.fromisoformat(value).strftime("%b %Y")
        stamp=("Case · " if item.get("date_kind")=="case" and not item.get("public_repo") else "Updated ")+month
    else:
        stamp="Date not listed"
    d=ImageDraw.Draw(canvas)
    f=ImageFont.load_default(size=29)
    d.text((w-27-f.getlength(stamp),477),stamp,fill="#9caab4",font=f)
    buffer=io.BytesIO()
    canvas.save(buffer,format="PNG",optimize=True)
    content=buffer.getvalue()
    digest=hashlib.sha256(content).hexdigest()[:12]
    filename=f"card-{ident}-{digest}.png"
    (ROOT/filename).write_bytes(content)
    url=item["url"]
    parts=urlsplit(url)
    if parts.scheme!="https" or not parts.netloc:
        raise ValueError("Project links must be HTTPS")
    alt=f'{item["title"]} — {item.get("description","")} — {stamp}'
    # GitHub preserves picture/source media and resolution descriptors,
    # but strips custom CSS and sizes. Responsive source density widens
    # cards on larger viewports, while the normal paragraph wraps them.
    # Intrinsic width changes with density; cards remain real links.
    breakpoints=[(360,130),(380,136),(400,146),(420,156),(440,166),(460,176),
                 (480,186),(520,197),(767,200)]
    asset=f"./{filename}"
    srcs="".join(f'<source media="(max-width: {v}px)" srcset="{asset} {w/px:.6f}x">' for v,px in breakpoints)
    srcs+=f'<source media="(min-width: 768px)" srcset="{asset} {w/205:.6f}x">'
    return f'<a href="{escape(url,quote=True)}"><picture>{srcs}<img src="{asset}" alt="{escape(alt,quote=True)}"></picture></a>'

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
