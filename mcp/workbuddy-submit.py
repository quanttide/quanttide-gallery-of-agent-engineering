#!/usr/bin/env python3
"""WorkBuddy 开放平台连接器提审工具链。

把一次性浏览器脚本走通的流程固化成四条命令，下次提审直接走本工具：

  pack       打包并预校验资产包（平台解析的硬校验项前置拦截）
  submit     浏览器四步提审（上传 → 自测 → 确认信息+类目 → 提交）
  status     连接器列表与审核状态
  credential 第三方授权配置（填测试 Key；提交会触发质量评测，默认只填不交）

前置（详见同目录 workbuddy.md「浏览器接管」与「提交流程」两节）：
  * Chrome 以 --remote-debugging-port=9222 运行，且已在其中登录 open.workbuddy.cn
  * 本机 python 环境有 playwright（sync API）

选择器来自 2026-12-09 实测走通的四步流程；submit 未做端到端重放（会产生
真实提审记录），首次复用时逐步核对输出即可。
"""

import argparse
import json
import os
import re
import sys
import zipfile
from pathlib import Path

BASE = "https://open.workbuddy.cn"
DEFAULT_CDP = os.environ.get("WORKBUDDY_CDP", "http://127.0.0.1:9222")
STATUS_WORDS = ("审核中", "待发布", "已发布", "暂未发布", "未通过", "驳回", "待补充授权")


def die(msg: str, code: int = 1) -> "NoReturn":  # noqa: F821
    print(f"错误: {msg}", file=sys.stderr)
    sys.exit(code)


# ---------------------------------------------------------------- pack

def cmd_pack(a: argparse.Namespace) -> None:
    d = Path(a.package)
    if not d.is_dir():
        die(f"资产包目录不存在: {d}")
    for f in ("connector-meta.json", "mcp.json", "token-schema.json", "icon.svg"):
        if not (d / f).exists():
            die(f"缺 {f}（平台规格必含文件）")
    skills = d / "skills"
    if not skills.is_dir() or not list(skills.glob("*/SKILL.md")):
        die("缺 skills/<技能名>/SKILL.md")

    meta = json.loads((d / "connector-meta.json").read_text(encoding="utf-8"))
    for f in ("name", "description", "version"):
        if not str(meta.get(f, "")).strip():
            die(f"connector-meta.json 缺 {f}——平台解析硬校验，缺了第一步就报解析失败")
    if not re.match(r"^\d+\.\d+\.\d+([-+][0-9A-Za-z.-]+)?$", str(meta["version"])):
        die(f"version 不是合法版本号: {meta['version']}")

    mcp = json.loads((d / "mcp.json").read_text(encoding="utf-8"))
    servers = mcp.get("mcpServers") or {}
    if not servers:
        die("mcp.json 里没有 mcpServers")
    for name, srv in servers.items():
        url = str(srv.get("url", ""))
        if not url.startswith("https://"):
            die(f"mcpServers.{name}.url 不是 https: {url}")
        if re.search(r"example|placeholder|localhost|127\.0\.0\.1", url, re.I):
            die(f"mcpServers.{name}.url 是占位符，过不了平台 URL 合法性校验: {url}")
        auth = json.dumps(srv.get("headers", {}))
        if "${" not in auth:
            print(f"提示: {name} 的 headers 里没发现 ${{变量}} 占位——token 型连接器应引用环境变量")

    out = Path(a.output)
    skip_names = {"README.md", "CHANGELOG.md"}
    files = [
        p for p in sorted(d.rglob("*"))
        if p.is_file() and p.name not in skip_names and ".git" not in p.parts
    ]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, p.relative_to(d))
    print(f"OK {out}（{len(files)} 个文件，README/CHANGELOG 不入包）")


# ---------------------------------------------------------------- browser

def connect(cdp: str):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        die("缺 playwright（sync API）。用装了 playwright 的 python 环境跑")
    pw = sync_playwright().start()
    try:
        browser = pw.chromium.connect_over_cdp(cdp)
    except Exception as e:
        die(f"CDP 连不上 {cdp}: {e}\nChrome 接管与重启步骤见同目录 workbuddy.md「浏览器接管」节")
    return pw, browser


