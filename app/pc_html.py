"""Server-rendered pages for the lab PC & software collection module."""

from __future__ import annotations

import json
from urllib.parse import quote, urlencode

from . import config
from .html import _stat_card, badge, csrf_input, e, flash, fmt, layout, option_tags


def license_label(value) -> str:
    return config.PC_LICENSE_LABELS.get(value or "", value or "")


def _val(record, key, default=""):
    if not record:
        return default
    value = record.get(key, default)
    return default if value is None else value


def _pc_url(prefix, path):
    return f"{prefix}{path}"


def _os_state(value):
    value = (value or "").strip()
    if value in config.PC_OS_OPTIONS:
        return value, ""
    if value:
        return "__other__", value
    return "", ""


def _json_for_script(value):
    return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c")


def _software_row(slot, row_index):
    slot = slot or {}
    version_list = f"pc-software-version-{row_index}"
    purpose_list = f"pc-software-purpose-{row_index}"
    vendor_list = f"pc-software-vendor-{row_index}"
    return f"""<div class="pc-software-row" data-row-index="{e(row_index)}">
  <label>软件名称<input name="software_name" list="pc-software-names" value="{e(_val(slot, 'name'))}" placeholder="例如 Agilent 示波器 connector"></label>
  <label>版本<input name="software_version" list="{e(version_list)}" value="{e(_val(slot, 'version'))}" placeholder="例如 5.2"></label>
  <label>用途<input name="software_purpose" list="{e(purpose_list)}" value="{e(_val(slot, 'purpose'))}" placeholder="例如 示波器数据采集"></label>
  <label>供应商<input name="software_vendor" list="{e(vendor_list)}" value="{e(_val(slot, 'vendor'))}" placeholder="例如 Keysight"></label>
  <label>授权类型<select name="software_license">{option_tags(config.PC_LICENSE_OPTIONS, _val(slot, 'license_type'), '未填')}</select></label>
  <button type="button" class="btn tiny danger pc-remove-software">删除</button>
  <datalist id="{e(version_list)}"></datalist>
  <datalist id="{e(purpose_list)}"></datalist>
  <datalist id="{e(vendor_list)}"></datalist>
</div>"""


def pc_operator_page(token, session, operator="", next_url="", error="", prefix=""):
    action = _pc_url(prefix, f"/pc/{token}/operator")
    body = f"""
<section class="login-shell">
  <div class="login-card">
    <div class="login-head">
      <span class="logo big">EE</span>
      <div><h1>实验室电脑与软件信息收集</h1><p>Lab PC &amp; software collection</p></div>
    </div>
    {flash(error, "error")}
    <form method="post" action="{e(action)}">
      {csrf_input(session)}
      <input type="hidden" name="next" value="{e(next_url)}">
      <label>填写人姓名（Your name）
        <input name="name" required maxlength="60" value="{e(operator)}" placeholder="例如：张三 / Zhang San">
      </label>
      <button class="btn primary wide" type="submit">进入填写</button>
    </form>
    <p class="hint">姓名只保存在本浏览器 cookie 中，有效期 30 天，之后新增或修改记录都会自动使用这个名字。</p>
  </div>
</section>"""
    return layout("实验室电脑与软件信息收集 · 填写人", body, session, "")


def _site_software_cell(software):
    if not software:
        return '<span class="muted">—</span>'
    visible = []
    full = []
    for item in software:
        name = item.get("name") or "—"
        version = (item.get("version") or "").strip()
        short_license = config.PC_LICENSE_SHORT.get(
            item.get("license_type") or "", item.get("license_type") or ""
        ) or "未填"
        text = name + ((" " + version) if version else "")
        text += " · " + short_license
        visible.append(text)
        detail = []
        if item.get("purpose"):
            detail.append("用途：" + item["purpose"])
        if item.get("vendor"):
            detail.append("供应商：" + item["vendor"])
        detail_text = "（" + "；".join(detail) + "）" if detail else ""
        full.append(text + detail_text)
    total = len(visible)
    display = "；".join(visible[:3])
    if total > 3:
        display += f"；等 {total} 个"
    return f'<span class="pc-software-inline" title="{e("；".join(full))}">{e(display)}</span>'


