"""Server-rendered HTML pages (Chinese UI with English proper nouns)."""

from __future__ import annotations

import html
from urllib.parse import urlencode

from . import config


def e(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def fmt(value) -> str:
    text = ("" if value is None else str(value)).strip()
    return e(text) if text else '<span class="muted">—</span>'


def option_tags(options, current, placeholder="全部"):
    parts = []
    if placeholder is not None:
        parts.append(f'<option value="">{e(placeholder)}</option>')
    for value, label in options:
        selected = " selected" if str(value) == str(current) else ""
        parts.append(f'<option value="{e(value)}"{selected}>{e(label)}</option>')
    return "".join(parts)


def badge(text, tone="neutral"):
    return f'<span class="badge badge-{tone}">{e(text)}</span>'


def owner_badge(value):
    if not value:
        return badge("未填写", "muted")
    tone = "ul" if value == "UL" else "ef"
    return badge(value, tone)


def status_badge(value):
    tone = {"使用中": "ok", "仓库": "warn", "已 retire": "retired"}.get(value, "muted")
    return badge(value or "未填写", tone)


def domain_badge(value):
    tone = {"是": "ok", "否": "neutral", "待确认": "warn"}.get(value, "muted")
    return badge(value or "未填写", tone)


def csrf_input(session):
    return f'<input type="hidden" name="_csrf" value="{e(session.get("csrf", ""))}">'


def flash(message, tone="ok"):
    if not message:
        return ""
    return f'<div class="flash flash-{tone}">{e(message)}</div>'


def layout(title, body, session, active=""):
    role = session.get("role", "anon")
    actor = session.get("actor", "")
    dept = session.get("dept", "")

    if role == "admin":
        nav = [
            ("summary", "/summary", "确认信息汇总", "Confirmation summary"),
            ("lab", "/lab", "实验室链接", "Lab links"),
            ("pcs", "/pc-admin", "实验室电脑与软件信息收集", "PC & software"),
            ("pcstats", "/pc-stats", "实验室电脑与软件 · 统计", "PC stats"),
        ]
    else:
        nav = []

    nav_html = "".join(
        f'<a class="{"active" if key == active else ""}" href="{e(href)}">'
        f'{e(label)}<small>{e(en)}</small></a>'
        for key, href, label, en in nav
    )

    if role in ("admin", "dept", "hr"):
        if role == "admin":
            role_text = "管理员 / Admin"
        elif role == "dept":
            role_text = "部门 / " + dept
        else:
            role_text = "HR / " + config.SITE_LABELS.get(session.get("site", ""), session.get("site", ""))
        who = (
            f'<div class="who"><span>{e(actor or "未命名操作人")}</span>'
            f'<small>{e(role_text)}</small>'
            f'<a class="logout" href="/logout">退出</a></div>'
        )
    else:
        who = ""

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)} · EE PC Inventory</title>
<link rel="stylesheet" href="/static/style.css">
</head>
<body>
<header class="topbar">
  <a class="brand" href="/">
    <span class="logo">EE</span>
    <span class="brand-text"><strong>EE 电脑资产交接</strong><small>Eurofins → UL PC Inventory</small></span>
  </a>
  <nav class="nav">{nav_html}</nav>
  {who}
</header>
<main class="wrap">
{body}
</main>
<footer class="footer">
  <span>Eurofins → UL 资产交接内部系统</span>
  <span>Unit: EE China · Scope: Laptop &amp; Desktop only</span>
</footer>
</body>
</html>"""


def login_page(next_url="/summary", error="", session=None):
    body = f"""
<section class="login-shell">
  <div class="login-card">
    <div class="login-head">
      <span class="logo big">EE</span>
      <div><h1>进入资产台账</h1><p>Eurofins → UL PC Inventory</p></div>
    </div>
    {flash(error, "error")}
    <form method="post" action="/login">
      {csrf_input(session or {})}
      <input type="hidden" name="next" value="{e(next_url)}">
      <label>操作人姓名（Operator name）
        <input name="actor" required maxlength="60" placeholder="例如：张三 / Zhang San">
      </label>
      <label>访问口令（Access password）
        <input type="password" name="password" required autofocus placeholder="请输入统一口令">
      </label>
      <button class="btn primary wide" type="submit">进入系统</button>
    </form>
    <p class="hint">实验室经理请使用各自的站点专属链接进入；管理员登录后进入「确认信息汇总」。</p>
  </div>
</section>"""
    return layout("登录", body, session or {}, "")


def dept_login_page(dept_name, token, error="", session=None):
    body = f"""
<section class="login-shell">
  <div class="login-card">
    <div class="login-head">
      <span class="logo big">EE</span>
      <div><h1>{e(dept_name)}</h1><p>部门专属入口 / Department access</p></div>
    </div>
    {flash(error, "error")}
    <form method="post" action="/dept/{e(token)}/login">
      {csrf_input(session or {})}
      <label>操作人姓名（Operator name）
        <input name="actor" required maxlength="60" placeholder="用于记录修改人">
      </label>
      <label>部门口令（Access password）
        <input type="password" name="password" required autofocus placeholder="请输入统一口令">
      </label>
      <button class="btn primary wide" type="submit">进入 {e(dept_name)}</button>
    </form>
    <p class="hint">本次只显示本部门设备。所有修改都会记录操作人、时间和修改内容。</p>
  </div>
</section>"""
    return layout("部门登录", body, session or {}, "")


def _stat_card(label, value, sub="", href=""):
    inner = f'<div class="stat-value">{e(value)}</div><div class="stat-label">{e(label)}</div>'
    if sub:
        inner += f'<div class="stat-sub">{sub}</div>'
    if href:
        return f'<a class="stat-card" href="{e(href)}">{inner}</a>'
    return f'<div class="stat-card">{inner}</div>'


def dashboard_page(summary, wave, site_rows, dept_rows, status_rows, owner_rows, domain_rows, naming_rows, audit_rows, seed_meta):
    total = summary["total"] or 1
    def pct(value):
        return f"{round(value * 100 / total)}%"

    cards = "".join(
        [
            _stat_card("设备总数 / Total devices", summary["total"], f"笔记本 {summary['laptop']} · 台式机 {summary['desktop']}", "/devices"),
            _stat_card("共享工作站 / Shared lab", summary["shared"], "按 Formfactor 归入笔记本或台式机", "/devices?shared=1"),
            _stat_card("未更换 / Not replaced", summary["not_replaced"], "来自 source 的 3 张未更换子表", "/devices?replacement=未更换"),
            _stat_card("软件记录 / Software", summary["software_total"], "实验室软件 · 仪器软件 · 其他", "/devices"),
        ]
    )

    completion = f"""
<div class="panel">
  <div class="panel-head"><h2>填写进度 <small>Completion</small></h2></div>
  <div class="progress-grid">
    <div><span>资产归属 <small>Asset ownership</small></span><strong>{summary['owner_filled']} / {summary['total']}</strong><div class="bar"><i style="width:{pct(summary['owner_filled'])}"></i></div></div>
    <div><span>设备状态 <small>Device status</small></span><strong>{summary['status_filled']} / {summary['total']}</strong><div class="bar"><i style="width:{pct(summary['status_filled'])}"></i></div></div>
    <div><span>Eurofins 域已确认 <small>Domain confirmed</small></span><strong>{summary['domain_confirmed']} / {summary['total']}</strong><div class="bar"><i style="width:{pct(summary['domain_confirmed'])}"></i></div></div>
  </div>
</div>"""

    wave_dept_rows = "".join(
        f"<tr><td>{e(row['department'])}</td><td class='num'>{row['people']}</td>"
        f"<td class='num'>{row['devices']}</td><td class='num'>{row['processed']}</td>"
        f"<td class='num warn-text'><strong>{row['unprocessed']}</strong></td>"
        f"<td><a class='link' href='/devices?ul_batch={e(wave['batch'])}&unprocessed=1&department={e(row['department'])}'>查看未处理</a></td></tr>"
        for row in wave["dept_rows"]
    ) or '<tr><td colspan="6" class="empty-cell">暂无 Wave0 数据</td></tr>'

    wave_panel = f"""
<div class="panel wave-panel">
  <div class="panel-head">
    <h2>{e(wave['batch'])} 交接进度 <small>{e(wave['batch'])} handover</small></h2>
    <a class="link" href="/wave0">查看完整名单与站点对账</a>
  </div>
  <div class="roster-grid wave-grid">
    <div><strong>{wave['people']}</strong><span>名册标记人数 / Marked people</span></div>
    <div><strong>{wave['with_device']}</strong><span>台账有设备 / People with device</span></div>
    <div><strong class="warn-text">{wave['missing']}</strong><span>无设备待补录 / Missing in ledger</span></div>
    <div><strong>{wave['devices']}</strong><span>名下 Eurofins 设备 / Devices</span></div>
    <div><strong class="warn-text">{wave['unprocessed']}</strong><span>未处理 / Not retired</span></div>
  </div>
  <div class="table-wrap" style="margin-top:12px">
  <table class="data compact">
    <thead><tr><th>部门 / Department</th><th class="num">{e(wave['batch'])} 人数</th><th class="num">名下设备</th><th class="num">已 retire</th><th class="num">未处理</th><th></th></tr></thead>
    <tbody>{wave_dept_rows}</tbody>
  </table>
  </div>
  <p class="hint">“未处理”仅按部门填写的设备状态统计：设备状态不是“已 retire”即计入。系统不会根据 {e(wave['batch'])} 自动修改任何设备状态；“无设备待补录”表示名册标记了 {e(wave['batch'])}，但台账中找不到对应 UL ID 的设备。</p>
</div>"""

    def grouped_table(title, en, first_col, rows, key):
        body_rows = []
        for row in rows:
            value = row["value"] or "未填写"
            url_value = row["value"] if row["value"] else "__blank__"
            body_rows.append(
                f'<tr><td><a href="/devices?{e(urlencode({key: url_value}))}">{e(value)}</a></td>'
                f'<td class="num">{row["count"]}</td></tr>'
            )
        if not body_rows:
            body_rows.append('<tr><td colspan="2" class="muted">暂无数据</td></tr>')
        return f"""
<div class="panel half">
  <div class="panel-head"><h2>{e(title)} <small>{e(en)}</small></h2></div>
  <table class="mini"><thead><tr><th>{e(first_col)}</th><th class="num">数量</th></tr></thead>
  <tbody>{''.join(body_rows)}</tbody></table>
</div>"""

    naming_body = "".join(
        f"<tr><td>{e(row['site_name'])}</td><td class='num'>{row['ptcn']}</td>"
        f"<td class='num'>{row['i_count']}</td><td class='num'>{row['o_count']}</td>"
        f"<td class='num'><strong>{row['total']}</strong></td></tr>"
        for row in naming_rows
    )
    naming_panel = f"""
<div class="panel">
  <div class="panel-head"><h2>按站点设备分布 <small>Site distribution</small></h2><span class="hint">304 台全部为 Eurofins 资产</span></div>
  <table class="data compact">
    <thead><tr><th>站点 / Site</th><th class="num">PTCN 入域办公机</th><th class="num">I 开头非办公机</th><th class="num">O 开头非办公机</th><th class="num">合计</th></tr></thead>
    <tbody>{naming_body}</tbody>
  </table>
  <p class="hint">PTCN 开头 = Eurofins 入域办公机；I / O 开头 = Eurofins 非办公机。UL 机器不在本 304 台台账内，资产归属字段保留用于后续录入。</p>
</div>"""

    grouped = grouped_table("按站点", "By site", "站点（Site）", site_rows, "site_name")
    grouped += grouped_table("按部门", "By department", "部门（Department）", dept_rows, "department")
    grouped += grouped_table("按设备状态", "By status", "状态（Status）", status_rows, "device_status")
    grouped += grouped_table("按资产归属", "By ownership", "归属（Owner）", owner_rows, "asset_owner")
    grouped += grouped_table("按 Eurofins 域", "By domain", "域（Domain）", domain_rows, "eurofins_domain")

    roster = f"""
<div class="panel">
  <div class="panel-head"><h2>人员核对 <small>Employee cross-check</small></h2></div>
  <div class="roster-grid">
    <div><strong>{summary['roster_total']}</strong><span>名册人数 / Employees</span></div>
    <div><strong>{summary['roster_matched']}</strong><span>设备已匹配 / Matched</span></div>
    <div><strong class="warn-text">{summary['devices_unmatched']}</strong><span>设备使用人不在名册 / Devices unmatched</span></div>
    <div><strong>{summary['employees_no_device']}</strong><span>名册人员无设备 / No device</span></div>
  </div>
  <p class="hint">匹配依据：设备台账 UL ID = 员工名册 User ID。名册共 284 人，来源于 3 个站点文件。</p>
</div>"""

    audit_html = audit_table(audit_rows, compact=True)

    meta = seed_meta or {}
    body = f"""
<section class="page-head">
  <div><h1>交接概览</h1><p>Eurofins → UL 电脑资产统计与部门信息更新 · 统计范围仅笔记本与台式机</p></div>
  <div class="head-actions"><a class="btn" href="/devices">进入设备台账</a></div>
