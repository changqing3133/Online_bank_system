/**
 * 文件: admin.js
 * 功能: 管理员端页面：运营概览、储户管理（开户/冻结/解冻/重置密码/调账）、
 *       定期方案维护、理财产品维护、密文凭证安全审计。
 */

/** 风险等级下拉选项 HTML */
const RISK_OPTIONS = `<option value="PRINCIPAL_PROTECTED">保本收益</option><option value="LOW">低风险</option>
  <option value="MEDIUM">中风险</option><option value="HIGH">高风险</option>`;

/** 管理员端页面渲染函数注册表 */
const AdminPages = {
  /**
   * 运营概览页。
   * @param {HTMLElement} page 页面容器
   */
  async overview(page) {
    const o = await apiRequest("/api/admin/overview");
    page.innerHTML = `
      <div class="grid grid-4">
        <div class="card hero"><div class="stat-label">储户总数</div><div class="stat-value">${o.customer_count} 人</div>
          <div class="stat-sub">冻结账户 ${o.frozen_count} 个 ｜ 哈希索引 ${o.hash_index_size} 条</div></div>
        <div class="card"><div class="stat-label">活期存款总额</div><div class="stat-value">${formatMoney(o.demand_total)}</div></div>
        <div class="card"><div class="stat-label">定期存款规模</div><div class="stat-value">${formatMoney(o.fixed_total)}</div></div>
        <div class="card"><div class="stat-label">理财持仓规模</div><div class="stat-value">${formatMoney(o.wealth_total)}</div>
          <div class="stat-sub">今日交易 ${o.today_transactions} 笔</div></div>
      </div>
      <div class="grid grid-2">
        <div class="card"><h3>全行资产结构</h3><div id="ov-asset"></div></div>
        <div class="card"><h3>理财风险分布</h3><div id="ov-risk"></div></div>
      </div>
      <div class="card"><h3>全行最近交易</h3><div class="table-wrap"><table>
        <tr><th>时间</th><th>储户</th><th>卡号</th><th>类型</th><th>金额</th><th>摘要</th></tr>
        ${o.recent_transactions.map((t) => `<tr><td>${t.created_at}</td><td>${escapeHtml(t.username)}</td><td>${t.card_number}</td>
          <td>${t.tx_type_label}</td><td class="${t.amount >= 0 ? "text-up" : "text-down"}">${formatMoney(t.amount)}</td>
          <td>${escapeHtml(t.remark)}</td></tr>`).join("")}</table></div></div>`;
    renderDonutChart(page.querySelector("#ov-asset"), [
      { label: "活期", value: o.demand_total, color: "#1f4fd1" },
      { label: "定期", value: o.fixed_total, color: "#17a34a" },
      { label: "理财", value: o.wealth_total, color: "#f5a524" },
    ], "资产结构");
    renderDonutChart(page.querySelector("#ov-risk"),
      o.wealth_by_risk.map((r) => ({ label: r.risk_label, value: r.total, color: RISK_COLORS[r.risk_level] })), "风险分布");
  },

  /**
   * 储户管理页：搜索、筛选、排序（后端快速排序）、分页及各项账户操作。
   * @param {HTMLElement} page 页面容器
   */
  async customers(page) {
    /** 当前查询状态 */
    const state = { page: 1, page_size: 15 };
    page.innerHTML = `<div class="card">
      <div class="toolbar">
        <input id="cs-kw" placeholder="搜索卡号 / 姓名"/>
        <select id="cs-status"><option value="all">全部状态</option><option value="normal">正常</option><option value="frozen">已冻结</option></select>
        <select id="cs-sort"><option value="card">按卡号</option><option value="balance">按余额</option><option value="name">按姓名</option></select>
        <select id="cs-order"><option value="asc">升序</option><option value="desc">降序</option></select>
        <button class="btn btn-primary" id="cs-search">查询</button>
        <button class="btn btn-success" id="cs-add" style="margin-left:auto">＋ 新开户</button>
      </div>
      <div id="cs-table"></div><div class="pager" id="cs-pager"></div></div>`;

    const load = async () => {
      const params = new URLSearchParams({
        keyword: page.querySelector("#cs-kw").value.trim(),
        status: page.querySelector("#cs-status").value,
        sort_by: page.querySelector("#cs-sort").value,
        order: page.querySelector("#cs-order").value,
        page: state.page, page_size: state.page_size,
      });
      const data = await apiRequest("/api/admin/customers?" + params);
      page.querySelector("#cs-table").innerHTML = `<div class="table-wrap"><table>
        <tr><th>卡号</th><th>姓名</th><th>手机号</th><th>活期余额</th><th>密码错误次数</th><th>状态</th><th>操作</th></tr>
        ${data.items.map((c) => `<tr><td>${c.card_number}</td><td>${escapeHtml(c.username)}</td><td>${escapeHtml(c.phone)}</td>
          <td>${formatMoney(c.balance)}</td><td>${c.failed_attempts}</td>
          <td>${c.is_frozen ? '<span class="tag tag-bad">已冻结</span>' : '<span class="tag tag-ok">正常</span>'}</td>
          <td>${c.is_frozen
            ? `<button class="btn btn-success btn-sm" data-act="unfreeze" data-id="${c.id}">解冻</button>`
            : `<button class="btn btn-danger btn-sm" data-act="freeze" data-id="${c.id}">冻结</button>`}
            <button class="btn btn-ghost btn-sm" data-act="reset" data-id="${c.id}" data-name="${escapeHtml(c.username)}">重置密码</button>
            <button class="btn btn-ghost btn-sm" data-act="adjust" data-id="${c.id}" data-name="${escapeHtml(c.username)}">存取款</button></td></tr>`).join("")}
        </table></div>`;
      const pages = Math.max(1, Math.ceil(data.total / state.page_size));
      page.querySelector("#cs-pager").innerHTML = `<span class="muted">共 ${data.total} 名储户，第 ${state.page}/${pages} 页</span>
        <button class="btn btn-ghost btn-sm" id="pg-prev" ${state.page <= 1 ? "disabled" : ""}>上一页</button>
        <button class="btn btn-ghost btn-sm" id="pg-next" ${state.page >= pages ? "disabled" : ""}>下一页</button>`;
      page.querySelector("#pg-prev").onclick = () => { state.page--; load(); };
      page.querySelector("#pg-next").onclick = () => { state.page++; load(); };
      page.querySelectorAll("[data-act]").forEach((btn) => (btn.onclick = () => handleCustomerAction(btn.dataset, load)));
    };

    page.querySelector("#cs-search").onclick = () => { state.page = 1; load(); };
    page.querySelector("#cs-kw").onkeydown = (e) => { if (e.key === "Enter") { state.page = 1; load(); } };
    page.querySelectorAll("select").forEach((s) => (s.onchange = () => { state.page = 1; load(); }));
    page.querySelector("#cs-add").onclick = () => openModal("新储户开户", `<div class="form">
        <label>银行卡号<input id="nc-card" placeholder="如 622202000121"/></label>
        <label>姓名<input id="nc-name"/></label>
        <label>手机号<input id="nc-phone"/></label>
        <label>初始密码<input id="nc-pw" value="123456"/></label>
        <label>初始存款（元）<input id="nc-bal" type="number" value="10000"/></label></div>`, async (body) => {
      const r = await apiRequest("/api/admin/customers", { method: "POST", body: {
        card_number: fieldValue(body, "nc-card"), username: fieldValue(body, "nc-name"), phone: fieldValue(body, "nc-phone"),
        password: fieldValue(body, "nc-pw"), initial_balance: Number(fieldValue(body, "nc-bal") || 0) } });
      showToast(r.message, "success");
      load();
    }, "确认开户");
    await load();
  },

  /**
   * 定期方案维护页。
   * @param {HTMLElement} page 页面容器
   */
  async fixedPlans(page) {
    const plans = await apiRequest("/api/admin/fixed-plans");
    page.innerHTML = `<div class="card"><h3>定期存款方案 <button class="btn btn-success btn-sm" id="fp-add">＋ 新增方案</button></h3>
      <div class="table-wrap"><table><tr><th>名称</th><th>存期</th><th>年利率</th><th>起存金额</th><th>说明</th><th>状态</th><th>操作</th></tr>
      ${plans.map((p) => `<tr><td>${escapeHtml(p.name)}</td><td>${p.term_months} 个月</td><td>${formatRate(p.annual_rate)}</td>
        <td>${formatMoney(p.min_amount)}</td><td class="muted">${escapeHtml(p.description)}</td>
        <td>${p.is_active ? '<span class="tag tag-ok">在售</span>' : '<span class="tag tag-gray">下架</span>'}</td>
        <td><button class="btn btn-ghost btn-sm" data-edit="${p.id}">编辑</button></td></tr>`).join("")}</table></div></div>`;
    /**
     * 打开定期方案编辑弹窗。
     * @param {object|null} plan 待编辑方案，null 表示新增
     */
    const edit = (plan) => openModal(plan ? "编辑定期方案" : "新增定期方案", `<div class="form">
      <label>名称<input id="fp-name" value="${escapeHtml(plan?.name || "")}"/></label>
      <label>存期（月）<input id="fp-term" type="number" value="${plan?.term_months || 24}"/></label>
      <label>年利率（%）<input id="fp-rate" type="number" step="0.01" value="${plan ? (plan.annual_rate * 100).toFixed(2) : "2.20"}"/></label>
      <label>起存金额<input id="fp-min" type="number" value="${plan?.min_amount ?? 100}"/></label>
      <label>说明<input id="fp-desc" value="${escapeHtml(plan?.description || "")}"/></label>
      <label>状态<select id="fp-active"><option value="1">在售</option><option value="0" ${plan && !plan.is_active ? "selected" : ""}>下架</option></select></label></div>`,
      async (body) => {
        const payload = { name: fieldValue(body, "fp-name"), term_months: Number(fieldValue(body, "fp-term")),
          annual_rate: Number(fieldValue(body, "fp-rate")) / 100, min_amount: Number(fieldValue(body, "fp-min")),
          description: fieldValue(body, "fp-desc"), is_active: fieldValue(body, "fp-active") === "1" };
        const r = plan
          ? await apiRequest(`/api/admin/fixed-plans/${plan.id}`, { method: "PUT", body: payload })
          : await apiRequest("/api/admin/fixed-plans", { method: "POST", body: payload });
        showToast(r.message, "success");
        App.navigate("fixedPlans");
      });
    page.querySelector("#fp-add").onclick = () => edit(null);
    page.querySelectorAll("[data-edit]").forEach((b) => (b.onclick = () => edit(plans.find((p) => p.id == b.dataset.edit))));
  },

  /**
   * 理财产品维护页。
   * @param {HTMLElement} page 页面容器
   */
  async wealthProducts(page) {
    const list = await apiRequest("/api/admin/wealth-products");
    page.innerHTML = `<div class="card"><h3>理财产品管理 <button class="btn btn-success btn-sm" id="wp-add">＋ 上架新产品</button></h3>
      <div class="table-wrap"><table><tr><th>编码</th><th>名称</th><th>风险等级</th><th>预期年化</th><th>起购</th><th>建议持有</th><th>状态</th><th>操作</th></tr>
      ${list.map((p) => `<tr><td>${p.code}</td><td>${escapeHtml(p.name)}</td><td><span class="tag tag-${p.risk_level}">${p.risk_label}</span></td>
        <td>${formatRate(p.expected_return_rate)}</td><td>${formatMoney(p.min_purchase)}</td><td>${p.lock_days} 天</td>
        <td>${p.is_active ? '<span class="tag tag-ok">在售</span>' : '<span class="tag tag-gray">停售</span>'}</td>
        <td><button class="btn btn-ghost btn-sm" data-edit="${p.id}">编辑</button></td></tr>`).join("")}</table></div></div>`;
    /**
     * 打开理财产品编辑弹窗。
     * @param {object|null} p 待编辑产品，null 表示新增
     */
    const edit = (p) => {
      openModal(p ? "编辑理财产品" : "上架理财产品", `<div class="form">
        <label>产品编码<input id="wp-code" value="${escapeHtml(p?.code || "")}"/></label>
        <label>产品名称<input id="wp-name" value="${escapeHtml(p?.name || "")}"/></label>
        <label>风险等级<select id="wp-risk">${RISK_OPTIONS}</select></label>
        <label>预期年化（%）<input id="wp-rate" type="number" step="0.01" value="${p ? (p.expected_return_rate * 100).toFixed(2) : "3.00"}"/></label>
        <label>起购金额<input id="wp-min" type="number" value="${p?.min_purchase ?? 1000}"/></label>
        <label>建议持有天数<input id="wp-lock" type="number" value="${p?.lock_days ?? 0}"/></label>
        <label>产品说明<input id="wp-desc" value="${escapeHtml(p?.description || "")}"/></label>
        <label>状态<select id="wp-active"><option value="1">在售</option><option value="0" ${p && !p.is_active ? "selected" : ""}>停售</option></select></label></div>`,
        async (body) => {
          const payload = { code: fieldValue(body, "wp-code"), name: fieldValue(body, "wp-name"), risk_level: fieldValue(body, "wp-risk"),
            expected_return_rate: Number(fieldValue(body, "wp-rate")) / 100, min_purchase: Number(fieldValue(body, "wp-min")),
            lock_days: Number(fieldValue(body, "wp-lock")), description: fieldValue(body, "wp-desc"), is_active: fieldValue(body, "wp-active") === "1" };
          const r = p
            ? await apiRequest(`/api/admin/wealth-products/${p.id}`, { method: "PUT", body: payload })
            : await apiRequest("/api/admin/wealth-products", { method: "POST", body: payload });
          showToast(r.message, "success");
          App.navigate("wealthProducts");
        });
      if (p) document.querySelector("#wp-risk").value = p.risk_level;
    };
    page.querySelector("#wp-add").onclick = () => edit(null);
    page.querySelectorAll("[data-edit]").forEach((b) => (b.onclick = () => edit(list.find((x) => x.id == b.dataset.edit))));
  },

  /**
   * 【选做2】密文凭证文件安全审计页。
   * @param {HTMLElement} page 页面容器
   */
  async vault(page) {
    const v = await apiRequest("/api/admin/vault");
    page.innerHTML = `<div class="card"><h3>密文凭证文件审计</h3>
      <div class="grid grid-3" style="margin-bottom:18px">
        <div><div class="stat-label">文件状态</div><div class="stat-value">${v.exists ? "✅ 已加密" : "❌ 不存在"}</div></div>
        <div><div class="stat-label">加密记录数</div><div class="stat-value">${v.record_count} 条</div></div>
        <div><div class="stat-label">文件大小</div><div class="stat-value">${(v.file_size_bytes / 1024).toFixed(1)} KB</div></div>
      </div>
      <p class="muted">文件路径：${escapeHtml(v.file_path)}</p>
      <p class="muted" style="margin:6px 0 14px">加密算法：${escapeHtml(v.algorithm)}</p>
      <div class="stat-label" style="margin-bottom:6px">磁盘密文内容预览（无任何明文卡号/密码）：</div>
      <div class="vault-pre">${escapeHtml(v.ciphertext_preview)}</div></div>
      <div class="card"><h3>验证流程说明</h3><ol style="line-height:2.2;padding-left:20px">
        <li>主口令经 PBKDF2-HMAC-SHA256（12 万次迭代）派生 256 位密钥</li>
        <li>每个用户的卡号、密码分别做字段级 Fernet(AES-128-CBC + HMAC-SHA256) 加密</li>
        <li>整个凭证 JSON 再做一次文件级加密后写入 credentials.enc（双层加密）</li>
        <li>登录 / 转账时：读取密文文件 → 文件级解密 → 字段级解密 → 比对卡号与密码</li>
        <li>同时校验数据库中的 bcrypt 加盐哈希，两者都通过才算验证成功</li></ol></div>`;
  },
};