def pc_site_page(
    token,
    site,
    session,
    operator,
    rows,
    q,
    total,
    notice="",
    notice_tone="ok",
    error="",
    prefix="",
):
    base = _pc_url(prefix, f"/pc/{token}")
    table_rows = []
    for item in rows:
        edit_url = _pc_url(prefix, f"/pc/{token}/edit/{item['id']}")
        machine_html = f"<strong>{e(item['machine_name'])}</strong>"
        comment = (item.get("comment") or "").strip()
        if comment:
            machine_html += (
                f' <span class="pc-comment-badge" title="{e(comment)}">备注</span>'
            )
        if item["duplicate_count"] > 1:
            machine_html += " " + badge(f"重复 ×{item['duplicate_count']}", "warn")
        network = (item.get("network_status") or "").strip()
        network_html = e(network) if network else '<span class="muted">未填</span>'
        action_html = (
            "<div class='pc-row-actions'>"
            f"<a class='btn tiny' href='{e(edit_url)}'>编辑</a>"
            f"<form method='post' action='{e(_pc_url(prefix, f'/pc/{token}/delete'))}' class='pc-inline-form' "
            "onsubmit=\"return confirm('确定删除这条电脑记录及全部软件信息？')\">"
            f"{csrf_input(session)}"
            f"<input type='hidden' name='record_id' value='{item['id']}'>"
            "<button class='btn tiny danger' type='submit'>删除</button></form></div>"
        )
        row_attr = f' class="pc-row-clickable" data-edit-url="{e(edit_url)}"'
        table_rows.append(
            f"<tr{row_attr}>"
            f"<td class='nowrap'>{machine_html}</td>"
            f"<td>{fmt(item['serial'])}</td>"
            f"<td>{fmt(item['os_version'])}</td>"
            f"<td>{network_html}</td>"
            f"<td class='nowrap'>{e(item['owner'])}</td>"
            f"<td>{fmt(item['location'])}</td>"
            f"<td>{_site_software_cell(item['software'])}</td>"
            f"<td>{e(item['operator'])}</td>"
            f"<td class='nowrap'>{e(item['updated_at'])}</td>"
            f"<td class='pc-row-actions'>{action_html}</td></tr>"
        )
    body_rows = "".join(table_rows) or (
        '<tr><td colspan="10" class="empty-cell">本站还没有登记记录，点击右上角「新增电脑」开始登记</td></tr>'
    )
    count_text = f"本站已登记 <strong>{total}</strong> 台电脑"
    if q:
        count_text += f"，当前搜索到 <strong>{len(rows)}</strong> 台"

    body = f"""
<section class="page-head">
  <div>
    <h1>{e(site['label'])} · 实验室电脑与软件信息收集</h1>
    <p>只显示本站记录；每台电脑一条记录，可登记多条软件。</p>
  </div>
  <div class="pc-operator-bar">
    <span>当前填写人：<strong>{e(operator)}</strong></span>
    <a class="btn tiny" href="{e(base)}?switch=1">切换操作人</a>
    <a class="btn primary" href="{e(_pc_url(prefix, f'/pc/{token}/new'))}">+ 新增电脑</a>
  </div>
</section>

{flash(notice, notice_tone)}
{flash(error, "error")}

<div class="result-line">{count_text}</div>

<form class="filters" method="get" action="{e(base)}">
  <input class="search" type="search" name="q" value="{e(q)}" placeholder="搜索机器名 / 负责人">
  <button class="btn primary" type="submit">搜索</button>
  <a class="btn ghost" href="{e(base)}">重置</a>
</form>

<div class="panel">
  <div class="panel-head"><h2>本站登记明细 <small>Site records</small></h2><span class="hint">点击任意行可直接编辑</span></div>
  <div class="table-wrap">
    <table class="data compact pc-site-table">
      <thead><tr><th>机器名</th><th>序列号</th><th>操作系统</th><th>联网状态</th><th>负责人</th><th>位置</th><th>软件</th><th>填写人</th><th>更新时间</th><th>操作</th></tr></thead>
      <tbody>{body_rows}</tbody>
    </table>
  </div>
</div>
<script>
document.querySelectorAll('tr[data-edit-url]').forEach(function (row) {{
  row.addEventListener('click', function (event) {{
    if (event.target.closest('a, button, form, input, select')) {{ return; }}
    window.location.href = row.dataset.editUrl;
  }});
}});
</script>
"""
    return layout(f"{site['label']} · 实验室电脑与软件信息收集", body, session, "")