</section>
{flash('')}
<div class="stats">{cards}</div>
{completion}
{wave_panel}
{naming_panel}
<div class="grid-2">{grouped}</div>
{roster}
<div class="panel">
  <div class="panel-head"><h2>最近修改 <small>Recent changes</small></h2><a class="link" href="/audit">查看全部</a></div>
  {audit_html}
</div>
<p class="hint">数据导入时间：{e(meta.get('seeded_at', '—'))} · 源文件生成：{e(meta.get('seed_generated_at', '—'))} · 源文件：{e(meta.get('seed_source', '—'))}</p>
"""
    return layout("概览", body, {"role": "admin", "actor": "管理员"}, "dashboard")


def login_required_page():
    return layout(
        "需要登录",
        '<section class="empty"><h1>需要登录</h1><p>请使用管理员口令或部门专属链接进入。</p><a class="btn primary" href="/login">去登录</a></section>',
        {},
        "",
    )


def devices_page(rows, total, page, pages, filters, filter_query, site_options, dept_options, type_options, title="设备台账", subtitle="Laptop & Desktop inventory", dept_mode=False, base_path="/devices", software_counts=None, batch_options=None):
    software_counts = software_counts or {}
    batch_options = batch_options or [(v, v) for v in config.UL_BATCH_VALUES]
    qs = lambda params: e(urlencode(params))

    form = f"""
<form class="filters" method="get" action="{e(base_path)}">
  <input class="search" type="search" name="q" value="{e(filters.get('q',''))}" placeholder="搜索序列号 / 设备名 / 使用人 / UL ID">
  <select name="site_name">{option_tags(site_options, filters.get('site_name'))}</select>
  {'' if dept_mode else f'<select name="department">{option_tags(dept_options, filters.get("department"))}</select>'}
  <select name="device_type">{option_tags(type_options, filters.get('device_type'))}</select>
  <select name="ul_batch">{option_tags(batch_options, filters.get('ul_batch'))}</select>
  <select name="asset_owner">{option_tags([("UL","UL"),("Eurofins","Eurofins"),("__blank__","未填写")], filters.get('asset_owner'))}</select>
  <select name="device_status">{option_tags([("使用中","使用中"),("仓库","仓库"),("已 retire","已 retire"),("__blank__","未填写")], filters.get('device_status'))}</select>
  <select name="eurofins_domain">{option_tags([("是","是"),("否","否"),("待确认","待确认")], filters.get('eurofins_domain'))}</select>
  {f'<input type="hidden" name="shared" value="1">' if filters.get('shared') == '1' else ''}
  {f'<input type="hidden" name="replacement" value="{e(filters.get("replacement"))}">' if filters.get('replacement') else ''}
  {f'<input type="hidden" name="unprocessed" value="1">' if filters.get('unprocessed') == '1' else ''}
  {f'<input type="hidden" name="wave0" value="1">' if filters.get('wave0') == '1' else ''}
  <label style="display:inline-flex;align-items:center;gap:4px;font-size:12px;white-space:nowrap">
    <input type="checkbox" name="include_inactive" value="1" {'checked' if filters.get('include_inactive') == '1' else ''}> 包含已停用
  </label>
  <button class="btn primary" type="submit">筛选</button>
  <a class="btn ghost" href="{e(base_path)}">重置</a>
</form>"""

    body_rows = []
    for row in rows:
        who = row["employee_name"] or row["current_user"] or "—"
        ul = f'<small class="muted">UL {e(row["ul_id"])}</small>' if row["ul_id"] else ""
        batch = row["ul_batch"] if "ul_batch" in row.keys() else ""
        sw = software_counts.get(row["serial"], 0)
        ad_state = row["ad_state"] if "ad_state" in row.keys() else ""
        ad_os = row["ad_os"] if "ad_os" in row.keys() else ""
        ad_badge = ""
        if ad_state == "Inactive":
            ad_badge = " " + badge("AD停用", "warn")
            if not ad_os:
                ad_badge += badge("OS 未知", "muted")
            elif ad_os.lower().startswith("windows 11"):
                ad_badge += badge("Win11", "neutral")
            elif ad_os.lower().startswith("windows 10"):
                ad_badge += badge("Win10", "retired")
        body_rows.append(
            f"""<tr>
<td><a class="serial" href="/device/{e(row['serial'])}">{e(row['serial'])}</a><div class="sub">{e(row['device_name'])}</div></td>
<td>{e(row['model'])}<div class="sub">{e(row['manufacturer'])}</div></td>
<td>{e(row['device_type'])}<div class="sub">{e(row['device_category'])}</div></td>
<td>{e(row['site_name']) or '—'}</td>
{'' if dept_mode else f'<td>{e(row["department"]) or "未分配部门"}</td>'}
<td>{e(who)}{('<div class="sub">' + ul + '</div>') if ul else ''}</td>
<td>{badge(batch, 'ul') if batch else '<span class="muted">—</span>'}</td>
<td>{owner_badge(row['asset_owner'])}</td>
<td>{status_badge(row['device_status'])}{ad_badge}</td>
<td>{domain_badge(row['eurofins_domain'])}</td>
<td class="num">{sw if sw else '<span class="muted">0</span>'}</td>
<td class="sub">{e(row['updated_at'] or '—')}</td>
<td><a class="link" href="/device/{e(row['serial'])}">查看 / 编辑</a></td>
</tr>"""
        )
    if not body_rows:
        span = 13 if dept_mode else 14
        body_rows.append(f'<tr><td colspan="{span}" class="empty-cell">没有符合条件的设备</td></tr>')

    pager = ""
    if pages > 1:
        def page_link(p):
            params = dict(filters)
            params["page"] = p
            return f'?{qs(params)}'
        links = []
        start = max(1, page - 2)
        end = min(pages, start + 4)
        start = max(1, end - 4)
        if page > 1:
            links.append(f'<a class="page-btn" href="{page_link(page-1)}">上一页</a>')
        for p in range(start, end + 1):
            links.append(f'<a class="page-btn {"current" if p == page else ""}" href="{page_link(p)}">{p}</a>')
        if page < pages:
            links.append(f'<a class="page-btn" href="{page_link(page+1)}">下一页</a>')
        pager = f'<div class="pager">{ "".join(links) }<span class="muted">共 {pages} 页</span></div>'

    body = f"""
<section class="page-head">
  <div><h1>{e(title)}</h1><p>{e(subtitle)} · 共 <strong>{total}</strong> 台</p></div>
</section>
{form}
<div class="table-wrap">
<table class="data">
<thead><tr>
<th>序列号 / 设备名</th><th>型号</th><th>设备类型</th><th>站点</th>{'' if dept_mode else '<th>部门</th>'}<th>使用人</th><th>UL 批次</th><th>资产归属</th><th>状态</th><th>Eurofins 域</th><th class="num">软件</th><th>更新时间</th><th></th>
</tr></thead>
<tbody>{''.join(body_rows)}</tbody>
</table>
</div>
{pager}
<p class="hint">设备类型按 source 原值展示；括号内为统计分类（笔记本 / 台式机）。共享实验室工作站按其形态归类。</p>
"""
    session = {"role": "dept", "actor": "部门"} if dept_mode else {"role": "admin", "actor": "管理员"}
    return layout(title, body, session, "devices" if not dept_mode else "dept")


def device_detail_page(device, raw_items, employee, software_rows, audit_rows, can_edit, is_admin, dept_options, back_url, csrf="", error="", notice=""):
    owner_options = option_tags(
        [(v, config.ASSET_OWNER_LABELS.get(v, v)) for v in config.ASSET_OWNERS],
        device["asset_owner"],
        "请选择（Select）",
    )
    status_options = option_tags(
        [(v, config.DEVICE_STATUS_LABELS.get(v, v)) for v in config.DEVICE_STATUSES],
        device["device_status"],
        "请选择（Select）",
    )
    domain_options = option_tags(
        [(v, config.DOMAIN_LABELS.get(v, v)) for v in config.DOMAIN_VALUES],
        device["eurofins_domain"],
        None,
    )

    dept_field = ""
    if is_admin:
        dept_field = f"""
<label class="span-2">部门（Department）
  <select name="department">{option_tags(dept_options, device['department'] or config.UNASSIGNED_DEPARTMENT, None)}</select>
</label>"""

    edit_form = ""
    if can_edit:
        edit_form = f"""
<div class="panel">
  <div class="panel-head"><h2>部门填写 <small>Department update</small></h2><span class="hint">必填项：资产归属、设备状态、Eurofins 域</span></div>
  {flash(error, "error")}
  <form class="edit-grid" method="post" action="/device/{e(device['serial'])}/update">
    {csrf_input({'csrf': csrf})}
    <input type="hidden" name="back" value="{e(back_url)}">
    <label>资产归属（Asset Ownership）<select name="asset_owner" required>{owner_options}</select></label>
    <label>设备状态（Device Status）<select name="device_status" required>{status_options}</select></label>
    <label>是否加入 Eurofins 域（Eurofins Domain）<select name="eurofins_domain" required>{domain_options}</select></label>
    <label>UL 新机序列号（UL New Serial）<input name="ul_new_serial" maxlength="120" value="{e(device['ul_new_serial'])}" placeholder="如无则留空"></label>
    <label class="span-2">旧机去向（Old Device Destination）<input name="old_device_destination" maxlength="200" value="{e(device['old_device_destination'])}" placeholder="例如：已回收 / 留用 / 待回收 / 已报废"></label>
    {dept_field}
    <div class="form-actions"><button class="btn primary" type="submit">保存修改</button></div>
  </form>
</div>"""

    employee_html = ""
    if employee:
        employee_html = f"""
<div class="panel">
  <div class="panel-head"><h2>名册信息 <small>Employee record</small></h2>{badge('已匹配 / Matched', 'ok')}</div>
  <dl class="kv">
    <dt>姓名 / Name</dt><dd>{fmt(employee['name'])}</dd>
    <dt>邮箱 / Email</dt><dd>{fmt(employee['email'])}</dd>
    <dt>员工类型 / Type</dt><dd>{fmt(employee['employee_type'])}</dd>
    <dt>主管 / Manager</dt><dd>{fmt(employee['manager'])}</dd>
    <dt>站点 / Location</dt><dd>{fmt(employee['location'])}</dd>
    <dt>UL 批次 / UL Batch</dt><dd>{badge(employee['ul_batch'], 'ul') if employee['ul_batch'] else '<span class="muted">未标记</span>'}</dd>
    <dt>Wave0 标记</dt><dd>{fmt(employee['wave_flag'])}</dd>
    <dt>HR 确认状态</dt><dd>{hr_status_badge(employee['confirmation_status'])}</dd>
    <dt>状态日期 / Status date</dt><dd>{fmt(employee['status_date'])}</dd>
  </dl>
</div>"""
    else:
        employee_html = f"""
<div class="panel">
  <div class="panel-head"><h2>名册信息 <small>Employee record</small></h2>{badge('未匹配 / Not matched', 'warn')}</div>
  <p class="hint">设备台账中的 UL ID <strong>{e(device['ul_id']) or '为空'}</strong> 未在 284 人名册中找到，可能是离职人员、历史数据或其他法人主体。</p>
</div>"""

    software_body = []
    for row in software_rows:
        delete = ""
        if can_edit:
            delete = f"""
<form method="post" action="/device/{e(device['serial'])}/software/{row['id']}/delete" onsubmit="return confirm('确认删除这条软件记录？');">
  {csrf_input({'csrf': csrf})}
  <button class="btn tiny danger" type="submit">删除</button>
</form>"""
        software_body.append(
            f"<tr><td>{e(row['name'])}</td><td>{e(row['version']) or '—'}</td>"
            f"<td>{badge(row['category'], 'software')}</td><td>{e(row['created_by'])}</td>"
            f"<td>{e(row['created_at'])}</td><td>{delete}</td></tr>"
        )
    if not software_body:
        software_body.append('<tr><td colspan="6" class="empty-cell">暂无软件记录，可在下方添加</td></tr>')

    add_form = ""
    if can_edit:
        add_form = f"""
<form class="software-form" method="post" action="/device/{e(device['serial'])}/software">
  {csrf_input({'csrf': csrf})}
  <input name="name" required maxlength="160" placeholder="软件名称（Software name）">
  <input name="version" maxlength="80" placeholder="版本（Version）">
  <select name="category">{option_tags([(v, config.SOFTWARE_CATEGORY_LABELS[v]) for v in config.SOFTWARE_CATEGORIES], '其他', None)}</select>
  <button class="btn primary" type="submit">添加软件</button>
</form>"""

    raw_rows = "".join(
        f"<dt>{e(key)}</dt><dd>{fmt(value)}</dd>" for key, value in raw_items
    )

    body = f"""
<section class="page-head">
  <div>
    <a class="back" href="{e(back_url)}">← 返回列表</a>
    <h1 class="mono">{e(device['serial'])}</h1>
    <p>{e(device['device_name']) or '—'} · {e(device['manufacturer'])} {e(device['model'])} · {e(device['site_name'])}</p>
  </div>
  <div class="badges">
    {badge(device['device_category'], 'neutral')}
    {badge('共享工作站 / Shared', 'warn') if device['is_shared'] else ''}
    {badge(device['replacement_status'], 'ok' if device['replacement_status'] == '未更换' else 'neutral')}
    {badge(device['warranty_status'], 'neutral') if device['warranty_status'] else ''}
  </div>