/**
 * 处理储户列表中的操作按钮（冻结/解冻/重置密码/存取款）。
 * @param {DOMStringMap} data 按钮上的 data-* 属性（act、id、name）
 * @param {function} reload 操作完成后的刷新函数
 */
async function handleCustomerAction(data, reload) {
  try {
    if (data.act === "freeze" || data.act === "unfreeze") {
      const r = await apiRequest(`/api/admin/customers/${data.id}/${data.act}`, { method: "POST" });
      showToast(r.message, "success");
      reload();
    } else if (data.act === "reset") {
      openModal(`重置密码 - ${data.name}`, `<div class="form"><label>新密码<input id="rp-pw" value="123456"/></label></div>`, async (body) => {
        const r = await apiRequest(`/api/admin/customers/${data.id}/reset-password`, { method: "POST", body: { new_password: fieldValue(body, "rp-pw") } });
        showToast(r.message, "success");
      });
    } else if (data.act === "adjust") {
      openModal(`柜台存取款 - ${data.name}`, `<div class="form">
        <label>金额（正数存入，负数支取）<input id="aj-amount" type="number" step="0.01"/></label>
        <label>备注<input id="aj-remark" value="柜台现金存取"/></label></div>`, async (body) => {
        const r = await apiRequest(`/api/admin/customers/${data.id}/adjust`, { method: "POST",
          body: { amount: Number(fieldValue(body, "aj-amount")), remark: fieldValue(body, "aj-remark") } });
        showToast(r.message + " 最新余额 " + formatMoney(r.balance), "success");
        reload();
      });
    }
  } catch (err) {
    showToast(err.message, "error");
  }
}