def pc_form_page(
    token,
    site,
    session,
    operator,
    record,
    software,
    error="",
    prefix="",
    suggestions=None,
):
    record = record or {}
    software = software or [{}]
    suggestions = suggestions or {}
    suggest_names = suggestions.get("names") or []
    suggest_payload = {
        "global": suggestions.get("global")
        or {"version": [], "purpose": [], "vendor": []},
        "by_name": suggestions.get("by_name") or {},
    }
    record_id = _val(record, "id")
    heading = "修改电脑记录" if record_id else "新增电脑记录"
    if record_id:
        heading += f" · {e(_val(record, 'machine_name'))}"
    software_html = "".join(
        _software_row(slot, index) for index, slot in enumerate(software)
    )
    name_options = "".join(
        f'<option value="{e(name)}"></option>' for name in suggest_names
    )
    os_selected, os_other = _os_state(_val(record, "os_version"))
    os_options = [(value, value) for value in config.PC_OS_OPTIONS]
    os_options.append(("__other__", "其他（手动填写）"))
    os_other_hidden = "" if os_selected == "__other__" else " hidden"

    body = f"""
<section class="page-head">
  <div>
    <h1>{e(site['label'])} · 实验室电脑与软件信息收集</h1>
    <p>{heading}；机器名、负责人必填；授权类型可留空。</p>
  </div>
  <div class="pc-operator-bar">
    <span>当前填写人：<strong>{e(operator)}</strong></span>
    <a class="btn tiny" href="{e(_pc_url(prefix, f'/pc/{token}'))}?switch=1">切换操作人</a>
  </div>
</section>

{flash(error, "error")}

<div class="panel">
  <div class="panel-head"><h2>{heading} <small>PC record</small></h2></div>
  <form method="post" action="{e(_pc_url(prefix, f'/pc/{token}/save'))}" class="edit-grid pc-form" id="pc-collect-form">
    {csrf_input(session)}
    <input type="hidden" name="record_id" value="{e(record_id)}">
    <label>机器名（必填）<input name="machine_name" required maxlength="120" value="{e(_val(record, 'machine_name'))}" placeholder="例如 IOT000001"></label>
    <label>负责人（必填）<input name="owner" required maxlength="120" value="{e(_val(record, 'owner'))}" placeholder="例如 张三"></label>
    <label>序列号<input name="serial" maxlength="120" value="{e(_val(record, 'serial'))}" placeholder="例如 CN12345678"></label>
    <label>操作系统版本
      <select name="os_version_select" id="pc-os-select">{option_tags(os_options, os_selected, '请选择')}</select>
      <input name="os_version_other" id="pc-os-other" maxlength="120" value="{e(os_other)}" placeholder="其他系统，例如 Windows Server 2019 / Linux"{os_other_hidden}>
    </label>
    <label class="span-2">电脑位置<input name="location" maxlength="160" value="{e(_val(record, 'location'))}" placeholder="例如 陈行实验室 3F 仪器室 A 区"></label>
    <label>联网状态<select name="network_status">{option_tags(config.PC_NETWORK_OPTIONS, _val(record, 'network_status'), '未填')}</select></label>

    <div class="span-2 pc-software-block">
      <div class="pc-software-head">
        <div><strong>软件信息</strong><div class="sub">授权类型可留空，未填写时显示「未填」；软件行可留空不填。</div></div>
        <button type="button" class="btn tiny" id="pc-add-software">+ 添加软件</button>
      </div>
      <div class="lab-form-error" id="pc-form-error" hidden></div>
      <div id="pc-software-rows">{software_html}</div>
    </div>

    <label class="span-2">备注
      <textarea name="comment" rows="3" placeholder="例如：设备用于示波器数据采集，安装在实验台 3 号位；需要保留旧系统环境。">{e(_val(record, 'comment'))}</textarea>
    </label>

    <div class="form-actions">
      <a class="btn ghost" href="{e(_pc_url(prefix, f'/pc/{token}'))}">取消</a>
      <button class="btn primary" type="submit">保存记录</button>
    </div>
  </form>
</div>

<datalist id="pc-software-names">{name_options}</datalist>
<script type="application/json" id="pc-suggest-data">{_json_for_script(suggest_payload)}</script>
<template id="pc-software-template">{_software_row({}, "__row__")}</template>
"""
    body += """
<script>
(function () {
  var rows = document.getElementById('pc-software-rows');
  var template = document.getElementById('pc-software-template');
  var addButton = document.getElementById('pc-add-software');
  var form = document.getElementById('pc-collect-form');
  var errorBox = document.getElementById('pc-form-error');
  var osSelect = document.getElementById('pc-os-select');
  var osOther = document.getElementById('pc-os-other');
  var dataNode = document.getElementById('pc-suggest-data');
  if (!rows || !template || !addButton || !form) { return; }

  var suggestData = { global: { version: [], purpose: [], vendor: [] }, by_name: {} };
  if (dataNode) {
    try { suggestData = JSON.parse(dataNode.textContent); } catch (error) { suggestData = {}; }
  }
  var globalSuggest = suggestData.global || { version: [], purpose: [], vendor: [] };
  var byNameSuggest = suggestData.by_name || {};
  var rowCounter = rows.querySelectorAll('.pc-software-row').length;

  function syncOsOther() {
    if (!osSelect || !osOther) { return; }
    osOther.hidden = osSelect.value !== '__other__';
  }
  if (osSelect) { osSelect.addEventListener('change', syncOsOther); syncOsOther(); }

  function showError(message) {
    if (!errorBox) { return; }
    errorBox.textContent = message;
    errorBox.hidden = false;
    errorBox.scrollIntoView({ block: 'center' });
  }
  function fillList(listId, values) {
    var list = document.getElementById(listId);
    if (!list) { return; }
    while (list.firstChild) { list.removeChild(list.firstChild); }
    (values || []).forEach(function (value) {
      var option = document.createElement('option');
      option.value = value;
      list.appendChild(option);
    });
  }
  function bindSuggest(row) {
    var nameInput = row.querySelector("input[name='software_name']");
    var index = row.dataset.rowIndex;
    var fields = [
      ['version', 'pc-software-version-' + index],
      ['purpose', 'pc-software-purpose-' + index],
      ['vendor', 'pc-software-vendor-' + index]
    ];
    function refresh() {
      var picked = byNameSuggest[nameInput ? nameInput.value.trim() : ''] || globalSuggest;
      fields.forEach(function (pair) {
        fillList(pair[1], picked[pair[0]] || []);
      });
    }
    if (nameInput) { nameInput.addEventListener('input', refresh); }
    refresh();
  }
  function bindRemove(row) {
    var button = row.querySelector('.pc-remove-software');
    if (!button) { return; }
    button.addEventListener('click', function (event) {
      event.preventDefault();
      row.remove();
      if (!rows.querySelector('.pc-software-row')) { addRow(); }
    });
  }
  function addRow() {
    var index = 'r' + rowCounter;
    rowCounter += 1;
    var wrapper = document.createElement('div');
    wrapper.innerHTML = template.innerHTML.replace(/__row__/g, index);
    var row = wrapper.firstElementChild;
    rows.appendChild(row);
    bindRemove(row);
    bindSuggest(row);
    var input = row.querySelector("input[name='software_name']");
    if (input) { input.focus(); }
  }
  rows.querySelectorAll('.pc-software-row').forEach(function (row) {
    bindRemove(row);
    bindSuggest(row);
  });
  addButton.addEventListener('click', addRow);

  form.addEventListener('submit', function (event) {
    var machine = form.querySelector("input[name='machine_name']");
    var owner = form.querySelector("input[name='owner']");
    if (!machine || !machine.value.trim() || !owner || !owner.value.trim()) {
      event.preventDefault();
      showError('机器名和负责人为必填项。');
      return;
    }
  });
})();
</script>
"""
    return layout(f"{site['label']} · 实验室电脑与软件信息收集 · {'修改' if record_id else '新增'}电脑", body, session, "")