</section>
{flash(notice, "ok")}
<div class="detail-grid">
  <div class="detail-main">
    {edit_form}
    <div class="panel">
      <div class="panel-head"><h2>软件清单 <small>Special software</small></h2><span class="badge badge-software">{len(software_rows)} 条</span></div>
      <div class="table-wrap">
      <table class="data compact">
        <thead><tr><th>软件名称 / Name</th><th>版本 / Version</th><th>类别 / Category</th><th>录入人</th><th>录入时间</th><th></th></tr></thead>
        <tbody>{''.join(software_body)}</tbody>
      </table>
      </div>
      {add_form}
      <p class="hint">重点登记实验室软件（Laboratory software）和仪器软件（Instrument software），可为一台设备添加多条记录。</p>
    </div>
    <div class="panel">
      <div class="panel-head"><h2>设备变更历史 <small>Change history</small></h2></div>
      {audit_table(audit_rows)}
    </div>
    <div class="panel">
      <div class="panel-head"><h2>原始台账字段 <small>Original ledger fields</small></h2><span class="hint">已排除辅助列：名字重复次数 / Vlookup</span></div>
      <dl class="kv raw-grid">{raw_rows}</dl>
    </div>
  </div>
  <aside class="detail-side">
    <div class="panel">
      <div class="panel-head"><h2>设备信息 <small>Device</small></h2></div>
      <dl class="kv">
        <dt>设备名 / AD name</dt><dd>{fmt(device['device_name'])}</dd>
        <dt>型号 / Model</dt><dd>{fmt(device['model'])}</dd>
        <dt>厂商 / Manufacturer</dt><dd>{fmt(device['manufacturer'])}</dd>
        <dt>设备类型 / Device type</dt><dd>{fmt(device['device_type'])}</dd>
        <dt>统计分类 / Category</dt><dd>{fmt(device['device_category'])}</dd>
        <dt>形态 / Formfactor</dt><dd>{fmt(device['formfactor'])}</dd>
        <dt>站点 / Site</dt><dd>{fmt(device['site_name'])}</dd>
        <dt>部门 / Department</dt><dd>{fmt(device['department'] or config.UNASSIGNED_DEPARTMENT)}</dd>
        <dt>位置 / Location</dt><dd>{fmt(device['location'])}</dd>
        <dt>使用人 / User</dt><dd>{fmt(device['employee_name'] or device['current_user'])}</dd>
        <dt>UL ID</dt><dd>{fmt(device['ul_id'])}</dd>
        <dt>保修 / Warranty</dt><dd>{fmt(device['warranty_status'])}<div class="sub">{e(device['warranty_start'])} → {e(device['warranty_end'])}</div></dd>
        <dt>CPU</dt><dd>{fmt(device['processor'])}</dd>
        <dt>内存 / Memory</dt><dd>{fmt(device['memory'])}</dd>
        <dt>硬盘 / Storage</dt><dd>{fmt(device['harddrive'])}</dd>
        <dt>更换状态 / Replacement</dt><dd>{fmt(device['replacement_status'])}</dd>
        <dt>更新时间 / Updated</dt><dd>{fmt(device['updated_at'])}</dd>
      </dl>
    </div>
    {employee_html}
  </aside>
</div>
"""
    session = {"role": "admin", "actor": "管理员"} if is_admin else {"role": "dept", "actor": "部门"}
    return layout(device["serial"], body, session, "devices" if is_admin else "dept")


def hr_login_page(site_label, token, error="", session=None):
    body = f"""
<section class="login-shell">
  <div class="login-card">
    <div class="login-head">
      <span class="logo big">HR</span>
      <div><h1>{e(site_label)}</h1><p>Site HR review · 站点人员与设备确认</p></div>
    </div>
    {flash(error, "error")}
    <form method="post" action="/hr/{e(token)}/login">
      {csrf_input(session or {})}
      <label>操作人姓名（Operator name）
        <input name="actor" required maxlength="60" placeholder="用于记录确认和修改人">
      </label>
      <label>站点口令（Access password）
        <input type="password" name="password" required autofocus placeholder="请输入统一口令">
      </label>
      <button class="btn primary wide" type="submit">进入 {e(site_label)}</button>
    </form>
    <p class="hint">本次只显示本站点的人员和设备。确认状态与修改都会留痕。</p>
  </div>
</section>"""
    return layout("HR 登录", body, session or {}, "")


def hr_admin_page(rows, totals, base_url):
    body_rows = []
    for row in rows:
        stats = row["stats"]
        url = f"{base_url}/hr/{row['token']}"
        pct = round(stats["confirmed"] * 100 / stats["people"]) if stats["people"] else 0
        body_rows.append(
            f"<tr><td><strong>{e(row['label'])}</strong><div class='sub'>{e(row['name'])}</div></td>"
            f"<td class='num'>{stats['people']}</td>"
            f"<td class='num'>{badge(str(stats['confirmed']), 'ok')}</td>"
            f"<td class='num'>{badge(str(stats['pending']), 'warn')}</td>"
            f"<td class='num'>{badge(str(stats['question']), 'retired')}</td>"
            f"<td class='num warn-text'><strong>{stats['unconfirmed']}</strong></td>"
            f"<td class='num'>{stats['devices']}</td>"
            f"<td><div class='bar'><i style='width:{pct}%'></i></div><div class='sub'>{pct}%</div></td>"
            f"<td><code class='link-code'>{e(url)}</code><br><button class='btn tiny copy' data-copy=\"{e(url)}\" type='button'>复制链接</button></td></tr>"
        )
    body = f"""
<section class="page-head">
  <div><h1>Site HR 确认</h1><p>各站点 HR 专属入口 · 确认进度与未确认人数</p></div>
</section>
<div class="stats">
  {_stat_card("站点人员 / People", totals['people'], "三个站点合计")}
  {_stat_card("已确认 / Confirmed", totals['confirmed'], "")}
  {_stat_card("待确认 / Pending", totals['pending'], f"有疑问 {totals['question']}")}
  {_stat_card("未确认 / Unconfirmed", totals['unconfirmed'], "已确认以外均计入")}
</div>
<div class="panel">
  <div class="panel-head"><h2>站点进度 <small>Site progress</small></h2><span class="hint">口令与部门链接统一</span></div>
  <div class="table-wrap">
  <table class="data">
    <thead><tr><th>站点 / Site</th><th class="num">人员</th><th class="num">已确认</th><th class="num">待确认</th><th class="num">有疑问</th><th class="num">未确认</th><th class="num">设备</th><th>进度</th><th>专属链接</th></tr></thead>
    <tbody>{''.join(body_rows)}</tbody>
  </table>
  </div>
</div>
<script>
document.querySelectorAll('.copy').forEach(function(btn){{
  btn.addEventListener('click', function(){{
    navigator.clipboard.writeText(btn.dataset.copy).then(function(){{
      var old = btn.textContent; btn.textContent = '已复制'; setTimeout(function(){{ btn.textContent = old; }}, 1200);
    }});
  }});
}});
</script>
"""
    return layout("Site HR 确认", body, {"role": "admin", "actor": "管理员"}, "hr")


def hr_site_page(site_label, site_name, token, data, employees, devices, filters, notice="", error=""):
    stats = data["stats"]
    pct = round(stats["confirmed"] * 100 / stats["people"]) if stats["people"] else 0
    employee_rows = []
    for employee in employees:
        dept = "、".join(employee["departments"]) if employee["departments"] else "—"
        employee_rows.append(
            f"<tr><td>{e(employee['user_id'])}</td>"
            f"<td><strong>{e(employee['name'])}</strong><div class='sub'>{e(employee['email'])}</div></td>"
            f"<td>{e(dept)}</td><td class='num'>{employee['device_count']}</td>"
            f"<td>{hr_status_badge(employee['confirmation_status'])}</td>"
            f"<td class='sub'>{e(employee['confirmed_by'] or '—')}<br>{e(employee['confirmed_at'] or '')}</td>"
            f"<td><a class='btn tiny' href='/hr/{e(token)}/employee/{e(employee['user_id'])}'>确认 / 修改</a></td></tr>"
        )
    if not employee_rows:
        employee_rows.append('<tr><td colspan="7" class="empty-cell">没有符合条件的人员</td></tr>')

    device_rows = []
    for device in devices:
        device_rows.append(
            f"<tr><td><a class='serial' href='/device/{e(device['serial'])}?back=/hr/{e(token)}'>{e(device['serial'])}</a>"
            f"<div class='sub'>{e(device['device_name'])}</div></td>"
            f"<td>{e(device['model'])}</td>"
            f"<td>{e(device['employee_name'] or device['current_user'] or '—')}</td>"
            f"<td>{owner_badge(device['asset_owner'])}</td>"
            f"<td>{status_badge(device['device_status'])}</td>"
            f"<td>{domain_badge(device['eurofins_domain'])}</td>"
            f"<td>{e(device['ul_new_serial']) or '—'}</td>"
            f"<td><a class='link' href='/device/{e(device['serial'])}?back=/hr/{e(token)}'>修改设备</a></td></tr>"
        )
    if not device_rows:
        device_rows.append('<tr><td colspan="8" class="empty-cell">没有符合条件的设备</td></tr>')

    body = f"""
<section class="page-head">
  <div><h1>{e(site_label)} · HR 确认</h1><p>Site review · {e(site_name)} · 只显示本站点人员和设备</p></div>
  <div class="head-actions"><span class="badge badge-ok">口令已验证</span></div>
</section>
{flash(notice, "ok")}
{flash(error, "error")}
<div class="stats">
  {_stat_card("本站点人员 / People", stats['people'], "")}
  {_stat_card("已确认 / Confirmed", stats['confirmed'], f"进度 {pct}%")}
  {_stat_card("待确认 / Pending", stats['pending'], "")}
  {_stat_card("有疑问 / Question", stats['question'], f"设备 {stats['devices']} 台")}
</div>
<div class="panel">
  <div class="panel-head"><h2>确认进度 <small>Confirmation progress</small></h2><strong>{stats['confirmed']} / {stats['people']}</strong></div>
  <div class="bar"><i style="width:{pct}%"></i></div>
</div>
<form class="filters" method="get" action="/hr/{e(token)}">
  <input class="search" type="search" name="q" value="{e(filters.get('q',''))}" placeholder="搜索姓名 / 邮箱 / UL ID / 设备序列号">
  <select name="status">{option_tags([("待确认","待确认"),("已确认","已确认"),("有疑问","有疑问")], filters.get('status'))}</select>
  <button class="btn primary" type="submit">筛选</button>
  <a class="btn ghost" href="/hr/{e(token)}">重置</a>
</form>
<div class="panel">
  <div class="panel-head"><h2>人员确认 <small>People</small></h2><span class="hint">{len(employees)} 人</span></div>
  <div class="table-wrap">
  <table class="data">
    <thead><tr><th>UL ID</th><th>姓名 / 邮箱</th><th>部门</th><th class="num">名下设备</th><th>确认状态</th><th>最近确认</th><th></th></tr></thead>
    <tbody>{''.join(employee_rows)}</tbody>
  </table>
  </div>
</div>
<div class="panel">
  <div class="panel-head"><h2>本站点设备 <small>Devices</small></h2><span class="hint">{len(devices)} 台</span></div>
  <div class="table-wrap">
  <table class="data">
    <thead><tr><th>序列号 / 设备名</th><th>型号</th><th>使用人</th><th>资产归属</th><th>状态</th><th>Eurofins 域</th><th>UL 新机序列号</th><th></th></tr></thead>
    <tbody>{''.join(device_rows)}</tbody>
  </table>
  </div>
</div>
"""
    return layout(f"{site_label} HR", body, {"role": "hr", "actor": "HR", "site": site_name, "token": token}, "hr")


def hr_employee_page(site_label, site_name, token, employee, devices, audit_rows, csrf, notice="", error=""):
    device_rows = "".join(
        f"<tr><td><a class='serial' href='/device/{e(d['serial'])}?back=/hr/{e(token)}/employee/{e(employee['user_id'])}'>{e(d['serial'])}</a></td>"
        f"<td>{e(d['device_name'])}</td><td>{e(d['model'])}</td><td>{owner_badge(d['asset_owner'])}</td>"
        f"<td>{status_badge(d['device_status'])}</td><td>{e(d['ul_new_serial']) or '—'}</td></tr>"
        for d in devices
    ) or '<tr><td colspan="6" class="empty-cell">该人员名下暂无设备</td></tr>'

    body = f"""
<section class="page-head">
  <div>
    <a class="back" href="/hr/{e(token)}">← 返回本站点</a>
    <h1>{e(employee['name'])}</h1>
    <p>UL {e(employee['user_id'])} · {e(site_label)} · {e(employee['location'])}</p>
  </div>
  <div>{hr_status_badge(employee['confirmation_status'])}</div>
