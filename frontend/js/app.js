/**
 * 文件: app.js
 * 功能: 前端应用主控：登录/退出流程、按角色渲染分级菜单、页面路由切换。
 */

/** 储户端分级菜单配置：一级分组 -> 二级菜单项 */
const CUSTOMER_MENU = [
  { group: "🏠 账户查询", items: [
    { key: "overview", title: "账户总览" },
    { key: "transactions", title: "交易明细" },
    { key: "forecast", title: "余额预测分析" },
  ] },
  { group: "🏦 定活期互转", items: [
    { key: "fixedPlans", title: "定期产品" },
    { key: "fixedDeposits", title: "我的定期" },
  ] },
  { group: "📊 理财服务", items: [
    { key: "wealthMarket", title: "理财超市" },
    { key: "wealthHoldings", title: "我的持仓" },
  ] },
  { group: "💸 转账汇款", items: [{ key: "transfer", title: "行内转账" }] },
  { group: "🔒 安全设置", items: [{ key: "password", title: "修改密码" }] },
];

/** 管理员端分级菜单配置 */
const ADMIN_MENU = [
  { group: "📋 运营中心", items: [{ key: "overview", title: "运营概览" }] },
  { group: "👥 储户管理", items: [{ key: "customers", title: "储户列表" }] },
  { group: "🧾 产品管理", items: [
    { key: "fixedPlans", title: "定期方案" },
    { key: "wealthProducts", title: "理财产品" },
  ] },
  { group: "🛡 安全审计", items: [{ key: "vault", title: "密文凭证文件" }] },
];

/** 应用主控对象 */
const App = {
  /** 当前登录用户信息 */
  user: null,
  /** 当前角色的菜单配置 */
  menu: [],
  /** 当前角色的页面渲染函数表 */
  pages: {},
  /** 登录页当前选择的角色 */
  loginRole: "customer",

  /** 初始化：绑定事件并根据本地令牌决定显示登录页或主界面 */
  init() {
    this.bindLogin();
    document.getElementById("logout-btn").onclick = () => this.logout();
    const saved = localStorage.getItem(USER_KEY);
    if (localStorage.getItem(TOKEN_KEY) && saved) {
      this.enter(JSON.parse(saved));
    }
  },

  /** 绑定登录表单、密码可见切换、演示账号快捷填充与角色切换事件 */
  bindLogin() {
    const cardInput = document.getElementById("login-card");
    const pwInput = document.getElementById("login-password");
    const togglePwBtn = document.getElementById("toggle-pw");
    const switchRole = (role, autoFillCard = true) => {
      document.querySelectorAll(".role-btn").forEach((b) => b.classList.toggle("active", b.dataset.role === role));
      this.loginRole = role;
      if (autoFillCard) cardInput.value = role === "admin" ? "admin001" : "622202000001";
      cardInput.placeholder = role === "admin" ? "请输入管理员账号" : "请输入银行卡号";
    };

    document.querySelectorAll(".role-btn").forEach((btn) => {
      btn.onclick = () => switchRole(btn.dataset.role, true);
    });

    // 密码显示/隐藏切换
    if (togglePwBtn) {
      togglePwBtn.onclick = () => {
        const isHidden = pwInput.type === "password";
        pwInput.type = isHidden ? "text" : "password";
        togglePwBtn.textContent = isHidden ? "🙈" : "👁";
      };
    }

    // 演示账号一键填充
    document.querySelectorAll(".demo-chip").forEach((chip) => {
      chip.onclick = () => {
        switchRole(chip.dataset.fillRole, false);
        cardInput.value = chip.dataset.fillCard;
        pwInput.value = chip.dataset.fillPw;
        document.getElementById("login-error").textContent = "";
      };
    });

    document.getElementById("login-form").onsubmit = async (e) => {
      e.preventDefault();
      const errBox = document.getElementById("login-error");
      errBox.textContent = "";
      try {
        const r = await apiRequest("/api/auth/login", { method: "POST", body: {
          card_number: cardInput.value.trim(),
          password: pwInput.value,
        } });
        localStorage.setItem(TOKEN_KEY, r.access_token);
        localStorage.setItem(USER_KEY, JSON.stringify(r.user));
        pwInput.value = "";
        pwInput.type = "password";
        showToast(`欢迎您，${r.user.username}！`, "success");
        this.enter(r.user);
      } catch (err) {
        // 显示密码错误剩余次数或冻结提示
        errBox.textContent = err.message;
      }
    };
  },

  /**
   * 进入主界面。
   * @param {object} user 登录用户信息
   */
  enter(user) {
    this.user = user;
    const isAdmin = user.role === "admin";
    this.menu = isAdmin ? ADMIN_MENU : CUSTOMER_MENU;
    this.pages = isAdmin ? AdminPages : CustomerPages;
    document.getElementById("login-view").classList.add("hidden");
    document.getElementById("app-view").classList.remove("hidden");
    document.getElementById("user-avatar").textContent = user.username.slice(0, 1);
    document.getElementById("user-name").textContent = user.username + (isAdmin ? "（管理员）" : "");
    document.getElementById("user-card").textContent = isAdmin ? "账号 " + user.card_number : "卡号 " + user.card_number;
    this.renderMenu();
    this.navigate("overview");
  },

  /** 渲染侧边栏分级菜单（一级分组可折叠展开） */
  renderMenu() {
    const nav = document.getElementById("menu");
    nav.innerHTML = this.menu.map((g, gi) => `
      <div class="menu-group" data-group="${gi}">
        <div class="menu-group-title"><span>${g.group}</span><span class="arrow">▼</span></div>
        <div class="menu-items">${g.items.map((it) => `<div class="menu-item" data-key="${it.key}">${it.title}</div>`).join("")}</div>
      </div>`).join("");
    nav.querySelectorAll(".menu-group-title").forEach((t) => (t.onclick = () => t.parentElement.classList.toggle("collapsed")));
    nav.querySelectorAll(".menu-item").forEach((it) => (it.onclick = () => this.navigate(it.dataset.key)));
  },

  /**
   * 切换到指定页面。
   * @param {string} key 页面标识
   */
  async navigate(key) {
    // 查找菜单分组与标题，用于面包屑
    let groupName = "";
    let title = key;
    this.menu.forEach((g) => g.items.forEach((it) => { if (it.key === key) { groupName = g.group; title = it.title; } }));
    document.querySelectorAll(".menu-item").forEach((it) => it.classList.toggle("active", it.dataset.key === key));
    document.getElementById("breadcrumb").textContent = `首页 / ${groupName.replace(/^\S+\s/, "")} / ${title}`;
    document.getElementById("page-title").textContent = title;
    const page = document.getElementById("page");
    page.innerHTML = '<div class="card muted">加载中...</div>';
    try {
      await this.pages[key](page);
    } catch (err) {
      page.innerHTML = `<div class="card"><p class="text-down">加载失败：${escapeHtml(err.message)}</p></div>`;
    }
  },

  /** 安全退出终端系统 */
  logout() {
    openModal("退出系统", "<p>确定要安全退出网上银行系统吗？</p>", async () => {
      try {
        const r = await apiRequest("/api/auth/logout", { method: "POST" });
        showToast(r.message, "success");
      } catch (e) { /* 令牌已失效时忽略 */ }
      localStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(USER_KEY);
      this.user = null;
      document.getElementById("app-view").classList.add("hidden");
      document.getElementById("login-view").classList.remove("hidden");
    }, "安全退出");
  },
};

document.addEventListener("DOMContentLoaded", () => App.init());