def pc_site_select_page(session, sites, prefix=""):
    cards = []
    for site in sites:
        cards.append(
            f'<a class="pc-site-link" href="{e(_pc_url(prefix, "/pc/" + site["token"]))}">'
            f'<strong>{e(site["label"])}</strong>'
            f'<small>{e(site["name"])}</small>'
            f'<span>进入填写 →</span></a>'
        )
    body = f"""
<section class="page-head">
  <div>
    <h1>实验室电脑与软件信息收集</h1>
    <p>填写链接已按站点拆分，请选择你所在的站点。</p>
  </div>
</section>

<div class="panel">
  <div class="panel-head"><h2>选择站点 <small>Choose your site</small></h2></div>
  <div class="pc-site-links">{''.join(cards)}</div>
  <p class="hint">如果你收到的是旧版统一链接，该链接仍然有效，会打开本页；建议改用本站专属链接。</p>
</div>
"""
    return layout("实验室电脑与软件信息收集 · 选择站点", body, session, "")


def _software_cell(software):
    if not software:
        return '<span class="muted">—</span>'
    items = []
    for item in software:
        name = item.get("name") or "—"
        meta_parts = [
            value
            for value in (
                item.get("version") or "",
                item.get("purpose") or "",
                item.get("vendor") or "",
                license_label(item.get("license_type")) or "未填",
            )
            if value
        ]
        meta = " · ".join(meta_parts)
        meta_html = f'<div class="sub">{e(meta)}</div>' if meta else ""
        items.append(f"<li><strong>{e(name)}</strong>{meta_html}</li>")
    return f'<ul class="pc-software-list">{"".join(items)}</ul>'