</section>
{flash(notice, "ok")}
{flash(error, "error")}
<div class="detail-grid">
  <div class="detail-main">
    <div class="panel">
      <div class="panel-head"><h2>人员确认 <small>Employee confirmation</small></h2><span class="hint">所有修改都会记录操作人和时间</span></div>
      <form class="edit-grid" method="post" action="/hr/{e(token)}/employee/{e(employee['user_id'])}/update">
        {csrf_input({'csrf': csrf})}
        <label>姓名（Name）<input name="name" required maxlength="80" value="{e(employee['name'])}"></label>
        <label>邮箱（Email）<input name="email" maxlength="160" value="{e(employee['email'])}"></label>
        <label>员工类型（Employee Type）<input name="employee_type" maxlength="80" value="{e(employee['employee_type'])}"></label>
        <label>主管（Manager）<input name="manager" maxlength="80" value="{e(employee['manager'])}"></label>
        <label>确认状态（Confirmation Status）<select name="confirmation_status" required>{option_tags([(v, config.HR_STATUS_LABELS[v]) for v in config.HR_STATUSES], employee['confirmation_status'], None)}</select></label>
        <label class="span-2">确认备注（Confirmation Note）<textarea name="confirmation_note" rows="4" maxlength="1000" placeholder="有疑问时请写明原因">{e(employee['confirmation_note'])}</textarea></label>
        <div class="form-actions"><button class="btn primary" type="submit">保存确认</button></div>
      </form>
    </div>
    <div class="panel">
      <div class="panel-head"><h2>名下设备 <small>Devices</small></h2><span class="badge badge-neutral">{len(devices)} 台</span></div>
      <div class="table-wrap">
      <table class="data compact">
        <thead><tr><th>序列号</th><th>设备名</th><th>型号</th><th>资产归属</th><th>状态</th><th>UL 新机序列号</th></tr></thead>
        <tbody>{device_rows}</tbody>
      </table>
      </div>
    </div>
    <div class="panel">
      <div class="panel-head"><h2>人员变更历史 <small>History</small></h2></div>
      {audit_table(audit_rows)}
    </div>
  </div>
  <aside class="detail-side">
    <div class="panel">
      <div class="panel-head"><h2>名册信息 <small>Roster</small></h2></div>
      <dl class="kv">
        <dt>UL ID</dt><dd>{fmt(employee['user_id'])}</dd>
        <dt>站点 / Location</dt><dd>{fmt(employee['location'])}</dd>
        <dt>员工类型</dt><dd>{fmt(employee['employee_type'])}</dd>
        <dt>主管</dt><dd>{fmt(employee['manager'])}</dd>
        <dt>UL 批次</dt><dd>{badge(employee['ul_batch'], 'ul') if employee['ul_batch'] else '<span class="muted">未标记</span>'}</dd>
        <dt>名册原标记</dt><dd>{fmt(employee['wave_flag'])}</dd>
        <dt>确认状态</dt><dd>{hr_status_badge(employee['confirmation_status'])}</dd>
        <dt>确认人</dt><dd>{fmt(employee['confirmed_by'])}</dd>
        <dt>确认时间</dt><dd>{fmt(employee['confirmed_at'])}</dd>
      </dl>
    </div>
  </aside>
</div>
"""
    return layout(employee["name"], body, {"role": "hr", "actor": "HR", "site": site_name, "token": token}, "hr")


def hr_status_badge(value):
    tone = {"已确认": "ok", "待确认": "warn", "有疑问": "retired"}.get(value, "muted")
    return badge(value or "待确认", tone)


def audit_table(rows, compact=False):
    body_rows = []
    for row in rows:
        entity_type = row["entity_type"] if "entity_type" in row.keys() else "device"
        if entity_type == "employee":
            entity = (
                f"<a class='link' href='/employees?q={e(row['entity_id'])}'>{e(row['entity_name'])}</a>"
                f"<div class='sub'>人员 · {e(row['site'] or '—')}</div>"
            )
        elif entity_type == "allocation":
            serial = row["device_serial"] or "—"
            entity = (
                f"<span class='serial'>{e(serial)}</span>"
                f"<div class='sub'>{e(row['device_name'] or '办公电脑')} · 手工指派</div>"
            )
        elif entity_type == "lab":
            entity = (
                f"<span>{e(row['entity_name'])}</span>"
                f"<div class='sub'>实验室经理确认 · {e(row['site'] or '—')}</div>"
            )
        else:
            entity = (
                f"<a class='link' href='/device/{e(row['device_serial'])}'>{e(row['device_serial'])}</a>"
                f"<div class='sub'>{e(row['device_name'])} · {e(row['department'] or '未分配部门')}</div>"
            )
        body_rows.append(
            f"<tr><td class='nowrap'>{e(row['created_at'])}</td>"
            f"<td>{e(row['actor'])}</td>"
            f"<td>{entity}</td>"
            f"<td>{e(row['field'])}</td>"
            f"<td class='old'>{e(row['old_value']) or '—'}</td>"
            f"<td class='new'>{e(row['new_value']) or '—'}</td></tr>"
        )
    if not body_rows:
        body_rows.append('<tr><td colspan="6" class="empty-cell">暂无变更记录</td></tr>')
    return f"""
<div class="table-wrap">
<table class="data compact audit">
<thead><tr><th>时间</th><th>操作人</th><th>设备</th><th>字段</th><th>原值</th><th>新值</th></tr></thead>
<tbody>{''.join(body_rows)}</tbody>
</table>
</div>"""


def department_page(dept_name, token, rows, total, stats, filters, site_options, type_options, software_counts, batch_options=None):
    batch_options = batch_options or [(v, v) for v in config.UL_BATCH_VALUES]
    cards = "".join(
        [
            _stat_card("本部门设备 / Devices", total, ""),
            _stat_card("已填归属 / Ownership", stats["owner_filled"], ""),
            _stat_card("已填状态 / Status", stats["status_filled"], ""),
            _stat_card("软件记录 / Software", stats["software_total"], ""),
        ]
    )
    body_rows = []
    for row in rows:
        who = row["employee_name"] or row["current_user"] or "—"
        batch = row["ul_batch"] if "ul_batch" in row.keys() else ""
        sw = software_counts.get(row["serial"], 0)
        body_rows.append(
            f"""<tr>
<td><a class="serial" href="/device/{e(row['serial'])}?back=/dept/{e(token)}">{e(row['serial'])}</a><div class="sub">{e(row['device_name'])}</div></td>
<td>{e(row['model'])}</td>
<td>{e(row['device_type'])}<div class="sub">{e(row['device_category'])}</div></td>
<td>{e(row['site_name']) or '—'}</td>
<td>{e(who)}<div class="sub">{e(row['ul_id'])}</div></td>
<td>{badge(batch, 'ul') if batch else '<span class="muted">—</span>'}</td>
<td>{owner_badge(row['asset_owner'])}</td>
<td>{status_badge(row['device_status'])}</td>
<td>{domain_badge(row['eurofins_domain'])}</td>
<td class="num">{sw if sw else '0'}</td>
<td class="sub">{e(row['updated_at'] or '—')}</td>
<td><a class="btn tiny" href="/device/{e(row['serial'])}?back=/dept/{e(token)}">填写</a></td>
</tr>"""
        )
    if not body_rows:
        body_rows.append('<tr><td colspan="12" class="empty-cell">暂无设备</td></tr>')

    pager = ""
    pages = max(1, (total + config.PAGE_SIZE - 1) // config.PAGE_SIZE)
    page = int(filters.get("page", 1) or 1)
    if pages > 1:
        links = []
        for p in range(max(1, page - 2), min(pages, page + 2) + 1):
            params = {k: v for k, v in filters.items() if k != "page"}
            params["page"] = p
            links.append(f'<a class="page-btn {"current" if p == page else ""}" href="?{e(urlencode(params))}">{p}</a>')
        pager = f'<div class="pager">{ "".join(links) }<span class="muted">共 {pages} 页</span></div>'

    form = f"""
<form class="filters" method="get" action="/dept/{e(token)}">
  <input class="search" type="search" name="q" value="{e(filters.get('q',''))}" placeholder="搜索序列号 / 设备名 / 使用人">
  <select name="site_name">{option_tags(site_options, filters.get('site_name'))}</select>
  <select name="device_type">{option_tags(type_options, filters.get('device_type'))}</select>
  <select name="ul_batch">{option_tags(batch_options, filters.get('ul_batch'))}</select>
  <select name="asset_owner">{option_tags([("UL","UL"),("Eurofins","Eurofins"),("__blank__","未填写")], filters.get('asset_owner'))}</select>
  <select name="device_status">{option_tags([("使用中","使用中"),("仓库","仓库"),("已 retire","已 retire"),("__blank__","未填写")], filters.get('device_status'))}</select>
  <select name="eurofins_domain">{option_tags([("是","是"),("否","否"),("待确认","待确认")], filters.get('eurofins_domain'))}</select>
  <button class="btn primary" type="submit">筛选</button>
  <a class="btn ghost" href="/dept/{e(token)}">重置</a>
</form>"""

    body = f"""
<section class="page-head">
  <div><h1>{e(dept_name)}</h1><p>部门专属入口 / Department access · 共 {total} 台设备</p></div>
  <div class="head-actions"><span class="badge badge-ok">口令已验证</span></div>
</section>
<div class="stats">{cards}</div>
{form}
<div class="table-wrap">
<table class="data">
<thead><tr><th>序列号 / 设备名</th><th>型号</th><th>设备类型</th><th>站点</th><th>使用人</th><th>UL 批次</th><th>资产归属</th><th>状态</th><th>域</th><th class="num">软件</th><th>更新时间</th><th></th></tr></thead>
<tbody>{''.join(body_rows)}</tbody>
</table>
</div>
{pager}
<p class="hint">点击「填写」进入设备详情，可修改资产归属、设备状态、Eurofins 域、UL 新机序列号和旧机去向，并维护软件清单。所有修改都会留痕。</p>
"""
    return layout(dept_name, body, {"role": "dept", "actor": "部门", "dept": dept_name, "token": token}, "dept")


def departments_page(rows, base_url):
    body_rows = []
    for row in rows:
        url = f"{base_url}/dept/{row['token']}"
        body_rows.append(
            f"<tr><td><strong>{e(row['name'])}</strong><div class='sub'>Department</div></td>"
            f"<td class='num'>{row['device_count']}</td>"
            f"<td class='num'>{row['owner_filled']}</td>"
            f"<td class='num'>{row['status_filled']}</td>"
            f"<td><code class='link-code'>{e(url)}</code></td>"
            f"<td><button class='btn tiny copy' data-copy=\"{e(url)}\" type='button'>复制链接</button></td></tr>"
        )
    body = f"""
<section class="page-head">
  <div><h1>部门专属链接</h1><p>Department links · 每个部门一个入口，进入后只能看到并修改本部门设备</p></div>
</section>
<div class="panel">
  <div class="panel-head"><h2>链接列表 <small>Links</small></h2><span class="hint">口令统一，由管理员线下告知部门</span></div>
  <div class="table-wrap">
  <table class="data">
    <thead><tr><th>部门 / Department</th><th class="num">设备数</th><th class="num">已填归属</th><th class="num">已填状态</th><th>专属链接</th><th></th></tr></thead>
    <tbody>{''.join(body_rows)}</tbody>
  </table>
  </div>
</div>
<script>
document.querySelectorAll('.copy').forEach(function(btn){{
  btn.addEventListener('click', function(){{
    navigator.clipboard.writeText(btn.dataset.copy).then(function(){{
      var old = btn.textContent; btn.textContent = '已复制'; setTimeout(function(){{ btn.textContent = old; }}, 1200);
    }});
  }});
}});
</script>
"""
    return layout("部门链接", body, {"role": "admin", "actor": "管理员"}, "departments")


def wave0_page(wave, batches):
    dept_rows = "".join(
        f"<tr><td>{e(row['department'])}</td><td class='num'>{row['people']}</td>"
        f"<td class='num'>{row['devices']}</td><td class='num'>{row['processed']}</td>"
        f"<td class='num warn-text'><strong>{row['unprocessed']}</strong></td>"
        f"<td><a class='link' href='/devices?ul_batch={e(wave['batch'])}&unprocessed=1&department={e(row['department'])}'>筛选未处理</a></td></tr>"
        for row in wave["dept_rows"]
    ) or '<tr><td colspan="6" class="empty-cell">暂无数据</td></tr>'
    site_rows = "".join(
        f"<tr><td>{e(row['site_name'])}</td><td class='num'>{row['roster_people']}</td>"
        f"<td class='num'>{row['stock']}</td><td class='num'>{row['not_replaced']}</td>"
        f"<td class='num'>{row['wave_devices']}</td>"
        f"<td class='num warn-text'>{row['missing_people']}</td></tr>"
        for row in wave["site_rows"]
    ) or '<tr><td colspan="6" class="empty-cell">暂无数据</td></tr>'
    missing_rows = "".join(
        f"<tr><td>{e(row['user_id'])}</td><td>{e(row['name'])}</td><td>{e(row['email'])}</td>"
        f"<td>{e(row['manager'])}</td><td>{e(row['location'])}</td><td>{e(row['wave_flag'])}</td>"
        f"<td><a class='link' href='/devices?q={e(row['user_id'])}'>查台账</a></td></tr>"
        for row in wave["missing_rows"]
    ) or '<tr><td colspan="7" class="empty-cell">没有需要补录的人员</td></tr>'

    body = f"""
