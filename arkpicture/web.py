import asyncio
import json
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape
from pydantic import BaseModel, Field

from . import store
from .models import REF, ROLE, ROOT

HERE = Path(__file__).parent
env = Environment(
    loader=FileSystemLoader(HERE / "templates"), autoescape=select_autoescape()
)
env.filters["display_time"] = lambda stamp: datetime.fromtimestamp(
    stamp, ZoneInfo("Asia/Shanghai")
).strftime("%m月%d日 · %H:%M")
card_lock = asyncio.Lock()


@asynccontextmanager
async def lifespan(app):
    store.initialize()
    yield


app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.exception_handler(ValueError)
async def invalid(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.exception_handler(KeyError)
async def missing(request, exc):
    return JSONResponse({"detail": exc.args[0]}, status_code=404)


class Operation(BaseModel):
    key: str = Field(min_length=1, max_length=120)


class Create(Operation):
    theme: str = Field(min_length=1, max_length=400)
    role: str = ROLE["id"]


class Revision(BaseModel):
    revision: int = Field(ge=0)


class Redraw(Revision, Operation):
    pass


class Draft(Revision):
    changes: dict[str, str]


class Message(Operation):
    text: str = Field(min_length=1, max_length=1000)


def present(row):
    p = dict(row)
    p["role"] = json.loads(p["role"])
    p["scene"] = json.loads(p["scene"]) if p["scene"] else {}
    return p


def page(template, **ctx):
    return HTMLResponse(env.get_template(template).render(**ctx))


@app.get("/")
def home():
    with store.transaction() as db:
        posts = [
            present(r)
            for r in db.execute(
                "SELECT * FROM posts ORDER BY (published IS NULL) DESC, published DESC, rowid DESC LIMIT 100"
            )
        ]
    return page("home.html", posts=posts, role=ROLE)


@app.post("/posts", status_code=202)
def create(data: Create):
    if data.role != ROLE["id"] or not data.theme.strip():
        raise ValueError("请选择维娜并填写主题")
    return store.enqueue(
        "create", data.key, {"theme": data.theme.strip(), "role": data.role}
    )


@app.get("/posts")
def feed():
    with store.transaction() as db:
        return [
            present(r)
            for r in db.execute(
                "SELECT * FROM posts WHERE state='published' ORDER BY published DESC"
            )
        ]


def details(pid):
    with store.transaction() as db:
        p = present(store.get_post(db, pid))
        msgs = [
            dict(r)
            for r in db.execute(
                "SELECT * FROM messages WHERE post_id=? ORDER BY COALESCE(reply_to,id), id",
                (pid,),
            )
        ]
        jobs = [
            dict(r)
            for r in db.execute(
                "SELECT id,kind,stage,status,error FROM jobs WHERE post_id=? AND status!='done' ORDER BY created",
                (pid,),
            )
        ]
    return p, msgs, jobs


@app.get("/posts/{pid}")
def detail(pid: str, request: Request):
    p, msgs, jobs = details(pid)
    if "text/html" in request.headers.get("accept", ""):
        return page("detail.html", p=p, messages=msgs, jobs=jobs)
    return {"post": p, "messages": msgs, "jobs": jobs}


@app.get("/jobs/{jid}")
def job(jid: str):
    with store.transaction() as db:
        row = db.execute(
            "SELECT id,post_id,kind,stage,status,error,metrics FROM jobs WHERE id=?",
            (jid,),
        ).fetchone()
        if not row:
            raise KeyError("任务不存在")
        return dict(row)


@app.post("/jobs/{jid}/retry", status_code=202)
def retry(jid: str):
    return store.retry(jid)


@app.patch("/posts/{pid}/draft")
def edit(pid: str, data: Draft):
    from .models import FIELDS

    if not set(data.changes) <= set(FIELDS):
        raise ValueError("未知场景字段")
    store.revise(pid, data.revision, data.changes)
    return {"saved": True}


@app.post("/posts/{pid}/publish")
def publish(pid: str, data: Revision):
    store.revise(pid, data.revision)
    return {"published": True}


@app.post("/posts/{pid}/redraw", status_code=202)
def redraw(pid: str, data: Redraw):
    return store.enqueue("redraw", data.key, {"revision": data.revision}, pid)


@app.post("/posts/{pid}/messages", status_code=202)
def message(pid: str, data: Message):
    if not data.text.strip():
        raise ValueError("请填写留言")
    return store.enqueue("reply", data.key, {"text": data.text.strip()}, pid)


@app.get("/avatar")
def avatar():
    return FileResponse(REF)


@app.get("/fonts/journal.otf")
def journal_font():
    font = Path(os.getenv("ARK_FONT", ROOT / "runtime/NotoSansSC.otf"))
    if not font.is_file():
        raise KeyError("服务器字体尚未安装")
    return FileResponse(
        font, media_type="font/otf", headers={"Cache-Control": "max-age=86400"}
    )


@app.get("/posts/{pid}/image.png")
def picture(pid: str):
    p, _, _ = details(pid)
    if not p["image"]:
        raise KeyError("尚未出图")
    return FileResponse(store.MEDIA / p["image"], headers={"Cache-Control": "no-cache"})


@app.get("/posts/{pid}/card.png")
async def card(pid: str):
    from playwright.async_api import async_playwright

    p, _, _ = details(pid)
    if p["state"] != "published":
        raise ValueError("发布后可保存")
    out = store.MEDIA / pid / f"card-{p['revision']}.png"
    async with card_lock:
        if not out.exists():
            # Render only our template and local assets. Browser access stays server-local.
            runtime = ROOT / "runtime"
            font = Path(os.getenv("ARK_FONT", runtime / "NotoSansSC.otf")).resolve()
            args = {"headless": True, "args": ["--allow-file-access-from-files"]}
            binary = os.getenv("ARK_CHROMIUM")
            if binary:
                args["executable_path"] = binary
            css = (HERE / "static/style.css").read_text()
            if font.exists():
                css += (
                    "\n@font-face{font-family:Journal;src:url("
                    + font.as_uri()
                    + ")}body{font-family:Journal,sans-serif}"
                )
            fragment = env.get_template("card.html").render(
                p=p,
                img=(store.MEDIA / p["image"]).resolve().as_uri(),
                avatar=REF.as_uri(),
            )
            template = out.with_name("render-" + uuid.uuid4().hex + ".html")
            temp = template.with_suffix(".png")
            template.write_text(
                '<!doctype html><meta charset="utf-8"><style>'
                + css
                + "</style>"
                + fragment
            )
            try:
                async with async_playwright() as engine:
                    browser = await engine.chromium.launch(**args)
                    tab = await browser.new_page(
                        viewport={"width": 480, "height": 900}, device_scale_factor=2
                    )
                    await tab.goto(template.as_uri())
                    await tab.evaluate(
                        "Promise.all([...document.images].map(i=>i.decode()))"
                    )
                    await tab.evaluate("document.fonts.ready")
                    if not await tab.locator(".body").evaluate(
                        "e=>{const r=document.createRange();r.selectNodeContents(e);return r.getBoundingClientRect().width > 0}"
                    ):
                        raise RuntimeError("中文正文没有完成排版，请检查服务器中文字体")
                    await tab.locator(".post-card").screenshot(path=temp)
                    await browser.close()
                temp.replace(out)
            finally:
                template.unlink(missing_ok=True)
                temp.unlink(missing_ok=True)
    return FileResponse(out, filename="维娜的动态.png")
