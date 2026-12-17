/**
 * 文件: customer.js
 * 功能: 储户端各功能页面渲染与交互：账户总览、交易明细、余额预测、
 *       定期产品与存单、理财超市与持仓、转账、修改密码。
 */

/** 理财风险等级对应的展示颜色 */
const RISK_COLORS = { PRINCIPAL_PROTECTED: "#17a34a", LOW: "#1f4fd1", MEDIUM: "#f59e0b", HIGH: "#e5484d" };

/** 储户端页面渲染函数注册表：菜单 key -> 渲染函数 */
const CustomerPages = {
  /**
   * 账户总览页：资产卡片、资产分布环形图、最近交易。
   * @param {HTMLElement} page 页面容器
   */
  async overview(page) {
    const [acc, tx] = await Promise.all([
      apiRequest("/api/customer/account"),
      apiRequest("/api/customer/transactions?limit=6"),
    ]);
    page.innerHTML = `
      <div class="grid grid-4">
        <div class="card hero"><div class="stat-label">总资产（元）</div>
          <div class="stat-value">${formatMoney(acc.total_assets)}</div>
          <div class="stat-sub">户名：${escapeHtml(acc.username)} ｜ 卡号：${acc.card_number}</div></div>
        <div class="card"><div class="stat-label">活期余额</div><div class="stat-value">${formatMoney(acc.balance)}</div>
          <div class="stat-sub">可用于转账、定期、理财</div></div>
        <div class="card"><div class="stat-label">定期存款</div><div class="stat-value">${formatMoney(acc.fixed_total)}</div>
          <div class="stat-sub">持有 ${acc.fixed_count} 笔存单</div></div>
        <div class="card"><div class="stat-label">理财持仓（含浮动收益）</div><div class="stat-value">${formatMoney(acc.wealth_total)}</div>
          <div class="stat-sub">持有 ${acc.wealth_count} 款 ｜ 浮动收益 <span class="${acc.wealth_profit >= 0 ? "text-up" : "text-down"}">${acc.wealth_profit >= 0 ? "+" : ""}${formatMoney(acc.wealth_profit)}</span></div></div>
      </div>
      <div class="grid grid-2">
        <div class="card"><h3>资产分布</h3><div id="asset-donut"></div></div>
        <div class="card"><h3>快捷服务</h3>
          <div class="grid grid-2">
            <button class="btn btn-primary" data-go="transfer">💸 转账汇款</button>
            <button class="btn btn-primary" data-go="fixedPlans">🏦 活期转定期</button>
            <button class="btn btn-primary" data-go="wealthMarket">📊 购买理财</button>
            <button class="btn btn-primary" data-go="forecast">📈 余额预测</button>
          </div>
          <p class="muted" style="margin-top:16px">开户日期：${escapeHtml(acc.created_at)} ｜ 累计操作记录 ${acc.transaction_count} 条</p>
        </div>
      </div>
      <div class="card"><h3>最近交易 <button class="btn btn-ghost btn-sm" data-go="transactions">查看全部 ›</button></h3>
        ${renderTxTable(tx.items)}</div>`;
    renderDonutChart(page.querySelector("#asset-donut"), [
      { label: "活期", value: acc.balance, color: "#1f4fd1" },
      { label: "定期", value: acc.fixed_total, color: "#17a34a" },
      { label: "理财", value: acc.wealth_total, color: "#f5a524" },
    ], "资产构成");
    page.querySelectorAll("[data-go]").forEach((b) => (b.onclick = () => App.navigate(b.dataset.go)));
  },

  /**
   * 交易明细页：支持按月份、收支方向与类型筛选，统计月度收支汇总，按时间/金额归并排序。
   * @param {HTMLElement} page 页面容器
   */
  async transactions(page) {
    page.innerHTML = `
      <div id="tx-summary" class="grid grid-4" style="margin-bottom:16px"></div>
      <div class="card">
        <div class="toolbar">
          <select id="tx-month"><option value="">全部月份</option></select>
          <select id="tx-dir"><option value="">全部收支</option><option value="income">仅看收入</option><option value="expense">仅看支出</option></select>
          <select id="tx-type"><option value="">全部类型</option></select>
          <select id="tx-sort"><option value="time">按时间排序</option><option value="amount">按金额排序</option></select>
          <select id="tx-order"><option value="desc">降序</option><option value="asc">升序</option></select>
          <span class="muted">（排序由后端稳定归并排序算法完成）</span>
        </div>
        <div id="tx-table"></div>
      </div>`;
    const load = async () => {
      const monthVal = page.querySelector("#tx-month").value;
      const dirVal = page.querySelector("#tx-dir").value;
      const typeVal = page.querySelector("#tx-type").value;
      const params = new URLSearchParams({
        sort_by: page.querySelector("#tx-sort").value,
        order: page.querySelector("#tx-order").value,
        limit: 300,
      });
      if (monthVal) params.set("month", monthVal);
      if (dirVal) params.set("direction", dirVal);
      if (typeVal) params.set("tx_type", typeVal);
      const data = await apiRequest("/api/customer/transactions?" + params);
      const monthSel = page.querySelector("#tx-month");
      if (monthSel.options.length === 1 && data.available_months) {
        data.available_months.forEach((m) => monthSel.add(new Option(m + " 月", m)));
      }
      const typeSel = page.querySelector("#tx-type");
      if (typeSel.options.length === 1) {
        Object.entries(data.type_labels).forEach(([k, v]) => typeSel.add(new Option(v, k)));
      }
      const s = data.summary || { month: "全部月份", total_income: 0, total_expense: 0, net_flow: 0, income_count: 0, expense_count: 0 };
      const netCls = s.net_flow >= 0 ? "text-up" : "text-down";
      page.querySelector("#tx-summary").innerHTML = `
        <div class="card" style="margin-bottom:0"><div class="stat-label">${escapeHtml(s.month)}总收入</div>
          <div class="stat-value text-up">+${formatMoney(s.total_income)}</div><div class="stat-sub">收入 ${s.income_count} 笔</div></div>
        <div class="card" style="margin-bottom:0"><div class="stat-label">${escapeHtml(s.month)}总支出</div>
          <div class="stat-value text-down">-${formatMoney(s.total_expense)}</div><div class="stat-sub">支出 ${s.expense_count} 笔</div></div>
        <div class="card" style="margin-bottom:0"><div class="stat-label">${escapeHtml(s.month)}净收支</div>
          <div class="stat-value ${netCls}">${s.net_flow >= 0 ? "+" : ""}${formatMoney(s.net_flow)}</div><div class="stat-sub">收入减支出</div></div>
        <div class="card" style="margin-bottom:0"><div class="stat-label">筛选记录数</div>
          <div class="stat-value">${data.total} 笔</div><div class="stat-sub">支持按月导出核对</div></div>`;
      page.querySelector("#tx-table").innerHTML = renderTxTable(data.items);
    };
    page.querySelectorAll("select").forEach((s) => (s.onchange = load));
    await load();
  },

  /**
   * 【选做1】余额预测分析页。
   * @param {HTMLElement} page 页面容器
   */
  async forecast(page) {
    page.innerHTML = `<div class="card">
      <div class="toolbar">
        <label class="muted">预测口径 <select id="fc-scope">
          <option value="total">总资产（活期 + 定期 + 理财）</option>
          <option value="demand">活期余额（可用资金）</option></select></label>
        <label class="muted">预测算法 <select id="fc-method">
          <option value="linear">最小二乘线性回归 (OLS)</option>
          <option value="holt">Holt 阻尼趋势指数平滑</option>
          <option value="wma">加权移动平均 (WMA)</option></select></label>
        <label class="muted">预测天数 <select id="fc-days">
          <option>7</option><option selected>14</option><option>30</option><option>60</option></select></label>
      </div>
      <div id="fc-stats" class="grid grid-4"></div>
      <div id="fc-chart" class="chart-box"></div>
      <div class="chart-legend"><span><span class="legend-dot" style="background:#1f4fd1"></span>历史日终值</span>
        <span><span class="legend-dot" style="background:#f5a524"></span>预测值</span>
        <span><span class="legend-dot" style="background:rgba(245,165,36,.25)"></span>95% 置信区间</span></div>
    </div>
    <div class="card"><h3>智能分析建议</h3><div id="fc-advice" class="advice"></div>
      <p class="muted" style="margin-top:12px;line-height:1.8;font-size:12px">
        预测原理：预测值 = 当前值 + 收支行为趋势（统计模型） + 已知现金流（利率公式）。
        买理财 / 存定期 / 赎回只是本人资金搬家，已从趋势中剔除；定期与理财按预期年化收益计提，定期到期回款在到期日计入活期。</p></div>
    <div class="card"><h3>预测明细</h3><div id="fc-table" class="table-wrap"></div></div>`;
    const load = async () => {
      const scope = page.querySelector("#fc-scope").value;
      const method = page.querySelector("#fc-method").value;
      const days = page.querySelector("#fc-days").value;
      const r = await apiRequest(`/api/customer/forecast?method=${method}&days=${days}&scope=${scope}`);
      const changeCls = r.predicted_change >= 0 ? "text-up" : "text-down";
      const trendText = { UPWARD: "📈 净流入", DOWNWARD: "📉 净流出", STABLE: "➖ 平稳" }[r.trend_status];
      const valueName = r.scope === "total" ? "总资产" : "活期余额";
      const r2Text = r.r_squared === null ? "—" : r.r_squared;
      const r2Note = r.r_squared === null ? "序列无波动，R² 无定义" : `RMSE ${formatMoney(r.rmse)}`;
      page.querySelector("#fc-stats").innerHTML = `
        <div><div class="stat-label">当前${valueName}</div><div class="stat-value">${formatMoney(r.current_balance)}</div>
          <div class="stat-sub">${r.scope === "total" ? `含定期/理财本金 ${formatMoney(r.invested_principal)}` : "可用于转账与消费"}</div></div>
        <div><div class="stat-label">${r.horizon_days} 天后预测</div><div class="stat-value">${formatMoney(r.predicted_end_balance)}</div>
          <div class="stat-sub ${changeCls}">${r.predicted_change >= 0 ? "+" : ""}${formatMoney(r.predicted_change)}</div></div>
        <div><div class="stat-label">收支趋势（已剔除内部划转）</div><div class="stat-value">${trendText}</div>
          <div class="stat-sub">${formatMoney(r.daily_slope)} / 天${r.daily_expected_yield ? ` ｜ 理财定期日均收益 ${formatMoney(r.daily_expected_yield)}` : ""}</div></div>
        <div><div class="stat-label">拟合优度 R²</div><div class="stat-value">${r2Text}</div>
          <div class="stat-sub">${r2Note} ｜ 样本 ${r.data_points} 天${r.low_confidence ? " ⚠ 数据偏少" : ""}</div></div>`;
      renderForecastChart(page.querySelector("#fc-chart"), r.history, r.forecast);
      page.querySelector("#fc-advice").textContent = r.advice;
      page.querySelector("#fc-table").innerHTML = `<table><tr><th>日期</th><th>预测${valueName}</th><th>下限</th><th>上限</th></tr>
        ${r.forecast.map((f) => `<tr><td>${f.date}</td><td>${formatMoney(f.predicted_balance)}</td>
          <td class="muted">${formatMoney(f.lower_bound)}</td><td class="muted">${formatMoney(f.upper_bound)}</td></tr>`).join("")}</table>`;
    };
    page.querySelectorAll("select").forEach((s) => (s.onchange = load));
    await load();
  },

  /**
   * 定期产品页：展示半年/一年/三年/五年期产品，可活期转定期。
   * @param {HTMLElement} page 页面容器
   */
  async fixedPlans(page) {
    const [plans, acc] = await Promise.all([apiRequest("/api/customer/fixed/plans"), apiRequest("/api/customer/account")]);
    page.innerHTML = `<div class="card"><h3>定期存款产品 <span class="muted" style="font-size:13px;font-weight:400">可用活期余额：${formatMoney(acc.balance)}</span></h3>
      <div class="grid grid-4">${plans.map((p) => `
        <div class="product-card">
          <div class="product-name">${escapeHtml(p.name)}</div>
          <div class="product-rate">${formatRate(p.annual_rate)}</div>
          <div class="muted">年化利率 ｜ 存期 ${p.term_months} 个月 ｜ ${formatMoney(p.min_amount)} 起存</div>
          <div class="product-desc">${escapeHtml(p.description)}</div>
          <button class="btn btn-primary" data-plan="${p.id}">立即存入</button>
        </div>`).join("")}</div></div>`;
    page.querySelectorAll("[data-plan]").forEach((btn) => {
      btn.onclick = () => {
        const plan = plans.find((p) => p.id == btn.dataset.plan);
        openModal("活期转定期 - " + plan.name, `
          <div class="form"><p class="muted" style="margin-bottom:12px">年化 ${formatRate(plan.annual_rate)}，可用活期 ${formatMoney(acc.balance)}</p>
          <label>存入金额（元）<input id="fd-amount" type="number" min="${plan.min_amount}" step="0.01" placeholder="不低于 ${plan.min_amount}"/></label>
          <p id="fd-preview" class="muted" style="margin-bottom:10px"></p>
          <label>交易密码<input id="fd-password" type="password" placeholder="请输入登录密码确认交易" required/></label></div>`, async (body) => {
          const amount = Number(fieldValue(body, "fd-amount"));
          const password = fieldValue(body, "fd-password");
          if (!password) { showToast("请输入交易密码", "error"); return false; }
          const r = await apiRequest("/api/customer/fixed/deposits", { method: "POST", body: { plan_id: plan.id, amount, password } });
          showToast(r.message, "success");
          App.navigate("fixedDeposits");
        });
        // 实时预估到期利息
        const input = document.querySelector("#fd-amount");
        input.oninput = () => {
          const v = Number(input.value || 0);
          document.querySelector("#fd-preview").textContent = `到期预计利息：${formatMoney(v * plan.annual_rate * plan.term_months / 12)}`;
        };
      };
    });
  },

  /**
   * 我的定期存单页：可定期转活期（到期/提前支取）。
   * @param {HTMLElement} page 页面容器
   */
  async fixedDeposits(page) {
    const list = await apiRequest("/api/customer/fixed/deposits");
    page.innerHTML = `<div class="card"><h3>我的定期存单 <button class="btn btn-primary btn-sm" id="go-plans">＋ 新存定期</button></h3>
      <div class="table-wrap">${list.length ? `<table><tr><th>存单号</th><th>产品</th><th>本金</th><th>年利率</th><th>起息日</th><th>到期日</th>
        <th>到期利息</th><th>状态</th><th>操作</th></tr>
        ${list.map((d) => `<tr><td>FD-${d.id}</td><td>${escapeHtml(d.plan_name)}</td><td>${formatMoney(d.principal)}</td>
          <td>${formatRate(d.annual_rate)}</td><td>${d.start_date.slice(0, 10)}</td><td>${d.maturity_date.slice(0, 10)}</td>
          <td>${d.status === "ACTIVE" ? formatMoney(d.expected_interest) : formatMoney(d.interest_earned) + "（已结）"}</td>
          <td>${d.status === "ACTIVE" ? (d.is_matured ? '<span class="tag tag-ok">已到期</span>' : '<span class="tag tag-LOW">持有中</span>') : '<span class="tag tag-gray">已转活期</span>'}</td>
          <td>${d.status === "ACTIVE" ? `<button class="btn btn-ghost btn-sm" data-redeem="${d.id}">转活期</button>` : ""}</td></tr>`).join("")}</table>`
        : '<p class="muted">暂无定期存单。</p>'}</div></div>`;
    page.querySelector("#go-plans").onclick = () => App.navigate("fixedPlans");
    page.querySelectorAll("[data-redeem]").forEach((btn) => {
      btn.onclick = () => {
        const d = list.find((x) => x.id == btn.dataset.redeem);
        const tip = d.is_matured
          ? `存单已到期，将按定期利率结息 <b>${formatMoney(d.expected_interest)}</b>。`
          : `存单尚未到期（已持有 ${d.held_days} 天），<b style="color:#e5484d">提前支取将按活期利率 0.35% 计息</b>，可得利息约 <b>${formatMoney(d.early_interest)}</b>，损失定期利息约 ${formatMoney(d.expected_interest - d.early_interest)}。`;
        openModal("定期转活期确认", `<div class="form"><p style="line-height:1.8;margin-bottom:12px">${tip}</p>
          <label>交易密码<input id="fdr-password" type="password" placeholder="请输入登录密码确认转出" required/></label></div>`, async (body) => {
          const password = fieldValue(body, "fdr-password");
          if (!password) { showToast("请输入交易密码", "error"); return false; }
          const r = await apiRequest(`/api/customer/fixed/deposits/${d.id}/redeem`, { method: "POST", body: { password } });
          showToast(r.message, "success");
          App.navigate("fixedDeposits");
        }, "确认转出");
      };
    });
  },

  /**
   * 理财超市页：按风险等级筛选、按收益率/起购金额排序（后端快速排序），可购买。
   * @param {HTMLElement} page 页面容器
   */
  async wealthMarket(page) {
    page.innerHTML = `<div class="card">
      <div class="toolbar">
        <div class="chip-tabs" id="risk-tabs">
          <span class="chip active" data-risk="">全部</span>
          <span class="chip" data-risk="PRINCIPAL_PROTECTED">🛡 保本收益</span>
          <span class="chip" data-risk="LOW">低风险</span>
          <span class="chip" data-risk="MEDIUM">中风险</span>
          <span class="chip" data-risk="HIGH">高风险</span>
        </div>
        <select id="wm-sort"><option value="risk">按风险等级</option><option value="rate">按预期收益率</option><option value="min">按起购金额</option></select>
        <select id="wm-order"><option value="asc">升序</option><option value="desc">降序</option></select>
      </div>
      <div id="wm-list" class="grid grid-4"></div></div>`;
    let risk = "";
    let products = [];
    const load = async () => {
      const params = new URLSearchParams({ sort_by: page.querySelector("#wm-sort").value, order: page.querySelector("#wm-order").value });
      if (risk) params.set("risk_level", risk);
      products = (await apiRequest("/api/customer/wealth/products?" + params)).items;
      page.querySelector("#wm-list").innerHTML = products.map((p) => `
        <div class="product-card">
          <div><span class="tag tag-${p.risk_level}">${p.risk_label}</span> <span class="muted" style="font-size:12px">${p.code}</span></div>
          <div class="product-name">${escapeHtml(p.name)}</div>
          <div class="product-rate">${formatRate(p.expected_return_rate)}</div>
          <div class="muted">预期年化 ｜ ${formatMoney(p.min_purchase)} 起购 ｜ ${p.lock_days ? "建议持有 " + p.lock_days + " 天" : "随时转出"}</div>
          <div class="product-desc">${escapeHtml(p.description)}</div>
          <button class="btn btn-primary" data-buy="${p.id}">购买</button>
        </div>`).join("") || '<p class="muted">暂无产品</p>';
      page.querySelectorAll("[data-buy]").forEach((btn) => (btn.onclick = () => openBuyModal(products.find((p) => p.id == btn.dataset.buy))));
    };
    page.querySelectorAll("#risk-tabs .chip").forEach((chip) => {
      chip.onclick = () => {
        page.querySelectorAll("#risk-tabs .chip").forEach((c) => c.classList.remove("active"));
        chip.classList.add("active");
        risk = chip.dataset.risk;
        load();
      };
    });
    page.querySelectorAll("select").forEach((s) => (s.onchange = load));
    await load();
  },

  /**
   * 我的理财持仓页：显示持仓与估算收益，可部分/全部转出。
   * @param {HTMLElement} page 页面容器
   */
  async wealthHoldings(page) {
    const list = await apiRequest("/api/customer/wealth/holdings");
    page.innerHTML = `<div class="card"><h3>我的理财持仓 <button class="btn btn-primary btn-sm" id="go-market">＋ 购买理财</button></h3>
      <div class="table-wrap">${list.length ? `<table><tr><th>产品</th><th>风险等级</th><th>持有本金</th><th>预期年化</th><th>持有天数</th>
        <th>估算收益</th><th>操作</th></tr>
        ${list.map((h) => `<tr><td>${escapeHtml(h.name)}<div class="muted" style="font-size:12px">${h.code}</div></td>
          <td><span class="tag tag-${h.risk_level}">${h.risk_label}</span></td><td>${formatMoney(h.amount)}</td>
          <td>${formatRate(h.expected_return_rate)}</td><td>${h.held_days} 天${h.held_days < h.lock_days ? `<div class="muted" style="font-size:12px">建议持有 ${h.lock_days} 天</div>` : ""}</td>
          <td class="${h.estimated_profit >= 0 ? "text-up" : "text-down"}">${formatMoney(h.estimated_profit)}</td>
          <td><button class="btn btn-ghost btn-sm" data-redeem="${h.product_id}">转出</button></td></tr>`).join("")}</table>`
        : '<p class="muted">暂无理财持仓。</p>'}</div></div>`;
    page.querySelector("#go-market").onclick = () => App.navigate("wealthMarket");
    page.querySelectorAll("[data-redeem]").forEach((btn) => {
      btn.onclick = () => {
        const h = list.find((x) => x.product_id == btn.dataset.redeem);
        openModal("理财转出 - " + h.name, `<div class="form">
          <p class="muted" style="margin-bottom:12px">持有本金 ${formatMoney(h.amount)}，估算收益 ${formatMoney(h.estimated_profit)}${h.held_days < h.lock_days ? "，<b style='color:#e5484d'>未满建议持有期，收益将打五折</b>" : ""}</p>
          <label>转出金额（留空则全额转出）<input id="wr-amount" type="number" step="0.01" max="${h.amount}" placeholder="最多 ${h.amount}"/></label>
          <label>交易密码<input id="wr-password" type="password" placeholder="请输入登录密码确认转出" required/></label></div>`,
          async (body) => {
            const v = fieldValue(body, "wr-amount");
            const password = fieldValue(body, "wr-password");
            if (!password) { showToast("请输入交易密码", "error"); return false; }
            const r = await apiRequest("/api/customer/wealth/redeem", { method: "POST", body: { product_id: h.product_id, amount: v ? Number(v) : null, password } });
            showToast(r.message, "success");
            App.navigate("wealthHoldings");
          }, "确认转出");
      };
    });
  },

  /**
   * 转账页：实时核验收款账号、二次输入交易密码、校验转账条件。
   * @param {HTMLElement} page 页面容器
   */
  async transfer(page) {
    const acc = await apiRequest("/api/customer/account");
    page.innerHTML = `<div class="grid grid-2"><div class="card"><h3>行内转账</h3>
      <form id="tf-form" class="form" autocomplete="off">
        <label>付款账户<input value="${acc.card_number}（${escapeHtml(acc.username)}）可用余额 ${formatMoney(acc.balance)}" disabled/></label>
        <label>收款卡号<input id="tf-card" placeholder="请输入 12 位收款卡号" maxlength="32" required/></label>
        <div id="tf-verify"></div>
        <label>转账金额（元）<input id="tf-amount" type="number" step="0.01" min="0.01" required/></label>
        <label>转账附言<input id="tf-remark" value="网上银行转账" maxlength="60"/></label>
        <label>交易密码<input id="tf-password" type="password" placeholder="请输入登录密码确认" required/></label>
        <button class="btn btn-primary btn-block" type="submit">确认转账</button>
      </form></div>
      <div class="card"><h3>转账须知</h3><ul style="line-height:2.2;padding-left:18px" class="muted">
        <li>收款账号须为本行有效储户卡号，系统将实时核验并显示脱敏户名</li>
        <li>不能向本人账户转账；收款账户冻结时无法收款</li>
        <li>单笔限额 ¥200,000，单日累计限额 ¥500,000</li>
        <li>转账金额不得超过活期可用余额</li>
        <li>需输入交易密码进行二次身份验证</li>
        <li>扣款、入账与双方流水在同一数据库事务中完成，失败自动回滚</li></ul></div></div>`;
    const cardInput = page.querySelector("#tf-card");
    const verifyBox = page.querySelector("#tf-verify");
    let verified = false;
    // 收款卡号输入完成后实时核验
    cardInput.onblur = async () => {
      const card = cardInput.value.trim();
      if (!card) { verifyBox.innerHTML = ""; return; }
      const r = await apiRequest("/api/customer/transfer/verify?card_number=" + encodeURIComponent(card));
      verified = r.valid;
      verifyBox.innerHTML = r.valid
        ? `<div class="verify-box verify-ok">✔ 收款人：${escapeHtml(r.masked_name)}，请核对后转账</div>`
        : `<div class="verify-box verify-bad">✘ ${escapeHtml(r.message)}</div>`;
    };
    page.querySelector("#tf-form").onsubmit = async (e) => {
      e.preventDefault();
      await cardInput.onblur();
      if (!verified) { showToast("请输入正确的收款账号", "error"); return; }
      const amount = Number(page.querySelector("#tf-amount").value);
      const body = {
        target_card_number: cardInput.value.trim(),
        amount,
        remark: page.querySelector("#tf-remark").value || "网上银行转账",
        password: page.querySelector("#tf-password").value,
      };
      openModal("确认转账", `<p style="line-height:2">向 <b>${escapeHtml(body.target_card_number)}</b> 转账 <b style="color:#e5484d;font-size:18px">${formatMoney(amount)}</b><br/>附言：${escapeHtml(body.remark)}</p>`,
        async () => {
          const r = await apiRequest("/api/customer/transfer", { method: "POST", body });
          showToast(r.message, "success");
          App.navigate("transfer");
        }, "确认转账");
    };
  },

  /**
   * 修改密码页。
   * @param {HTMLElement} page 页面容器
   */
  async password(page) {
    page.innerHTML = `<div class="card"><h3>修改登录密码</h3>
      <form id="pw-form" class="form">
        <label>原密码<input id="pw-old" type="password" required/></label>
        <label>新密码（至少 6 位）<input id="pw-new" type="password" minlength="6" required/></label>
        <label>确认新密码<input id="pw-confirm" type="password" minlength="6" required/></label>
        <button class="btn btn-primary" type="submit">确认修改</button>
        <p class="hint">新密码将以 bcrypt 哈希保存到数据库，并经 AES(Fernet) 加密同步写入密文凭证文件。</p>
      </form></div>`;
    page.querySelector("#pw-form").onsubmit = async (e) => {
      e.preventDefault();
      const oldPw = page.querySelector("#pw-old").value;
      const newPw = page.querySelector("#pw-new").value;
      if (newPw !== page.querySelector("#pw-confirm").value) { showToast("两次输入的新密码不一致", "error"); return; }
      try {
        const r = await apiRequest("/api/auth/change-password", { method: "POST", body: { old_password: oldPw, new_password: newPw } });
        showToast(r.message, "success");
        e.target.reset();
      } catch (err) { showToast(err.message, "error"); }
    };
  },
};