def page_of(browser):
    ctx = browser.contexts[0]
    for pg in ctx.pages:
        if "open.workbuddy.cn" in pg.url:
            return pg
    return ctx.pages[0] if ctx.pages else ctx.new_page()


def goto(pg, url: str) -> None:
    pg.goto(url, wait_until="networkidle", timeout=30000)
    pg.wait_for_timeout(1200)


def guard_login(pg) -> None:
    if "login" in pg.url or "登录" in (pg.evaluate("() => document.body.innerText") or "")[:400]:
        die("未登录：先在接管的 Chrome 里登录 open.workbuddy.cn，再跑本命令")


def open_connector_list(pg) -> None:
    goto(pg, f"{BASE}/dashboard")
    guard_login(pg)
    pg.get_by_role("link", name="连接器", exact=True).first.click()
    pg.wait_for_timeout(2500)


def page_errors(pg) -> list:
    return pg.evaluate(
        """() => [...document.querySelectorAll('[class*=error],[class*=Error],[role=alert]')]
                  .map(e => (e.innerText || '').trim())
                  .filter(t => t && t !== '*' && t.length < 80)"""
    )


# ---------------------------------------------------------------- submit

def cmd_submit(a: argparse.Namespace) -> None:
    zip_path = Path(a.zip)
    if not zip_path.exists():
        die(f"zip 不存在: {zip_path}（先跑 pack）")

    pw, browser = connect(a.cdp)
    pg = page_of(browser)
    open_connector_list(pg)
    pg.get_by_text("创建", exact=True).first.click()
    pg.wait_for_timeout(2000)

    # 步骤1 配置连接器：上传 zip，平台解析
    if pg.locator("input[type=file]").count() == 0:
        pg.get_by_text("重新上传", exact=True).first.click(timeout=5000)
        pg.wait_for_timeout(800)
    pg.locator("input[type=file]").first.set_input_files(str(zip_path))
    pg.wait_for_timeout(5000)
    txt = pg.evaluate("() => document.body.innerText")
    if "解析失败" in txt:
        i = txt.find("解析失败")
        die("平台解析失败：" + txt[i : i + 300].replace("\n", " "))
    pg.get_by_role("button", name="继续").click(timeout=8000)
    pg.wait_for_timeout(5000)

    # 步骤2 连接自测：token 型连接器可跳过，直接继续
    pg.get_by_role("button", name="继续").click(timeout=8000)
    pg.wait_for_timeout(4000)

    # 步骤3 确认信息：服务类目为两级级联（点一级展开、点二级落值）
    pg.locator('button[aria-haspopup="dialog"]').filter(has_text="请选择").first.click()
    pg.wait_for_timeout(1200)
    pg.locator('[role="dialog"] button').filter(has_text=a.category).first.click()
    pg.wait_for_timeout(1200)
    pg.locator('[role="dialog"] button').filter(has_text=a.subcategory).first.click()
    pg.wait_for_timeout(1500)
    rows = pg.evaluate(
        """() => [...document.querySelectorAll('button[aria-haspopup=dialog]')]
                  .map(b => (b.innerText || '').trim())"""
    )
    errs = page_errors(pg)
    if errs:
        die(f"类目区校验错误: {errs}（当前行: {rows}）")
    print(f"类目行: {rows}")
    pg.get_by_role("button", name="继续").click(timeout=8000)
    pg.wait_for_timeout(4000)

    # 步骤4 提交审核
    pg.get_by_role("button", name="提交", exact=True).click(timeout=8000)
    pg.wait_for_timeout(6000)
    txt = pg.evaluate("() => document.body.innerText")
    m = re.search(r"oc_[0-9a-f]+", pg.url) or re.search(r"oc_[0-9a-f]+", txt)
    if m:
        print(f"已提交，连接器 ID: {m.group(0)}")
    else:
        print("已提交（本页未见连接器 ID，跑 status 核对）")
    print("下一步: status 看审核进度；第三方授权跑 credential（测试 Key 会触发质量评测）")
    pw.stop()


# ---------------------------------------------------------------- status