<section class="page-head">
  <div><h1>{e(wave['batch'])} 人员统计</h1><p>仅作为人员批次标记用于筛选和统计，不自动修改任何设备状态</p></div>
  <div class="head-actions"><a class="btn" href="/wave2">返回 Wave2 待发名单</a></div>
</section>
<div class="stats">
  {_stat_card("名册标记人数 / Marked", wave['people'], "名册 Wave0 = Yes")}
  {_stat_card("台账有设备 / With device", wave['with_device'], f"无设备 {wave['missing']} 人")}
  {_stat_card("名下 Eurofins 设备 / Devices", wave['devices'], f"已 retire {wave['processed']} 台")}
  {_stat_card("未处理 / Not retired", wave['unprocessed'], "按部门填写的设备状态统计")}
</div>
<div class="grid-2">
  <div class="panel">
    <div class="panel-head"><h2>按部门 <small>By department</small></h2></div>
    <table class="data compact">
      <thead><tr><th>部门</th><th class="num">人数</th><th class="num">Eurofins 设备</th><th class="num">已 retire</th><th class="num">未处理</th><th></th></tr></thead>
      <tbody>{dept_rows}</tbody>
    </table>
  </div>
  <div class="panel">
    <div class="panel-head"><h2>站点对账 <small>Site reconciliation</small></h2></div>
    <table class="data compact">
      <thead><tr><th>站点</th><th class="num">名册 {e(wave['batch'])} 人数</th><th class="num">站点库存总数</th><th class="num">未更换库存</th><th class="num">名下 Eurofins 设备</th><th class="num">无设备人数</th></tr></thead>
      <tbody>{site_rows}</tbody>
    </table>
    <p class="hint">名册人数按员工 Location 统计；库存总数按设备台账站点统计。两者口径不同，系统按实际数据展示，不做人工修正。</p>
  </div>
</div>
<div class="panel">
  <div class="panel-head"><h2>名册标记 {e(wave['batch'])} 但台账无设备 <small>Missing from ledger</small></h2><span class="badge badge-warn">{len(wave['missing_rows'])} 人</span></div>
  <table class="data compact">
    <thead><tr><th>UL ID</th><th>姓名</th><th>邮箱</th><th>主管</th><th>站点</th><th>名册原标记</th><th></th></tr></thead>
    <tbody>{missing_rows}</tbody>
  </table>
  <p class="hint">这份名单用于补录，不改变任何设备状态。</p>
</div>
"""
    return layout(f"{wave['batch']} 统计", body, {"role": "admin", "actor": "管理员"}, "wave0")


def wave2_page(rows, total, page, pages, filters, sites, departments, counts):
    def signal(value, yes_text="是", no_text="否"):
        return badge(yes_text, "ok") if value else badge(no_text, "muted")

    def verdict_badge(value):
        tone = {"已拿 UL": "ok", "尚未拿到": "warn", "待确认": "retired"}.get(value, "neutral")
        return badge(value, tone)

    body_rows = []
    for row in rows:
        if row["eurofins"]:
            items = []
            for d in row["eurofins"]:
                items.append(
                    f"<li><a class='serial' href='/device/{e(d['serial'])}'>{e(d['serial'])}</a>"
                    f" · {e(d['model'])} · {e(d['department']) or '未分配部门'} · "
                    f"{status_badge(d['device_status'] or '未填写')}"
                    f"{' · 新机 ' + e(d['ul_new_serial']) if d['ul_new_serial'] else ''}</li>"
                )
            device_html = (
                f"<details><summary>{len(row['eurofins'])} 台 Eurofins 设备</summary>"
                f"<ul class='device-list'>{''.join(items)}</ul></details>"
            )
        else:
            device_html = '<span class="muted">无 Eurofins 设备</span>'
        body_rows.append(
            f"""<tr>
<td><strong>{e(row['name'])}</strong><div class="sub">UL {e(row['user_id'])} · {e(row['email'])}</div></td>
<td>{e(row['department'])}</td>
<td>{e(row['site'] or '—')}<div class="sub">{e(row['location'])}</div></td>
<td>{device_html}</td>
<td>{signal(row['sig_batch'], 'Wave0 是', 'Wave0 否')}</td>
<td>{signal(row['sig_new'], '有', '无')}</td>
<td>{verdict_badge(row['status'])}</td>
<td><a class="link" href="/devices?q={e(row['user_id'])}">设备台账</a></td>
</tr>"""
        )
    if not body_rows:
        body_rows.append('<tr><td colspan="8" class="empty-cell">没有符合条件的人员</td></tr>')

    def tab(status, label, count):
        active = "active" if (filters.get("status", "not_received") == status) else ""
        params = {k: v for k, v in filters.items() if k not in ("status", "page")}
        params["status"] = status
        return f'<a class="tab {active}" href="/wave2?{e(urlencode(params))}">{e(label)}<strong>{count}</strong></a>'

    pager = ""
    if pages > 1:
        links = []
        for p in range(max(1, page - 2), min(pages, page + 2) + 1):
            params = {k: v for k, v in filters.items() if k != "page"}
            params["page"] = p
            links.append(f'<a class="page-btn {"current" if p == page else ""}" href="?{e(urlencode(params))}">{p}</a>')
        pager = f'<div class="pager">{ "".join(links) }<span class="muted">共 {pages} 页</span></div>'

    export_params = {k: v for k, v in filters.items() if k != "page"}
    body = f"""
<section class="page-head">
  <div>
    <h1>Wave2 待发名单</h1>
    <p>以 284 人名册为准 · 查看谁还没有拿到 UL 办公电脑 · 三个信号不一致时只标记、不自动裁定</p>
  </div>
  <div class="head-actions"><a class="btn primary" href="/wave2/export.csv?{e(urlencode(export_params))}">导出当前名单 CSV</a></div>
</section>
<div class="stats">
  {_stat_card("名册人数 / Employees", counts['total'], "284 人名册为准")}
  {_stat_card("尚未拿到 / Not received", counts['not_received'], "名册未标记且无新机序列号")}
  {_stat_card("待确认 / Pending", counts['pending'], "名册未标记但已填新机序列号")}
  {_stat_card("已拿 UL / Received", counts['received'], "名册 Wave0 为是")}
</div>
<div class="tabs">
  {tab("not_received", "尚未拿到", counts['not_received'])}
  {tab("pending", "待确认", counts['pending'])}
  {tab("received", "已拿 UL", counts['received'])}
  {tab("all", "全部", counts['total'])}
</div>
<form class="filters" method="get" action="/wave2">
  <input type="hidden" name="status" value="{e(filters.get('status','not_received'))}">
  <input class="search" type="search" name="q" value="{e(filters.get('q',''))}" placeholder="搜索姓名 / 邮箱 / UL ID / 主管">
  <select name="site">{option_tags([(x,x) for x in sites], filters.get('site'))}</select>
  <select name="department">{option_tags([(x,x) for x in departments], filters.get('department'))}</select>
  <button class="btn primary" type="submit">筛选</button>
  <a class="btn ghost" href="/wave2">重置</a>
</form>
<div class="table-wrap">
<table class="data">
<thead><tr>
<th>姓名 / UL ID</th><th>部门</th><th>站点</th><th>名下 Eurofins 设备</th><th>名册 Wave0</th><th>UL 新机序列号</th><th>判定</th><th></th>
</tr></thead>
<tbody>{''.join(body_rows)}</tbody>
</table>
</div>
{pager}
<p class="hint">判定规则：名册 Wave0 为是即视为已拿到 UL 办公电脑；部门填写的 UL 新机序列号作为佐证。名册为否但填写了新机序列号时标为“待确认”，不自动裁定。名单默认展示“尚未拿到”。304 台台账全部为 Eurofins 资产，I / O 开头不是 UL 机器。</p>
"""
    return layout("Wave2 待发名单", body, {"role": "admin", "actor": "管理员"}, "wave2")


LAB_RESULT_LABELS = {
    "has_pc": "有独立办公电脑",
    "no_pc": "确认没有独立办公电脑",
    "ledger_error": "台账有误，实际有办公电脑",
    "shared": "该员工没有欧陆的独立办公电脑",
}


def lab_admin_page(rows, totals, base_url):
    pct = round(totals["confirmed"] * 100 / totals["total"]) if totals["total"] else 0
    body_rows = []
    for row in rows:
        site_pct = round(row["confirmed"] * 100 / row["total"]) if row["total"] else 0
        url = f"{base_url}/lab/{row['token']}"
        body_rows.append(
            f"<tr><td><strong>{e(row['label'])}</strong><div class='sub'>{e(row['name'])}</div></td>"
            f"<td class='num'>{row['total']}</td>"
            f"<td class='num'>{badge(str(row['confirmed']), 'ok')}</td>"
            f"<td class='num'>{badge(str(row['pending']), 'warn')}</td>"
            f"<td><div class='bar'><i style='width:{site_pct}%'></i></div><div class='sub'>{site_pct}%</div></td>"
            f"<td><code class='link-code'>{e(url)}</code><br>"
            f"<button class='btn tiny copy' data-copy=\"{e(url)}\" type='button'>复制链接</button></td></tr>"
        )
    body = f"""
<section class="page-head">
  <div><h1>Site 实验室经理确认</h1><p>Lab manager review · 三个站点各一条专属链接，按人员逐人确认办公电脑实际情况</p></div>
</section>
<div class="stats">
  {_stat_card("站点人员 / People", totals['total'], "三个站点合计")}
  {_stat_card("已确认 / Confirmed", totals['confirmed'], "")}
  {_stat_card("未确认 / Pending", totals['pending'], "")}
  {_stat_card("完成率 / Completion", f"{pct}%", "按人数计算")}
</div>
<div class="panel">
  <div class="panel-head"><h2>站点进度 <small>Site progress</small></h2><span class="hint">链接可直接发给对应站点实验室经理</span></div>
  <div class="table-wrap">
  <table class="data">
    <thead><tr><th>站点 / Site</th><th class="num">人员</th><th class="num">已确认</th><th class="num">未确认</th><th>进度</th><th>专属链接</th></tr></thead>
    <tbody>{''.join(body_rows)}</tbody>
  </table>
  </div>
</div>
<script>
document.querySelectorAll('.copy').forEach(function(btn){{
  btn.addEventListener('click', function(){{
    navigator.clipboard.writeText(btn.dataset.copy).then(function(){{
      var old = btn.textContent; btn.textContent = '已复制'; setTimeout(function(){{ btn.textContent = old; }}, 1200);
    }});
  }});
}});
</script>
"""
    return layout("实验室经理确认", body, {"role": "admin", "actor": "管理员"}, "lab")


def summary_page(rows, filters, site_stats, distribution, site_options, session):
    ul_labels = {
        "with_machine": "已发放 · 机器号/序列号",
        "batch_only": "已发放 · 待录机器信息",
        "none": "未发放",
    }

    site_rows = "".join(
        f"<tr><td><strong>{e(stat['label'])}</strong></td>"
        f"<td class='num'>{stat['confirmed']} / {stat['total']}</td>"
        f"<td class='num'>{stat['pct']}%</td>"
        f"<td><div class='bar'><i style='width:{stat['pct']}%'></i></div></td></tr>"
        for stat in site_stats
    )

    dist_cards = "".join(
        [
            _stat_card("有独立电脑 / Own PC", distribution["has_pc"]),
            _stat_card("台账有误，实际有电脑 / Ledger error", distribution["ledger_error"]),
            _stat_card("无独立电脑 / No PC", distribution["no_pc"]),
            _stat_card("该员工没有欧陆的独立办公电脑", distribution["shared"]),
        ]
    )

    body_rows = []
    for row in rows:
        ul_status = row["ul_status"]
        ul_tone = "ok" if ul_status in ("with_machine", "batch_only") else "muted"
        ul_html = badge("已发放" if ul_tone == "ok" else "未发放", ul_tone)
        ul_detail = ul_labels.get(ul_status, "未发放")
        if ul_status == "with_machine":
            ul_detail = "机器号/序列号"
        elif ul_status == "batch_only":
            ul_detail = "待录机器信息"
        ul_html += f"<div class='sub'>{e(ul_detail)}</div>"
        office_html = (
            e(row["office_text"]) if row["office_text"] else '<span class="muted">—</span>'
        )
        state_html = (
            badge("已确认", "ok") if row["confirmed"] else badge("未确认", "warn")
        )
        result_html = (
            e(row["result_label"]) if row["result_label"] else '<span class="muted">—</span>'
        )
        if row["confirmed"] and row["site_mismatch"]:
            result_html += " " + badge("站点前缀不一致", "warn")
        dept_html = (
            e(row["department"]) if row["department"] else '<span class="muted">—</span>'
        )
        batch_html = (
            badge(row["ul_batch"], "ul") if row["ul_batch"] else '<span class="muted">—</span>'
        )
        primary_html = (
            e(row["confirmed_machines"]) if row["confirmed_machines"] else '<span class="muted">—</span>'
        )
        confirmer_html = (
            e(row["confirmer"]) if row["confirmer"] else '<span class="muted">—</span>'
        )
        time_html = (
            e(row["confirmed_at"]) if row["confirmed_at"] else '<span class="muted">—</span>'
        )
        note_html = e(row["note"]) if row["note"] else '<span class="muted">—</span>'
        body_rows.append(
            f"<tr><td><strong>{e(row['name'])}</strong></td>"
            f"<td>{e(row['user_id'])}</td>"
            f"<td>{dept_html}</td>"
            f"<td>{e(row['site_label'])}</td>"
            f"<td>{batch_html}</td>"
            f"<td>{ul_html}</td>"
            f"<td>{office_html}</td>"
            f"<td>{state_html}</td>"
            f"<td>{result_html}</td>"
            f"<td>{primary_html}</td>"
            f"<td>{confirmer_html}</td>"
            f"<td>{time_html}</td>"
            f"<td>{note_html}</td></tr>"
        )
    if not body_rows:
        body_rows.append('<tr><td colspan="13" class="empty-cell">没有符合条件的人员</td></tr>')

    export_params = {key: value for key, value in filters.items() if value}
    export_query = ("?" + urlencode(export_params)) if export_params else ""
    body = f"""
