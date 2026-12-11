"""Server-rendered pages for the lab PC & software collection module."""

from __future__ import annotations

from urllib.parse import urlencode

from . import config
from .html import _stat_card, badge, csrf_input, e, flash, layout, option_tags


def license_label(value) -> str:
    return config.PC_LICENSE_LABELS.get(value or "", value or "")


def _val(record, key, default=""):
    if not record:
        return default
    value = record.get(key, default)
    return default if value is None else value


def _software_row(slot):
    slot = slot or {}
    return f"""<div class="pc-software-row">
  <label>软件名称<input name="software_name" value="{e(_val(slot, 'name'))}" placeholder="例如 Excel"></label>
  <label>版本<input name="software_version" value="{e(_val(slot, 'version'))}" placeholder="例如 2021"></label>
  <label>用途<input name="software_purpose" value="{e(_val(slot, 'purpose'))}" placeholder="例如 数据处理"></label>
  <label>供应商<input name="software_vendor" value="{e(_val(slot, 'vendor'))}" placeholder="例如 Microsoft"></label>
  <label>授权类型<select name="software_license">{option_tags(config.PC_LICENSE_OPTIONS, _val(slot, 'license_type'), '请选择')}</select></label>
  <button type="button" class="btn tiny danger pc-remove-software">删除</button>
</div>"""


def pc_operator_page(token, session, operator="", next_url="", error=""):
    body = f"""
<section class="login-shell">
  <div class="login-card">
    <div class="login-head">
      <span class="logo big">EE</span>
      <div><h1>实验室电脑与软件信息收集</h1><p>Lab PC &amp; software collection</p></div>
    </div>
    {flash(error, "error")}
    <form method="post" action="/pc/{e(token)}/operator">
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
    return layout("填写人", body, session, "")


def pc_collect_page(
    token,
    session,
    operator,
    own_records,
    record,
    software,
    error="",
    notice="",
    notice_tone="ok",
):
    record = record or {}
    software = software or [{}]
    record_id = _val(record, "id")
    heading = "修改电脑记录" if record_id else "新增电脑记录"
    action = f"/pc/{e(token)}/save"

    own_rows = []
    for item in own_records:
        rid = item["id"]
        own_rows.append(
            f"<tr><td><strong>{e(item['machine_name'])}</strong></td>"
            f"<td>{e(item['owner'])}</td>"
            f"<td class='num'>{item['software_count']}</td>"
            f"<td>{e(item['updated_at'])}</td>"
            f"<td class='pc-row-actions'>"
            f"<a class='btn tiny' href='/pc/{e(token)}?edit={rid}'>编辑</a>"
            f"<form method='post' action='/pc/{e(token)}/delete' class='pc-inline-form' "
            f"onsubmit=\"return confirm('确定删除这条电脑记录及全部软件信息？')\">"
            f"{csrf_input(session)}<input type='hidden' name='record_id' value='{rid}'>"
            f"<button class='btn tiny danger' type='submit'>删除</button></form>"
            f"</td></tr>"
        )
    own_html = "".join(own_rows) or '<tr><td colspan="5" class="empty-cell">还没有登记记录</td></tr>'
    software_html = "".join(_software_row(slot) for slot in software)

    body = f"""
<section class="page-head">
  <div>
    <h1>实验室电脑与软件信息收集</h1>
    <p>一台电脑一条记录；软件信息可添加多行，保存后可再次进入修改。</p>
  </div>
  <div class="pc-operator-bar">
    <span>当前填写人：<strong>{e(operator)}</strong></span>
    <a class="btn tiny" href="/pc/{e(token)}?switch=1">切换操作人</a>
  </div>
</section>

{flash(notice, notice_tone)}
{flash(error, "error")}

<div class="panel">
  <div class="panel-head"><h2>我的记录 <small>My records</small></h2><span class="hint">只显示当前填写人登记的记录</span></div>
  <div class="table-wrap">
    <table class="data compact">
      <thead><tr><th>机器名</th><th>负责人</th><th class="num">软件数</th><th>更新时间</th><th>操作</th></tr></thead>
      <tbody>{own_html}</tbody>
    </table>
  </div>
</div>

<div class="panel">
  <div class="panel-head"><h2>{heading} <small>PC record</small></h2></div>
  <form method="post" action="{action}" class="edit-grid pc-form" id="pc-collect-form">
    {csrf_input(session)}
    <input type="hidden" name="record_id" value="{e(record_id)}">
    <label>机器名（必填）<input name="machine_name" required maxlength="120" value="{e(_val(record, 'machine_name'))}" placeholder="例如 PTCN002PCC00099"></label>
    <label>负责人（必填）<input name="owner" required maxlength="120" value="{e(_val(record, 'owner'))}" placeholder="例如 张三"></label>
    <label>序列号<input name="serial" maxlength="120" value="{e(_val(record, 'serial'))}" placeholder="选填"></label>
    <label>操作系统版本<input name="os_version" maxlength="120" value="{e(_val(record, 'os_version'))}" placeholder="例如 Windows 11 23H2"></label>
    <label class="span-2">电脑位置<input name="location" maxlength="160" value="{e(_val(record, 'location'))}" placeholder="例如 陈行实验室 3F A区"></label>

    <div class="span-2 pc-software-block">
      <div class="pc-software-head">
        <div><strong>软件信息</strong><div class="sub">已填写软件名称的行必须选择授权类型；可以留空不填。</div></div>
        <button type="button" class="btn tiny" id="pc-add-software">+ 添加软件</button>
      </div>
      <div class="lab-form-error" id="pc-form-error" hidden></div>
      <div id="pc-software-rows">{software_html}</div>
    </div>

    <div class="form-actions">
      <a class="btn ghost" href="/pc/{e(token)}">取消</a>
      <button class="btn primary" type="submit">保存记录</button>
    </div>
  </form>