def pc_admin_page(
    rows,
    filters,
    locations,
    total,
    duplicate_groups,
    duplicate_records,
    site_links,
    session,
    prefix="",
):
    location_options = [(value, value) for value in locations]
    license_options = [(value, label) for value, label in config.PC_LICENSE_OPTIONS]
    license_options.append(("__blank__", "未填"))
    network_options = [
        (value, label) for value, label in config.PC_NETWORK_OPTIONS
    ]
    network_options.append(("__blank__", "未填"))
    params = {key: value for key, value in filters.items() if value}
    computer_query = urlencode(dict(params, mode="computer"))
    software_query = urlencode(dict(params, mode="software"))
    admin_url = _pc_url(prefix, "/pc-admin")
    export_url = _pc_url(prefix, "/pc-admin/export.csv")

    link_rows = "".join(
        f"<tr><td><strong>{e(site['label'])}</strong></td>"
        f"<td><code class='link-code'>{e(site['url'])}</code></td>"
        f"<td><button class='btn tiny copy' type='button' data-copy=\"{e(site['url'])}\">复制链接</button></td></tr>"
        for site in site_links
    )

    table_rows = []
    for row in rows:
        duplicate = row["duplicate_count"] > 1
        machine_html = (
            f"<strong>{e(row['machine_name'])}</strong>"
            + (
                " " + badge(f"重复 ×{row['duplicate_count']}", "warn")
                if duplicate
                else ""
            )
        )
        serial_html = e(row["serial"]) or '<span class="muted">—</span>'
        os_html = e(row["os_version"]) or '<span class="muted">—</span>'
        network = (row.get("network_status") or "").strip()
        network_html = e(network) if network else '<span class="muted">未填</span>'
        location_html = e(row["location"]) or '<span class="muted">—</span>'
        site_html = e(config.PC_SITE_LABELS.get(row.get("site") or "", "未分配站点"))
        comment = (row.get("comment") or "").strip()
        if comment:
            snippet = comment if len(comment) <= 120 else comment[:120] + "…"
            comment_html = (
                f'<span class="pc-comment-text" title="{e(comment)}">{e(snippet)}</span>'
            )
        else:
            comment_html = '<span class="muted">—</span>'
        table_rows.append(
            f"<tr><td>{site_html}</td>"
            f"<td>{machine_html}</td>"
            f"<td>{serial_html}</td>"
            f"<td>{os_html}</td>"
            f"<td>{network_html}</td>"
            f"<td>{e(row['owner'])}</td>"
            f"<td>{location_html}</td>"
            f"<td class='num'>{row['software_count']}</td>"
            f"<td>{_software_cell(row['software'])}</td>"
            f"<td>{comment_html}</td>"
            f"<td>{e(row['operator'])}</td>"
            f"<td class='nowrap'>{e(row['updated_at'])}</td></tr>"
        )
    body_rows = "".join(table_rows) or '<tr><td colspan="12" class="empty-cell">没有符合条件的记录</td></tr>'
    duplicate_hint = (
        f"检测到 {duplicate_groups} 个机器名重复，共涉及 {duplicate_records} 条记录；重复不阻断保存，请在下方表格查看标记。"
        if duplicate_groups
        else "当前没有重复机器名。"
    )

    body = f"""
<section class="page-head">
  <div>
    <h1>实验室电脑与软件信息收集 · 汇总</h1>
    <p>Lab PC &amp; software collection · 管理员查看全部登记记录</p>
  </div>
  <div class="pc-operator-bar">
    <a class="btn" href="{e(_pc_url(prefix, '/pc-stats'))}">查看统计</a>
  </div>
</section>

<div class="panel">
  <div class="panel-head"><h2>站点填写链接 <small>Site links</small></h2><span class="hint">复制后发给对应站点的实验室人员</span></div>
  <div class="table-wrap">
    <table class="mini pc-site-link-table">
      <thead><tr><th>站点</th><th>填写链接</th><th></th></tr></thead>
      <tbody>{link_rows}</tbody>
    </table>
  </div>
</div>

<div class="stats">
  {_stat_card("登记电脑 / PCs", total, "全部记录")}
  {_stat_card("当前筛选 / Filtered", len(rows), "条记录")}
  {_stat_card("重复机器名 / Duplicates", duplicate_groups, f"涉及 {duplicate_records} 条记录")}
</div>

<div class="flash {'flash-warn' if duplicate_groups else 'flash-ok'}">{e(duplicate_hint)}</div>

<form class="filters" method="get" action="{e(admin_url)}">
  <input class="search" type="search" name="q" value="{e(filters.get('q', ''))}" placeholder="搜索机器名 / 负责人 / 软件名称 / 备注">
  <select name="location">{option_tags(location_options, filters.get('location', ''), '全部位置')}</select>
  <select name="network_status">{option_tags(network_options, filters.get('network_status', ''), '全部联网状态')}</select>
  <select name="license_type">{option_tags(license_options, filters.get('license_type', ''), '全部授权类型')}</select>
  <button class="btn primary" type="submit">筛选</button>
  <a class="btn ghost" href="{e(admin_url)}">重置</a>
  <a class="btn" href="{e(export_url)}?{e(computer_query)}">导出一行一台电脑（当前筛选）</a>
  <a class="btn" href="{e(export_url)}?{e(software_query)}">导出一行一个软件（当前筛选）</a>
</form>

<div class="panel">
  <div class="panel-head"><h2>登记明细 <small>All records</small></h2><span class="hint">共 {len(rows)} 条</span></div>
  <div class="table-wrap">
    <table class="data pc-admin-table">
      <thead><tr><th>站点</th><th>机器名</th><th>序列号</th><th>操作系统</th><th>联网状态</th><th>负责人</th><th>位置</th><th class="num">软件数量</th><th>软件明细</th><th>备注</th><th>填写人</th><th>更新时间</th></tr></thead>
      <tbody>{body_rows}</tbody>
    </table>
  </div>
</div>
<script>
document.querySelectorAll('.copy').forEach(function (button) {{
  button.addEventListener('click', function () {{
    navigator.clipboard.writeText(button.dataset.copy).then(function () {{
      var old = button.textContent;
      button.textContent = '已复制';
      setTimeout(function () {{ button.textContent = old; }}, 1200);
    }});
  }});
}});
</script>
"""
    return layout("实验室电脑与软件信息收集 · 汇总", body, session, "pcs")