<section class="page-head">
  <div><h1>确认信息汇总</h1><p>三个站点统一查看 · 正式人员（测试账号不计入）</p></div>
  <div class="head-actions"><a class="btn primary" href="/summary/export.csv{e(export_query)}">导出当前视图 CSV</a></div>
</section>
<div class="stats">{dist_cards}</div>
<div class="panel">
  <div class="panel-head"><h2>站点确认进度 <small>Site progress</small></h2></div>
  <div class="table-wrap">
  <table class="data compact">
    <thead><tr><th>站点</th><th class="num">已确认 / 总数</th><th class="num">完成率</th><th>进度</th></tr></thead>
    <tbody>{site_rows}</tbody>
  </table>
  </div>
</div>
<form class="filters" method="get" action="/summary">
  <input class="search" type="search" name="q" value="{e(filters.get('q', ''))}" placeholder="搜索姓名 / UL ID">
  <select name="site">{option_tags(site_options, filters.get('site'), "全部站点")}</select>
  <select name="status">{option_tags([("all", "确认状态：全部"), ("confirmed", "已确认"), ("unconfirmed", "未确认")], filters.get('status') or 'all', None)}</select>
  <select name="ul_status">{option_tags([("all", "UL 电脑：全部"), ("received", "已发放"), ("not_received", "未发放")], filters.get('ul_status') or 'all', None)}</select>
  <button class="btn primary" type="submit">筛选</button>
  <a class="btn ghost" href="/summary">重置</a>
</form>
<div class="result-line">当前筛选结果：<strong>{len(rows)}</strong> 人</div>
<div class="table-wrap">
<table class="data">
<thead><tr>
<th>姓名</th><th>UL ID</th><th>部门</th><th>站点</th><th>UL 批次</th><th>UL 电脑</th><th>Eurofins 办公电脑</th><th>确认状态</th><th>确认结果</th><th>确认的办公电脑</th><th>确认人</th><th>确认时间</th><th>备注</th>
</tr></thead>
<tbody>{''.join(body_rows)}</tbody>
</table>
</div>"""
    return layout("确认信息汇总", body, session, "summary")


def lab_operator_page(site_label, token, session, current="", next_url="", error=""):
    days = config.LAB_OPERATOR_MAX_AGE // 86400
    body = f"""
<section class="page-head">
  <div><h1>{e(site_label)} · 操作人</h1><p>实验室经理确认 · 填写一次，之后本浏览器的确认、修改和撤销都记录为该姓名</p></div>
</section>
{flash(error, "error")}
<section class="login-shell">
  <div class="login-card">
    <div class="login-head">
      <span class="logo big">EE</span>
      <div><h1>操作人姓名</h1><p>{e(site_label)} · 实验室经理确认</p></div>
    </div>
    <form method="post" action="/lab/{e(token)}/operator">
      {csrf_input(session)}
      <input type="hidden" name="next" value="{e(next_url)}">
      <label>操作人姓名（Operator name）
        <input name="name" required maxlength="60" autofocus value="{e(current)}" placeholder="例如：张三 / Zhang San">
      </label>
      <button class="btn primary wide" type="submit">保存并进入</button>
    </form>
    <p class="hint">姓名保存在本浏览器 cookie（{e(config.LAB_OPERATOR_COOKIE)}，有效期 {days} 天，仅用于 /lab 页面）。换人时点击页面右上角「切换操作人」重新填写即可。</p>
  </div>
</section>"""
    return layout("操作人", body, session, "")


def lab_site_page(site_label, site_name, token, rows, total, confirmed, filters, session, operator, notice="", error=""):
    pending = total - confirmed
    pct = round(confirmed * 100 / total) if total else 0
    site_prefix = {
        "上海 ( 陈行公路2168)": "PTCN002",
        "Shenzhen (Dabao)": "PTCN005",
        "Shanghai ( Jintang)": "PTCN019",
    }.get(site_name, "")

    def source_badge(value):
        tone = {"AD导出": "ul", "旧台账": "warn", "两边一致": "ok", "手工指派": "warn"}.get(value, "muted")
        return badge(value, tone)

    table_rows = []
    dialogs = []
    for item in rows:
        employee = item["employee"]
        is_test = bool(employee["is_test"]) if "is_test" in employee.keys() else False
        allocation = item["allocation"]
        confirmation = item["confirmation"]
        office = allocation["office"] if allocation else []
        system_status = allocation["status"] if allocation else "未分配"
        has_system = bool(office)
        uid = employee["user_id"]

        if office:
            system_items = "".join(
                f"<li><strong>{e(machine['hostname'])}</strong> · "
                f"<span class='serial'>{e(machine['serial'] or '无序列号')}</span> · "
                f"{status_badge(machine['status'] or '未填写')} · {source_badge(machine['source'])}</li>"
                for machine in office
            )
            system_html = f"<ul class='device-list'>{system_items}</ul>"
        else:
            system_html = '<div class="muted">系统当前认定：未分配办公电脑</div>'
        if allocation and allocation["non_office"]:
            names = "、".join(e(device["device_name"]) for device in allocation["non_office"])
            system_html += f"<div class='sub'>另有 {len(allocation['non_office'])} 台非办公机：{names}</div>"

        prefill = []
        if confirmation is not None:
            prefill = [dict(machine) for machine in item["saved_machines"]]
        elif office:
            prefill = [
                {"hostname": machine["hostname"], "serial": machine["serial"], "primary": index == 0}
                for index, machine in enumerate(office)
            ]
        prefill = prefill[:8]
        if prefill and not any(slot.get("primary") for slot in prefill):
            prefill[0]["primary"] = True

        row_html = []
        for index, slot in enumerate(prefill):
            key = f"m{index}"
            checked = " checked" if slot.get("primary") else ""
            row_html.append(
                f"<div class='lab-machine'>"
                f"<input type='hidden' name='machine_key' value='{key}'>"
                f"<input name='machine_host' placeholder='办公电脑机器名' value='{e(slot.get('hostname', ''))}'>"
                f"<input name='machine_serial' placeholder='序列号' value='{e(slot.get('serial', ''))}'>"
                f"<label class='lab-primary'><input type='radio' name='machine_primary' value='{key}'{checked}> 主力</label>"
                f"<button type='button' class='btn tiny ghost lab-remove'>删除</button>"
                f"</div>"
            )
        machine_html = "".join(row_html)

        saved_result = confirmation["result"] if confirmation is not None else ""
        if has_system:
            has_checked = " checked" if saved_result == "has_pc" or not saved_result else ""
            none_checked = " checked" if saved_result == "no_pc" else ""
            choices = (
                f"<label class='lab-choice'><input type='radio' name='result' value='has_pc'{has_checked}> 有独立办公电脑</label>"
                f"<label class='lab-choice'><input type='radio' name='result' value='no_pc'{none_checked}> 确认没有独立办公电脑</label>"
            )
        else:
            ledger_checked = " checked" if saved_result == "ledger_error" else ""
            shared_checked = " checked" if saved_result == "shared" else ""
            choices = (
                f"<label class='lab-choice'><input type='radio' name='result' value='ledger_error'{ledger_checked}> 台账有误，实际有办公电脑</label>"
                f"<label class='lab-choice'><input type='radio' name='result' value='shared'{shared_checked}> 该员工没有欧陆的独立办公电脑</label>"
            )

        if confirmation is not None:
            saved_machine_text = "、".join(
                (machine.get("hostname") or machine.get("serial") or "") +
                ("（主力）" if machine.get("primary") else "")
                for machine in item["saved_machines"]
            ) or "—"
            saved_html = (
                f"<div class='lab-saved'>{badge('已确认', 'ok')} "
                f"{e(confirmation['confirmer'])} · {e(confirmation['updated_at'])}"
                f"<div class='sub'>{e(LAB_RESULT_LABELS.get(confirmation['result'], confirmation['result']))}"
                f" · {e(saved_machine_text)}"
                + (f" · 备注：{e(confirmation['note'])}" if confirmation["note"] else "")
                + "</div></div>"
            )
        else:
            saved_html = f"<div class='lab-saved'>{badge('未确认', 'warn')}</div>"

        note_value = confirmation["note"] if confirmation is not None else ""
        dept = (allocation or {}).get("department") if allocation else ""
        machine_names = "、".join(
            (machine["hostname"] or machine["serial"] or "—") for machine in office
        ) or "—"
        count_badge = (" " + badge(f"{len(office)} 台", "neutral")) if len(office) > 1 else ""
        confirmed_machines = []
        if confirmation is not None and confirmation["result"] in ("has_pc", "ledger_error"):
            confirmed_machines = item["saved_machines"]
        confirmed_parts = []
        for machine in confirmed_machines:
            text = machine.get("hostname") or machine.get("serial") or ""
            if len(confirmed_machines) > 1 and machine.get("primary"):
                text += "（主力）"
            if text:
                confirmed_parts.append(e(text))
        confirmed_html = (
            "、".join(confirmed_parts)
            if confirmed_parts
            else '<span class="muted">—</span>'
        )
        ul_devices = allocation["ul_devices"] if allocation else []
        if ul_devices:
            ul_parts = []
            for device in ul_devices:
                text = device["name"] or "机器名未录入"
                if device["serial"]:
                    text += " · " + device["serial"]
                ul_parts.append(e(text))
            ul_cell = badge("已发放", "ok") + f"<div class='sub'>{'、'.join(ul_parts)}</div>"
        elif allocation and allocation["ul_batch"]:
            ul_cell = badge("已发放", "ok") + "<div class='sub'>待录机器信息</div>"
        else:
            ul_cell = badge("未发放", "muted")
        alloc_tone = {
            "已分配办公电脑": "ok",
            "未分配": "warn",
            "仅持有非办公机": "neutral",
        }.get(system_status, "muted")
        dept_html = e(dept) if dept else '<span class="muted">—</span>'
        if confirmation is not None:
            confirm_cell = (
                badge("已确认", "ok")
                + f"<div class='sub'>{e(LAB_RESULT_LABELS.get(confirmation['result'], confirmation['result']))}</div>"
            )
            action_label = "修改"
        else:
            confirm_cell = badge("未确认", "warn")
            action_label = "确认"
        action_html = (
            f"<button class='btn tiny' type='button' "
            f"onclick=\"document.getElementById('modal-{e(uid)}').showModal()\">{action_label}</button>"
        )
        if confirmation is not None:
            next_params = {
                key: value
                for key, value in filters.items()
                if value and key in ("status", "alloc", "ul_status", "q")
            }
            next_url = f"/lab/{token}" + (
                ("?" + urlencode(next_params)) if next_params else ""
            )
            action_html += (
                f"<form method='post' action='/lab/{e(token)}/revoke' class='lab-revoke' "
                "onsubmit=\"return confirm('确认撤销该人员的确认？撤销后该人员将回到未确认状态。')\">"
                + csrf_input(session)
                + f"<input type='hidden' name='user_id' value='{e(uid)}'>"
                + f"<input type='hidden' name='next' value='{e(next_url)}'>"
                + "<button class='btn tiny danger' type='submit'>撤销确认</button>"
                + "</form>"
            )
        name_cell = f"<strong>{e(employee['name'])}</strong>" + (
            " " + badge("测试", "warn") if is_test else ""
        )
        uid_display = '<span class="muted">—</span>' if is_test else e(uid)
        table_rows.append(
            f"<tr><td>{name_cell}</td>"
            f"<td>{uid_display}</td>"
            f"<td>{dept_html}</td>"
            f"<td>{e(machine_names)}{count_badge}</td>"
            f"<td>{confirmed_html}</td>"
            f"<td>{ul_cell}</td>"
            f"<td>{badge(system_status, alloc_tone)}</td>"
            f"<td>{confirm_cell}</td>"
            f"<td>{action_html}</td></tr>"
        )
        dialogs.append(
            f"<dialog class='lab-modal' id='modal-{e(uid)}'>"
            f"<div class='lab-modal-head'><strong>{name_cell} · UL {uid_display}</strong>"
            f"<button class='btn ghost' type='button' onclick=\"this.closest('dialog').close()\">关闭</button></div>"
            f"<form method='post' action='/lab/{e(token)}/save' class='lab-form' data-uid='{e(uid)}' data-site-prefix='{e(site_prefix)}'>"
            f"{csrf_input(session)}"
            f"<input type='hidden' name='user_id' value='{e(uid)}'>"
            f"<div class='lab-card-head'><div class='sub'>UL {uid_display} · {e(employee['email'])} · {e(employee['location'])}"
            + (f" · {e(dept)}" if dept else "") +
            f"</div><div>{badge(system_status, alloc_tone)}</div></div>"
            f"<div class='lab-system'><div class='sub'>系统当前认定</div>{system_html}</div>"
            f"{saved_html}"
            f"<div class='lab-choices'>{choices}</div>"
            f"<div class='lab-ignore-warning' hidden>选择“确认没有独立办公电脑”或“该员工没有欧陆的独立办公电脑”后，已添加的机器记录将被忽略并在保存时清空；系统认定的机器仅作只读展示，不计入确认结果。</div>"
            f"<div class='lab-machines'><div class='sub'>办公电脑机器名（可多台；选择后两项时可不填）</div>"
            f"<div id='machines-{e(uid)}'>{machine_html}</div>"
            f"<button type='button' class='btn tiny lab-add' data-target='machines-{e(uid)}' data-uid='{e(uid)}'>+ 添加机器</button>"
            f"</div>"
            f"<textarea name='note' rows='2' placeholder='备注（可选）'>{e(note_value)}</textarea>"
            f"<div class='lab-form-error' hidden></div>"
            f"<div class='lab-actions'><span class='sub'>操作人：{e(operator)}</span>"
            f"<button class='btn primary' type='submit'>保存确认</button>"
            f"<button class='btn ghost' type='button' onclick=\"this.closest('dialog').close()\">取消</button></div>"
            f"</form></dialog>"
        )

    status_filter = filters.get("status", "") or ""
    alloc_filter = filters.get("alloc", "") or ""
    ul_filter = filters.get("ul_status", "") or ""
    q_filter = filters.get("q", "") or ""
    export_params = {key: value for key, value in filters.items() if value}
    export_query = ("?" + urlencode(export_params)) if export_params else ""
    export_test_query = "?" + urlencode({**export_params, "include_test": "1"})
    operator_params = {
        key: value
        for key, value in filters.items()
        if value and key in ("status", "alloc", "ul_status", "q")
    }
    current_path = f"/lab/{token}" + (
        ("?" + urlencode(operator_params)) if operator_params else ""
    )
    operator_url = f"/lab/{token}/operator?{urlencode({'next': current_path})}"
    filter_form = f"""