</div>

<template id="pc-software-template">{_software_row({})}</template>
"""
    body += """
<script>
(function () {
  var rows = document.getElementById('pc-software-rows');
  var template = document.getElementById('pc-software-template');
  var addButton = document.getElementById('pc-add-software');
  var form = document.getElementById('pc-collect-form');
  var errorBox = document.getElementById('pc-form-error');
  if (!rows || !template || !addButton || !form) { return; }

  function showError(message) {
    if (!errorBox) { return; }
    errorBox.textContent = message;
    errorBox.hidden = false;
    errorBox.scrollIntoView({ block: 'center' });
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
    var row = template.content.firstElementChild.cloneNode(true);
    rows.appendChild(row);
    bindRemove(row);
    var input = row.querySelector("input[name='software_name']");
    if (input) { input.focus(); }
  }
  rows.querySelectorAll('.pc-software-row').forEach(bindRemove);
  addButton.addEventListener('click', addRow);

  form.addEventListener('submit', function (event) {
    var machine = form.querySelector("input[name='machine_name']");
    var owner = form.querySelector("input[name='owner']");
    if (!machine || !machine.value.trim() || !owner || !owner.value.trim()) {
      event.preventDefault();
      showError('机器名和负责人为必填项。');
      return;
    }
    var softwareRows = rows.querySelectorAll('.pc-software-row');
    for (var index = 0; index < softwareRows.length; index++) {
      var name = softwareRows[index].querySelector("input[name='software_name']");
      var license = softwareRows[index].querySelector("select[name='software_license']");
      if (name && name.value.trim() && (!license || !license.value)) {
        event.preventDefault();
        showError('第 ' + (index + 1) + ' 行软件已填写名称，请选择授权类型。');
        return;
      }
    }
  });
})();
</script>
"""
    return layout("实验室电脑与软件信息收集", body, session, "")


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
                license_label(item.get("license_type")),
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
    fill_url,
    session,
):
    location_options = [(value, value) for value in locations]
    license_options = [(value, label) for value, label in config.PC_LICENSE_OPTIONS]
    params = {key: value for key, value in filters.items() if value}
    computer_query = urlencode(dict(params, mode="computer"))
    software_query = urlencode(dict(params, mode="software"))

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
        location_html = e(row["location"]) or '<span class="muted">—</span>'
        table_rows.append(
            f"<tr><td>{machine_html}</td>"
            f"<td>{serial_html}</td>"
            f"<td>{os_html}</td>"
            f"<td>{e(row['owner'])}</td>"
            f"<td>{location_html}</td>"
            f"<td class='num'>{row['software_count']}</td>"
            f"<td>{_software_cell(row['software'])}</td>"
            f"<td>{e(row['operator'])}</td>"
            f"<td class='nowrap'>{e(row['updated_at'])}</td></tr>"
        )
    body_rows = "".join(table_rows) or '<tr><td colspan="9" class="empty-cell">没有符合条件的记录</td></tr>'
    duplicate_hint = (
        f"检测到 {duplicate_groups} 个机器名重复，共涉及 {duplicate_records} 条记录；重复不阻断保存，请在下方表格查看标记。"
        if duplicate_groups
        else "当前没有重复机器名。"
    )

    body = f"""
<section class="page-head">
  <div>
    <h1>实验室电脑与软件信息汇总</h1>
    <p>Lab PC &amp; software collection · 管理员查看全部登记记录</p>
  </div>
  <div class="pc-fill-link">
    <span>填写链接</span>
    <code class="link-code">{e(fill_url)}</code>
    <button class="btn tiny copy" type="button" data-copy="{e(fill_url)}">复制链接</button>
  </div>
</section>

<div class="stats">
  {_stat_card("登记电脑 / PCs", total, "全部记录")}
  {_stat_card("当前筛选 / Filtered", len(rows), "条记录")}
  {_stat_card("重复机器名 / Duplicates", duplicate_groups, f"涉及 {duplicate_records} 条记录")}
</div>

<div class="flash {'flash-warn' if duplicate_groups else 'flash-ok'}">{e(duplicate_hint)}</div>

<form class="filters" method="get" action="/pc-admin">
  <input class="search" type="search" name="q" value="{e(filters.get('q', ''))}" placeholder="搜索机器名 / 负责人 / 软件名称">
  <select name="location">{option_tags(location_options, filters.get('location', ''), '全部位置')}</select>
  <select name="license_type">{option_tags(license_options, filters.get('license_type', ''), '全部授权类型')}</select>
  <button class="btn primary" type="submit">筛选</button>
  <a class="btn ghost" href="/pc-admin">重置</a>
  <a class="btn" href="/pc-admin/export.csv?{e(computer_query)}">导出一行一台电脑</a>
  <a class="btn" href="/pc-admin/export.csv?{e(software_query)}">导出一行一个软件</a>
</form>

<div class="panel">
  <div class="panel-head"><h2>登记明细 <small>All records</small></h2><span class="hint">共 {len(rows)} 条</span></div>
  <div class="table-wrap">
    <table class="data pc-admin-table">
      <thead><tr><th>机器名</th><th>序列号</th><th>操作系统</th><th>负责人</th><th>位置</th><th class="num">软件数量</th><th>软件明细</th><th>填写人</th><th>更新时间</th></tr></thead>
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
    return layout("实验室电脑与软件汇总", body, session, "pcs")