/**
 * 打开理财购买弹窗。
 * @param {object} p 理财产品对象
 */
function openBuyModal(p) {
  const riskWarn = p.risk_level === "HIGH" ? '<p class="verify-box verify-bad">⚠ 高风险产品净值波动较大，可能出现本金亏损，请审慎投资。</p>' : "";
  openModal("购买理财 - " + p.name, `<div class="form">
    <p style="margin-bottom:12px"><span class="tag tag-${p.risk_level}">${p.risk_label}</span> 预期年化 <b>${formatRate(p.expected_return_rate)}</b> ｜ ${formatMoney(p.min_purchase)} 起购</p>
    ${riskWarn}<label>购买金额（元）<input id="wb-amount" type="number" step="0.01" min="${p.min_purchase}"/></label>
    <label>交易密码<input id="wb-password" type="password" placeholder="请输入登录密码确认购买" required/></label></div>`,
    async (body) => {
      const amount = Number(fieldValue(body, "wb-amount"));
      const password = fieldValue(body, "wb-password");
      if (!password) { showToast("请输入交易密码", "error"); return false; }
      const r = await apiRequest("/api/customer/wealth/buy", { method: "POST", body: { product_id: p.id, amount, password } });
      showToast(r.message, "success");
      App.navigate("wealthHoldings");
    }, "确认购买");
}

/**
 * 渲染交易流水表格。
 * @param {Array<object>} items 交易记录
 * @returns {string} 表格 HTML
 */
function renderTxTable(items) {
  if (!items.length) return '<p class="muted">暂无交易记录。</p>';
  return `<div class="table-wrap"><table><tr><th>时间</th><th>类型</th><th>金额</th><th>交易后余额</th><th>对方/产品</th><th>摘要</th></tr>
    ${items.map((t) => `<tr><td>${t.created_at}</td><td>${t.tx_type_label}</td>
      <td class="${t.amount > 0 ? "text-up" : t.amount < 0 ? "text-down" : "muted"}">${t.amount > 0 ? "+" : ""}${formatMoney(t.amount)}</td>
      <td>${formatMoney(t.balance_after)}</td><td class="muted">${escapeHtml(t.counterparty_card || "-")}</td>
      <td>${escapeHtml(t.remark)}</td></tr>`).join("")}</table></div>`;
}