<form class="filters" method="get" action="/lab/{e(token)}">
  <input class="search" type="search" name="q" value="{e(q_filter)}" placeholder="搜索姓名 / 邮箱 / UL ID">
  <select name="ul_status">{option_tags([("received", "已发放"), ("not_received", "未发放")], ul_filter, "UL 电脑：全部")}</select>
  <select name="status">{option_tags([("confirmed", "已确认"), ("pending", "未确认")], status_filter, "确认状态：全部")}</select>
  <select name="alloc">{option_tags([("assigned", "已分配"), ("unassigned", "未分配"), ("nonoffice", "仅非办公机")], alloc_filter, "Eurofins 电脑：全部")}</select>
  <button class="btn primary" type="submit">筛选</button>
  <a class="btn ghost" href="/lab/{e(token)}">重置</a>
</form>
<div class="result-line">当前筛选结果：<strong>{len(rows)}</strong> 人</div>"""

    body = f"""
<section class="page-head">
  <div><h1>{e(site_label)} · 实验室经理确认</h1><p>{e(site_name)} · 按人员逐人确认办公电脑实际情况</p></div>
  <div class="head-actions"><span class="lab-operator">当前操作人：<strong>{e(operator)}</strong> · <a class="link" href="{e(operator_url)}">切换操作人</a></span>
  <a class="btn" href="/lab/{e(token)}/export.csv{e(export_query)}">导出本站结果 CSV</a>
  <a class="btn ghost" href="/lab/{e(token)}/export.csv{e(export_test_query)}">导出（含测试）</a></div>
</section>
{flash(notice, "ok")}{flash(error, "error")}
<p class="lab-definition">办公电脑指以 PTCN 开头、已加入 Eurofins 域的电脑；I/O 开头的实验室仪器电脑不计入办公电脑。</p>
<div class="panel">
  <div class="panel-head"><h2>确认进度 <small>Progress</small></h2><strong>{confirmed} / {total}</strong></div>
  <div class="bar"><i style="width:{pct}%"></i></div>
  <div class="sub">已确认 {confirmed} 人 · 未确认 {pending} 人 · 完成率 {pct}% · 测试账号不计入进度和正式导出</div>
</div>
{filter_form}
<div class="table-wrap">
<table class="data lab-table">
<thead><tr>
<th>姓名</th><th>UL ID</th><th>部门</th><th>系统认定办公电脑</th><th>确认的办公电脑</th><th>UL 电脑</th><th>分配状态</th><th>确认状态</th><th>操作</th>
</tr></thead>
<tbody>{''.join(table_rows) or '<tr><td colspan="9" class="empty-cell">没有符合条件的人员</td></tr>'}</tbody>
</table>
</div>
{''.join(dialogs)}
"""
    body += """
<script>
(function () {
  var counters = {};
  function bindRemove(row) {
    var button = row.querySelector('.lab-remove');
    if (button) {
      button.addEventListener('click', function (event) {
        event.preventDefault();
        event.stopPropagation();
        row.remove();
      });
    }
  }
  document.querySelectorAll('.lab-machine').forEach(bindRemove);
  document.querySelectorAll('.lab-add').forEach(function (button) {
    button.addEventListener('click', function () {
      var box = document.getElementById(button.dataset.target);
      var uid = button.dataset.uid;
      counters[uid] = (counters[uid] || 0) + 1;
      var key = 'n' + uid + '_' + counters[uid];
      var row = document.createElement('div');
      row.className = 'lab-machine';
      row.innerHTML = '<input type="hidden" name="machine_key" value="' + key + '">' +
        '<input name="machine_host" placeholder="办公电脑机器名">' +
        '<input name="machine_serial" placeholder="序列号">' +
        '<label class="lab-primary"><input type="radio" name="machine_primary" value="' + key + '"> 主力</label>' +
        '<button type="button" class="btn tiny ghost lab-remove">删除</button>';
      box.appendChild(row);
      bindRemove(row);
    });
  });
  document.querySelectorAll('.lab-form').forEach(function (form) {
    var warning = form.querySelector('.lab-ignore-warning');
    var errorBox = form.querySelector('.lab-form-error');
    var machineWrap = form.querySelector('.lab-machines');
    var noteInput = form.querySelector("textarea[name='note']");
    var initialMachines = machineWrap ? machineWrap.innerHTML : '';
    var initialNote = noteInput ? noteInput.value : '';
    var initialResults = {};
    form.querySelectorAll("input[name='result']").forEach(function (radio) {
      initialResults[radio.value] = radio.checked;
    });
    function selected() {
      var checked = form.querySelector("input[name='result']:checked");
      return checked ? checked.value : '';
    }
    function showError(message) {
      if (!errorBox) { return; }
      errorBox.textContent = message;
      errorBox.hidden = false;
      errorBox.scrollIntoView({ block: 'center' });
    }
    function updateMode() {
      var value = selected();
      var ignore = value === 'no_pc' || value === 'shared';
      if (machineWrap) { machineWrap.hidden = ignore; }
      if (warning) { warning.hidden = !ignore; }
      if (errorBox) { errorBox.hidden = true; errorBox.textContent = ''; }
    }
    function restoreDraft() {
      if (machineWrap) {
        machineWrap.innerHTML = initialMachines;
        machineWrap.querySelectorAll('.lab-machine').forEach(bindRemove);
      }
      if (noteInput) { noteInput.value = initialNote; }
      form.querySelectorAll("input[name='result']").forEach(function (radio) {
        radio.checked = !!initialResults[radio.value];
      });
      updateMode();
    }
    form.querySelectorAll("input[name='result']").forEach(function (radio) {
      radio.addEventListener('change', updateMode);
    });
    form.addEventListener('keydown', function (event) {
      if (event.key !== 'Enter') { return; }
      if (event.target.tagName === 'TEXTAREA') { return; }
      if (event.target.type === 'submit' || event.target.type === 'button') { return; }
      event.preventDefault();
    });
    form.addEventListener('submit', function (event) {
      var value = selected();
      if (!value) {
        event.preventDefault();
        showError('请选择一项确认结果。');
        return;
      }
      if (value === 'no_pc' || value === 'shared') {
        form.querySelectorAll('.lab-machine').forEach(function (row) { row.remove(); });
        return;
      }
      var hosts = [];
      var anyCount = 0;
      form.querySelectorAll('.lab-machine').forEach(function (row) {
        var hostInput = row.querySelector("input[name='machine_host']");
        var serialInput = row.querySelector("input[name='machine_serial']");
        var host = hostInput ? hostInput.value.trim() : '';
        var serial = serialInput ? serialInput.value.trim() : '';
        if (host) { hosts.push(host); }
        if (host || serial) { anyCount += 1; }
      });
      if (value === 'ledger_error' && hosts.length === 0) {
        event.preventDefault();
        showError('选择「台账有误，实际有办公电脑」时，必须至少填写一台办公电脑的机器名。');
        return;
      }
      if (value === 'has_pc' && anyCount === 0) {
        event.preventDefault();
        showError('选择「有独立办公电脑」时，至少填写一台办公电脑的机器名或序列号。');
        return;
      }
      for (var index = 0; index < hosts.length; index++) {
        if (!/^PTCN/i.test(hosts[index])) {
          event.preventDefault();
          showError('办公电脑机器名需以 PTCN 开头，实验室非管理电脑（I/O 开头）不计入办公电脑。');
          return;
        }
      }
      var sitePrefix = (form.dataset.sitePrefix || '').toUpperCase();
      if (sitePrefix) {
        var mismatch = hosts.filter(function (host) {
          return host.toUpperCase().indexOf(sitePrefix) !== 0;
        });
        if (mismatch.length && !confirm('机器名 ' + mismatch[0] + ' 与人员所在站点前缀 ' + sitePrefix + ' 不一致，可能是其他站点的机器。确认仍要保存吗？')) {
          event.preventDefault();
        }
      }
    });
    var dialog = form.closest('dialog');
    if (dialog) {
      dialog.addEventListener('close', restoreDraft);
      dialog.addEventListener('click', function (event) {
        if (event.target === dialog) { dialog.close(); }
      });
    }
    updateMode();
  });
})();
</script>
"""
    return layout(f"{site_label} · 实验室经理确认", body, session, "")


def allocation_page(
    rows,
    unassociated,
    filters,
    counts,
    sites,
    departments,
    batches,
    session,
    machine_options,
    employee_options,
):
    def status_tone(value):
        return {
            "已分配办公电脑": "ok",
            "未分配": "warn",
            "仅持有非办公机": "neutral",
        }.get(value, "muted")

    def source_badge(value):
        tone = {"AD导出": "ul", "旧台账": "warn", "两边一致": "ok"}.get(value, "muted")
        return badge(value, tone)

    def serial_html(serial, in_ledger):
        if in_ledger:
            return f"<a class='serial' href='/device/{e(serial)}'>{e(serial)}</a>"
        return f"<span class='serial'>{e(serial)}</span>"

    next_query = {k: v for k, v in filters.items() if v}
    next_path = "/allocation" + (("?" + urlencode(next_query)) if next_query else "")

    def machine_item(machine):
        manual = ""
        if machine.get("manual") and machine.get("source") != "手工指派":
            manual = " " + badge("手工指派", "warn")
            if machine.get("manual_note"):
                manual += f"<span class='sub'> · {e(machine['manual_note'])}</span>"
        serial_part = (
            serial_html(machine["serial"], machine["in_ledger"])
            if machine["serial"]
            else '<span class="muted">无序列号</span>'
        )
        os_note = ""
        if machine.get("ad_state") == "Inactive":
            os_name = (machine.get("ad_os") or "").lower()
            if not os_name:
                os_note = " " + badge("OS 未知", "muted")
            elif os_name.startswith("windows 11"):
                os_note = " " + badge("Win11", "neutral")
            elif os_name.startswith("windows 10"):
                os_note = " " + badge("Win10", "retired")
        cancel = (
            "<form method='post' action='/allocation/unassign' style='display:inline;margin-left:6px'>"
            + csrf_input(session)
            + f"<input type='hidden' name='machine_key' value='{e(machine.get('key', ''))}'>"
            + f"<input type='hidden' name='serial' value='{e(machine['serial'])}'>"
            + f"<input type='hidden' name='hostname' value='{e(machine['hostname'])}'>"
            + f"<input type='hidden' name='next' value='{e(next_path)}'>"
            + "<button class='btn ghost' type='submit' style='padding:1px 6px;font-size:11px'>取消关联</button>"
            + "</form>"
        )
        return (
            f"<li><strong>{e(machine['hostname'])}</strong> · "
            f"{serial_part} · "
            f"{status_badge(machine['status'] or '未填写')} · {source_badge(machine['source'])}{os_note}{manual}{cancel}</li>"
        )

    body_rows = []
    for row in rows:
        if row["office"]:
            items = "".join(machine_item(machine) for machine in row["office"])
            count_badge = (
                f"<span class='badge badge-neutral'>{len(row['office'])} 台</span> "
                if len(row["office"]) > 1
                else ""
            )
            office_html = f"{count_badge}<ul class='device-list'>{items}</ul>"
        else:
            office_html = '<span class="muted">无办公电脑记录</span>'
        if row["non_office"]:
            names = "、".join(e(d["device_name"]) for d in row["non_office"])
            office_html += (
                f'<div class="sub">另有 {len(row["non_office"])} 台非办公机（I/O）：{names}</div>'
            )

        if row["ul_devices"]:
            ul_items = []
            for device in row["ul_devices"]:
                label = device["name"] or "机器名未录入"
                detail = e(label)
                if device["serial"]:
                    detail += f" · {e(device['serial'])}"
                if device["source"] == "ul_new_serial":
                    detail += " <span class='muted'>（ul_new_serial）</span>"
                ul_items.append(f"<li>{detail}</li>")
            ul_count = (
                f"<span class='badge badge-neutral'>{len(row['ul_devices'])} 台</span> "
                if len(row["ul_devices"]) > 1
                else ""
            )
            ul_html = badge("已发放", "ok") + f"{ul_count}<ul class='device-list'>{''.join(ul_items)}</ul>"
        elif row["ul_batch"]:
            ul_html = badge("已发放", "ok") + "<div class='sub'>待录机器信息</div>"
        else:
            ul_html = badge("未发放", "muted")

        if row["ul_batch"]:
            batch_html = badge(row["ul_batch"], "ul")
        else:
            batch_html = '<span class="muted">未标记</span>'

        department_html = e(row["department"]) if row["department"] else '<span class="muted">—</span>'

        body_rows.append(
            f"<tr>"
            f"<td><strong>{e(row['name'])}</strong><div class='sub'>{e(row['email'])}</div></td>"
            f"<td>{e(row['user_id'])}</td>"
            f"<td>{department_html}</td>"
            f"<td>{e(row['site'] or '—')}</td>"
            f"<td>{batch_html}</td>"
            f"<td>{office_html}</td>"
            f"<td>{ul_html}</td>"
            f"<td>{badge(row['status'], status_tone(row['status']))}</td>"
            f"<td><a class='link' href='/devices?q={e(row['user_id'])}'>设备台账</a></td>"
            f"</tr>"
        )
    if not body_rows:
        body_rows.append('<tr><td colspan="8" class="empty-cell">没有符合条件的人员</td></tr>')

    def tab(value, label, count):
        active = "active" if filters.get("status", "all") == value else ""
        params = {k: v for k, v in filters.items() if k != "status" and v}
        params["status"] = value
        return f'<a class="tab {active}" href="/allocation?{e(urlencode(params))}">{e(label)}<strong>{count}</strong></a>'

    batch_options = [(value, value) for value in batches]
    batch_options.append(("__blank__", "未标记（No batch）"))
    export_params = {k: v for k, v in filters.items() if v}

    status_options = [
        ("all", "Eurofins 电脑：全部"),
        ("assigned", "已分配"),
        ("unassigned", "未分配"),
        ("nonoffice", "仅非办公机"),
    ]
    ul_options = [
        ("all", "UL 电脑：全部"),
        ("received", "已发放"),
        ("not_received", "未发放"),
    ]
    confirm_options = [
        ("all", "实验室确认：全部"),
        ("confirmed", "已确认"),
        ("unconfirmed", "未确认"),
    ]

    un_rows = []
    for item in unassociated:
        note = item["pending_reason"] or "未匹配到名册使用人"
        ad_user_html = e(item["ad_user"]) if item["ad_user"] else '<span class="muted">—</span>'
        un_rows.append(
            f"<tr><td>{e(item['hostname'])}</td>"
            f"<td>{e(item['serial'])}</td>"
            f"<td>{source_badge(item['source'])}</td>"
            f"<td>{e(item['site'] or '—')}</td>"
            f"<td>{status_badge(item['status'] or '未填写')}</td>"
            f"<td>{ad_user_html}</td>"
            f"<td>{e(note)}</td></tr>"
        )
    if un_rows:
        unassociated_html = f"""