def _pc_bar(pct):
    value = max(0, min(100, int(pct or 0)))
    return f'<div class="pc-bar"><i style="width:{value}%"></i></div>'


def pc_stats_page(stats, software_filter, detail_rows, session, prefix=""):
    admin_url = _pc_url(prefix, "/pc-admin")
    stats_url = _pc_url(prefix, "/pc-stats")
    export_url = _pc_url(prefix, "/pc-stats/export.csv")

    site_rows = "".join(
        f"<tr><td>{e(item['label'])}</td>"
        f"<td class='num'>{item['pcs']}</td>"
        f"<td class='num'>{item['software']}</td>"
        f"<td class='num'>{e(item['avg'])}</td>"
        f"<td class='pc-bar-cell'>{_pc_bar(item['pct'])}</td></tr>"
        for item in stats["sites"]
    )
    license_rows = "".join(
        f"<tr><td>{e(item['label'])}</td>"
        f"<td class='num'>{item['count']}</td>"
        f"<td class='num'>{item['pct']}%</td>"
        f"<td class='pc-bar-cell'>{_pc_bar(item['pct'])}</td></tr>"
        for item in stats["licenses"]
    )
    os_rows = "".join(
        f"<tr><td>{e(item['label'])}</td>"
        f"<td class='num'>{item['count']}</td>"
        f"<td class='num'>{item['pct']}%</td>"
        f"<td class='pc-bar-cell'>{_pc_bar(item['pct'])}</td></tr>"
        for item in stats["os"]
    ) or '<tr><td colspan="4" class="empty-cell">暂无操作系统数据</td></tr>'
    network_rows = "".join(
        f"<tr><td>{e(item['label'])}</td>"
        f"<td class='num'>{item['count']}</td>"
        f"<td class='num'>{item['pct']}%</td>"
        f"<td class='pc-bar-cell'>{_pc_bar(item['pct'])}</td></tr>"
        for item in stats["network"]
    ) or '<tr><td colspan="4" class="empty-cell">暂无联网状态数据</td></tr>'
    software_rows = "".join(
        f"<tr><td><a class='link' href=\"{e(stats_url)}?software={e(quote(item['name']))}\">"
        f"{e(item['name'])}</a></td>"
        f"<td class='num'>{item['entries']}</td>"
        f"<td class='num'>{item['records']}</td>"
        f"<td class='pc-bar-cell'>{_pc_bar(item['pct'])}</td></tr>"
        for item in stats["top_software"]
    ) or '<tr><td colspan="4" class="empty-cell">暂无软件数据</td></tr>'
    owner_rows = "".join(
        f"<tr><td>{e(item['name'])}</td>"
        f"<td class='num'>{item['count']}</td>"
        f"<td class='pc-bar-cell'>{_pc_bar(item['pct'])}</td></tr>"
        for item in stats["owners"]
    ) or '<tr><td colspan="3" class="empty-cell">暂无负责人数据</td></tr>'

    if software_filter:
        detail_html = "".join(
            f"<tr><td class='nowrap'><strong>{e(item['machine_name'])}</strong></td>"
            f"<td>{e(item['site'])}</td>"
            f"<td>{e(item['owner'])}</td>"
            f"<td>{e(item['name'])}</td>"
            f"<td>{fmt(item['version'])}</td>"
            f"<td>{e(item['license'])}</td>"
            f"<td class='nowrap'>{e(item['updated_at'])}</td></tr>"
            for item in detail_rows
        ) or (
            f'<tr><td colspan="7" class="empty-cell">没有找到包含「'
            f'{e(software_filter)}」的软件记录</td></tr>'
        )
        detail_block = f"""
  <div class="table-wrap">
    <table class="data compact">
      <thead><tr><th>机器名</th><th>站点</th><th>负责人</th><th>软件名称</th><th>版本</th><th>授权类型</th><th>更新时间</th></tr></thead>
      <tbody>{detail_html}</tbody>
    </table>
  </div>"""
    else:
        detail_block = (
            '<p class="hint">点击上方 Top 10 软件名称，或在上方输入软件名，'
            "查询该软件出现在哪些机器。</p>"
        )

    empty_notice = (
        ""
        if stats["total_pcs"]
        else flash("还没有登记任何电脑记录，登记后这里会自动汇总。", "warn")
    )
    if stats["duplicate_groups"]:
        duplicate_notice = flash(
            f"重复机器名提醒：{stats['duplicate_groups']} 个机器名重复，"
            f"涉及 {stats['duplicate_records']} 台电脑。",
            "warn",
        )
    else:
        duplicate_notice = flash("重复机器名提醒：0 台。", "ok")

    body = f"""
<section class="page-head">
  <div>
    <h1>实验室电脑与软件信息收集 · 统计</h1>
    <p>按站点、授权类型、操作系统、软件与负责人汇总全部登记记录</p>
  </div>
  <div class="pc-operator-bar">
    <a class="btn" href="{e(export_url)}?mode=computer">导出一行一台电脑（全部）</a>
    <a class="btn primary" href="{e(export_url)}?mode=software">导出一行一条软件（全部）</a>
    <a class="btn" href="{e(admin_url)}">返回列表</a>
  </div>
</section>

<div class="result-line">导出始终包含全部登记记录，不受下方软件搜索筛选影响。</div>

{empty_notice}

<div class="stats">
  {_stat_card("电脑台数 / PCs", stats['total_pcs'], "全部站点")}
  {_stat_card("软件条目 / Software", stats['software_total'], "按软件行计")}
  {_stat_card("涉及站点 / Sites", stats['site_count'], "有登记的站点数")}
  {_stat_card("有备注 / With note", stats['comment_pcs'], "台电脑填写了备注")}
</div>

{duplicate_notice}

<div class="panel">
  <div class="panel-head"><h2>按站点分布 <small>By site</small></h2></div>
  <div class="table-wrap">
    <table class="data compact">
      <thead><tr><th>站点</th><th class="num">电脑数</th><th class="num">软件数</th><th class="num">平均每台软件数</th><th>占比</th></tr></thead>
      <tbody>{site_rows}</tbody>
    </table>
  </div>
</div>

<div class="pc-stats-grid">
  <div class="panel">
    <div class="panel-head"><h2>授权类型分布 <small>License</small></h2></div>
    <div class="table-wrap">
      <table class="data compact">
        <thead><tr><th>授权类型</th><th class="num">软件条目</th><th class="num">占比</th><th>占比图</th></tr></thead>
        <tbody>{license_rows}</tbody>
      </table>
    </div>
  </div>
  <div class="panel">
    <div class="panel-head"><h2>操作系统分布 <small>Operating system</small></h2></div>
    <div class="table-wrap">
      <table class="data compact">
        <thead><tr><th>操作系统</th><th class="num">电脑数</th><th class="num">占比</th><th>占比图</th></tr></thead>
        <tbody>{os_rows}</tbody>
      </table>
    </div>
  </div>
</div>

<div class="panel">
  <div class="panel-head"><h2>联网状态分布 <small>Network status</small></h2></div>
  <div class="table-wrap">
    <table class="data compact">
      <thead><tr><th>联网状态</th><th class="num">电脑数</th><th class="num">占比</th><th>占比图</th></tr></thead>
      <tbody>{network_rows}</tbody>
    </table>
  </div>
</div>

<div class="pc-stats-grid">
  <div class="panel">
    <div class="panel-head"><h2>软件名称 Top 10 <small>Top software</small></h2></div>
    <div class="table-wrap">
      <table class="data compact">
        <thead><tr><th>软件名称</th><th class="num">条目数</th><th class="num">涉及电脑</th><th>条目占比</th></tr></thead>
        <tbody>{software_rows}</tbody>
      </table>
    </div>
  </div>
  <div class="panel">
    <div class="panel-head"><h2>负责人 Top 10 <small>Top owners</small></h2></div>
    <div class="table-wrap">
      <table class="data compact">
        <thead><tr><th>负责人</th><th class="num">电脑数</th><th>占比</th></tr></thead>
        <tbody>{owner_rows}</tbody>
      </table>
    </div>
  </div>
</div>

<div class="panel" id="software-detail">
  <div class="panel-head"><h2>软件出现位置 <small>Software detail</small></h2></div>
  <form class="filters" method="get" action="{e(stats_url)}">
    <input class="search" type="search" name="software" value="{e(software_filter)}" placeholder="输入软件名，查看它出现在哪些机器">
    <button class="btn primary" type="submit">搜索</button>
    <a class="btn ghost" href="{e(stats_url)}">清除</a>
  </form>
  {detail_block}
</div>
"""
    return layout("实验室电脑与软件信息收集 · 统计", body, session, "pcstats")