def cmd_status(a: argparse.Namespace) -> None:
    pw, browser = connect(a.cdp)
    pg = page_of(browser)
    open_connector_list(pg)
    txt = pg.evaluate("() => document.body.innerText")
    lines = [ln for ln in txt.splitlines() if ln.strip()]
    hit = [ln for ln in lines if any(w in ln for w in STATUS_WORDS)]
    if hit:
        print("状态行:")
        for ln in hit:
            print(f"  {ln}")
    print("--- 列表页全文（前 4000 字）---")
    print(txt[:4000])
    pw.stop()


# ---------------------------------------------------------------- credential

def cmd_credential(a: argparse.Namespace) -> None:
    if not a.token.startswith("qtpat_"):
        die("测试 Key 应是账号中心签发的 qtpat_ 长期令牌（建议设过期）")
    pw, browser = connect(a.cdp)
    pg = page_of(browser)
    goto(pg, f"{BASE}/connector/credential/{a.id}")
    guard_login(pg)

    filled = []
    # 授权方式：优先 label 含「授权方式」的下拉；退化为含 API Key 的选项卡/单选
    try:
        sel = pg.get_by_label(re.compile("授权方式")).first
        sel.select_option(label=re.compile("API Key"))
        filled.append("授权方式=API Key/Token")
    except Exception:
        opt = pg.get_by_text(re.compile(r"API Key\s*/\s*Token")).first
        opt.click(timeout=5000)
        filled.append("授权方式=API Key/Token（点选）")
    pg.wait_for_timeout(800)

    # 测试 Key：label 含「测试Key」优先，退化为 placeholder 提示
    try:
        pg.get_by_label(re.compile(r"测试\s*Key", re.I)).first.fill(a.token)
        filled.append("测试Key")
    except Exception:
        inputs = pg.locator("input")
        placed = False
        for i in range(inputs.count()):
            ph = (inputs.nth(i).get_attribute("placeholder") or "") + (
                inputs.nth(i).get_attribute("aria-label") or ""
            )
            if re.search(r"测试|qtpat|token", ph, re.I):
                inputs.nth(i).fill(a.token)
                filled.append(f"测试Key（按占位提示定位: {ph[:40]}）")
                placed = True
                break
        if not placed:
            controls = pg.evaluate(
                """() => [...document.querySelectorAll('input,select,textarea,button')]
                          .map(e => `${e.tagName} ph=${e.placeholder||''} text=${(e.innerText||'').trim().slice(0,40)}`)"""
            )
            die("找不到测试 Key 输入框，当前表单控件：\n  " + "\n  ".join(controls))

    print("已填: " + "；".join(filled))
    if a.submit:
        pg.get_by_role("button", name=re.compile("提交")).first.click()
        pg.wait_for_timeout(4000)
        print("已提交授权配置——质量评测会自动开始（需 mcp url 端点可达）")
    else:
        print("未提交（--submit 才交；提交即触发质量评测，端点不通会白跑一轮）")
    pw.stop()


# ---------------------------------------------------------------- main

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cdp", default=DEFAULT_CDP, help="Chrome CDP 地址（默认 $WORKBUDDY_CDP 或 127.0.0.1:9222）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("pack", help="打包并预校验资产包")
    p.add_argument("package", help="资产包目录（含 connector-meta.json 等）")
    p.add_argument("-o", "--output", default="/tmp/connector.zip", help="输出 zip 路径")
    p.set_defaults(func=cmd_pack)

    p = sub.add_parser("submit", help="浏览器四步提审")
    p.add_argument("--zip", required=True, help="pack 产出的 zip")
    p.add_argument("--category", required=True, help="一级类目（如 工具）")
    p.add_argument("--subcategory", required=True, help="二级类目叶子（如 预约/报名）")
    p.set_defaults(func=cmd_submit)

    p = sub.add_parser("status", help="看连接器列表与审核状态")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("credential", help="第三方授权配置（填测试 Key）")
    p.add_argument("--id", required=True, help="连接器 ID（oc_…）")
    p.add_argument("--token", required=True, help="账号中心签发的 qtpat_ 测试令牌")
    p.add_argument("--submit", action="store_true", help="填完即提交（触发质量评测）")
    p.set_defaults(func=cmd_credential)

    a = ap.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