<div class="panel">
  <div class="panel-head">
    <h2>未关联使用人 <small>Unlinked office PCs</small></h2>
    <span class="badge badge-warn">{len(unassociated)} 台</span>
  </div>
  <details>
    <summary>展开 {len(unassociated)} 台未关联到 284 名册的办公电脑</summary>
    <div class="table-wrap" style="margin-top:10px">
    <table class="data compact">
    <thead><tr><th>机器名</th><th>序列号</th><th>来源</th><th>站点</th><th>设备状态</th><th>AD 使用人</th><th>说明</th></tr></thead>
    <tbody>{''.join(un_rows)}</tbody>
    </table>
    </div>
  </details>
  <p class="hint">这些办公电脑没有匹配到名册中的使用人（如无主新机或姓名匹配歧义），单独列示，不计入下方人员“未分配”。</p>
</div>"""
    else:
        unassociated_html = ""

    body = f"""
<section class="page-head">
  <div>
    <h1>人员办公电脑分配表</h1>
    <p>以 284 人名册为准 · 一人一行 · 办公电脑 = AD 导出 + 旧台账按序列号合并去重</p>
  </div>
  <div class="head-actions"><a class="btn primary" href="/allocation/export.csv?{e(urlencode(export_params))}">导出当前视图 CSV</a></div>
</section>
<div class="stats">
  {_stat_card("名册人数 / Employees", counts['total'], "284 人名册为准")}
  {_stat_card("已分配办公电脑 / Assigned", counts['assigned'], "名下存在合并后的办公电脑")}
  {_stat_card("未分配 / Unassigned", counts['unassigned'], "名下既无办公电脑也无非办公机")}
  {_stat_card("仅持有非办公机 / Non-office only", counts['nonoffice'], "仅有 I / O 开头设备")}
</div>
<div class="tabs">
  {tab("all", "全部", counts['total'])}
  {tab("assigned", "已分配办公电脑", counts['assigned'])}
  {tab("unassigned", "未分配", counts['unassigned'])}
  {tab("nonoffice", "仅持有非办公机", counts['nonoffice'])}
</div>
<div class="result-line">当前筛选结果：<strong>{len(rows)}</strong> 人 <span class="muted">· 测试账号默认排除</span></div>
<form class="filters" method="get" action="/allocation">
  <input class="search" type="search" name="q" value="{e(filters.get('q',''))}" placeholder="搜索姓名 / 邮箱 / UL ID">
  <select name="status" title="Eurofins 电脑是否已分配">{option_tags(status_options, filters.get('status') or 'all', None)}</select>
  <select name="ul_status" title="UL 电脑是否发放">{option_tags(ul_options, filters.get('ul_status') or 'all', None)}</select>
  <select name="confirm" title="实验室经理是否已确认">{option_tags(confirm_options, filters.get('confirm') or 'all', None)}</select>
  <select name="site">{option_tags([(x, x) for x in sites], filters.get('site'))}</select>
  <select name="department">{option_tags([(x, x) for x in departments], filters.get('department'))}</select>
  <select name="ul_batch">{option_tags(batch_options, filters.get('ul_batch'))}</select>
  <label style="display:inline-flex;align-items:center;gap:4px;font-size:12px;white-space:nowrap">
    <input type="checkbox" name="include_inactive" value="1" {'checked' if filters.get('include_inactive') == '1' else ''}> 包含已停用
  </label>
  <button class="btn primary" type="submit">筛选</button>
  <a class="btn ghost" href="/allocation">重置</a>
</form>
<div class="table-wrap">
<table class="data">
<thead><tr>
<th>姓名</th><th>UL ID</th><th>部门</th><th>站点</th><th>UL 批次</th><th>Eurofins 办公电脑</th><th>UL 电脑<br><small>已发放 / 未发放 · 机器名·序列号</small></th><th>分配状态</th><th></th>
</tr></thead>
<tbody>{''.join(body_rows)}</tbody>
</table>
</div>
<div class="panel">
  <div class="panel-head"><h2>手工指派 / 补录 <small>Manual assignment</small></h2></div>
  <form class="filters" method="post" action="/allocation/assign">
    {csrf_input(session)}
    <input type="hidden" name="next" value="{e(next_path)}">
    <select name="machine_key" style="min-width:320px">{option_tags(machine_options, "", "— 选择清单中的机器 —")}</select>
    <input name="hostname" placeholder="或输入机器名（清单中没有时补录）" style="min-width:230px">
    <input name="serial" placeholder="序列号（可选）">
    <select name="user_id">{option_tags(employee_options, "", "— 选择名册人员 —")}</select>
    <input name="note" placeholder="备注（写入变更记录）">
    <button class="btn primary" type="submit">指派</button>
  </form>
  <p class="hint">同时填写机器名/序列号时，以手工填写的内容为准，可用于补录 AD 导出和旧台账都没有的机器。改动会写入「变更记录」；人员行内每台机器的「取消关联」可撤销自动匹配。</p>
</div>
{unassociated_html}
<p class="hint">办公电脑数据来源为 AD 导出 + 旧台账，按序列号合并去重；旧台账缺失的以 AD 导出补足，每台标注来源（AD导出 / 旧台账 / 两边一致）。人员归属优先按 284 名册姓名匹配（忽略大小写、空格、连字符、名/姓顺序及 Shan / San 等拼写差异），不再受 Cost-bearing 业务线影响；重名或多人候选标为待确认。旧台账中 I / O 命名但 AD 显示为 PC 的，按 AD 归为办公电脑。分配状态：名下有办公电脑记为“已分配办公电脑”；仅 I / O 非办公机记为“仅持有非办公机”；两者都没有记为“未分配”。默认剔除 AD 状态为 Inactive 且 OS 为 Windows 10 的办公机；Inactive + Windows 11 保留；OS 未填写的 Inactive 保留并标注“OS 未知”；三条手工指派记录始终保留，勾选“包含已停用”可查看全部。UL 电脑是否已发依据名册批次（{e(config.DEFAULT_UL_BATCH)}）和部门填写的 UL 新机序列号判断。</p>
"""
    return layout("人员办公电脑分配表", body, session, "allocation")


def employees_page(rows, total, filters, locations, batch_options=None):
    batch_options = batch_options or [(v, v) for v in config.UL_BATCH_VALUES]
    body_rows = []
    for row in rows:
        count = row["device_count"]
        tone = "ok" if count else "muted"
        ul_html = (
            badge(row["ul_batch"], "ul")
            if row["ul_batch"]
            else '<span class="muted">—</span>'
        )
        body_rows.append(
            f"<tr><td>{e(row['user_id'])}</td><td>{e(row['name'])}</td>"
            f"<td>{e(row['email'])}</td><td>{e(row['employee_type'])}</td>"
            f"<td>{e(row['manager'])}</td><td>{e(row['location'])}</td>"
            f"<td>{ul_html}</td>"
            f"<td>{hr_status_badge(row['confirmation_status'])}</td>"
            f"<td>{e(row['wave_flag'])}</td>"
            f"<td class='num'>{badge(str(count), tone)}</td></tr>"
        )
    if not body_rows:
        body_rows.append('<tr><td colspan="10" class="empty-cell">没有匹配的人员</td></tr>')
    body = f"""
<section class="page-head">
  <div><h1>人员核对</h1><p>Employee cross-check · 共 {total} 人，按 UL ID 与设备台账匹配</p></div>
</section>
<form class="filters" method="get" action="/employees">
  <input class="search" type="search" name="q" value="{e(filters.get('q',''))}" placeholder="搜索姓名 / 邮箱 / UL ID / 主管">
  <select name="location">{option_tags([(x,x) for x in locations], filters.get('location'))}</select>
  <select name="ul_batch">{option_tags(batch_options, filters.get('ul_batch'))}</select>
  <select name="match">{option_tags([("with","有设备"),("without","无设备")], filters.get('match'))}</select>
  <button class="btn primary" type="submit">筛选</button>
  <a class="btn ghost" href="/employees">重置</a>
</form>
<div class="table-wrap">
<table class="data">
<thead><tr><th>UL ID</th><th>姓名</th><th>邮箱</th><th>类型</th><th>主管</th><th>站点</th><th>UL 批次</th><th>HR 确认</th><th>名册原标记</th><th class="num">名下设备</th></tr></thead>
<tbody>{''.join(body_rows)}</tbody>
</table>
</div>
<p class="hint">「名下设备」按设备台账 UL ID 统计，包含共享工作站；共享机通常登记在保管人名下，不能直接等同于个人专用机。UL 批次来自名册 Wave0 列的 Yes/No：Yes 记为 {e(config.DEFAULT_UL_BATCH)}，No 留空。</p>
"""
    return layout("人员核对", body, {"role": "admin", "actor": "管理员"}, "employees")


def audit_page(rows):
    body = f"""
<section class="page-head">
  <div><h1>变更记录</h1><p>Audit log · 最近 500 条 · 谁在什么时候改了什么</p></div>
</section>
<div class="panel">
{audit_table(rows)}
</div>
"""
    return layout("变更记录", body, {"role": "admin", "actor": "管理员"}, "audit")


def error_page(code, message, session=None):
    return layout(
        f"错误 {code}",
        f'<section class="empty"><h1>{code}</h1><p>{e(message)}</p><a class="btn primary" href="/dashboard">返回概览</a></section>',
        session or {},
        "",
    )
