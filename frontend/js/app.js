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

  /** 绑定登录/注册切换、密码可见切换、卡号注册检测与两次密码校验事件 */
  bindLogin() {
    const cardInput = document.getElementById("login-card");
    const pwInput = document.getElementById("login-password");
    const togglePwBtn = document.getElementById("toggle-pw");
    const loginForm = document.getElementById("login-form");
    const regForm = document.getElementById("register-form");
    const heading = document.getElementById("auth-heading");
    const subheading = document.getElementById("auth-subheading");

    /** 切换右侧面板模式：customer / admin / register */
    const switchMode = (mode, autoFillCard = true) => {
      document.querySelectorAll(".role-btn").forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
      if (mode === "register") {
        loginForm.classList.add("hidden");
        regForm.classList.remove("hidden");
        heading.textContent = "自助开户注册";
        subheading.textContent = "输入新卡号检测可用性，验证两次密码即可立即开通网银";
        return;
      }
      regForm.classList.add("hidden");
      loginForm.classList.remove("hidden");
      heading.textContent = "欢迎登录";
      subheading.textContent = "请选择登录身份并输入您的银行卡号与密码";
      this.loginRole = mode;
      if (autoFillCard) cardInput.value = mode === "admin" ? "admin001" : "622202000001";
      cardInput.placeholder = mode === "admin" ? "请输入管理员账号" : "请输入银行卡号";
    };

    document.querySelectorAll(".role-btn").forEach((btn) => {
      btn.onclick = () => switchMode(btn.dataset.mode, true);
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
        switchMode(chip.dataset.fillRole, false);
        cardInput.value = chip.dataset.fillCard;
        pwInput.value = chip.dataset.fillPw;
        document.getElementById("login-error").textContent = "";
      };
    });

    // 登录表单提交
    loginForm.onsubmit = async (e) => {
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

    // ==================== 新户注册表单逻辑 ====================
    const regCard = document.getElementById("reg-card");
    const regCardStatus = document.getElementById("reg-card-status");
    const regPw = document.getElementById("reg-password");
    const regConfirm = document.getElementById("reg-confirm");
    const regPwStatus = document.getElementById("reg-pw-status");
    const regError = document.getElementById("reg-error");
    let cardAvailable = false;

    /** 调用后端接口检测卡号是否已注册 */
    const checkRegCard = async () => {
      const card = regCard.value.trim();
      regError.textContent = "";
      if (card.length < 6) {
        cardAvailable = false;
        regCardStatus.className = "field-status bad";
        regCardStatus.textContent = card ? "✘ 卡号长度不能少于 6 位" : "";
        return false;
      }
      try {
        const r = await apiRequest("/api/auth/check-card?card_number=" + encodeURIComponent(card));
        cardAvailable = !r.registered;
        regCardStatus.className = "field-status " + (cardAvailable ? "ok" : "bad");
        regCardStatus.textContent = (cardAvailable ? "✔ " : "✘ ") + r.message;
        return cardAvailable;
      } catch (err) {
        cardAvailable = false;
        regCardStatus.className = "field-status bad";
        regCardStatus.textContent = "✘ " + err.message;
        return false;
      }
    };

    /** 实时校验两次输入的密码是否一致 */
    const checkRegPasswords = () => {
      const p1 = regPw.value;
      const p2 = regConfirm.value;
      if (!p1 && !p2) { regPwStatus.textContent = ""; return false; }
      if (p1.length < 6) {
        regPwStatus.className = "field-status bad";
        regPwStatus.textContent = "✘ 密码长度不能少于 6 位";
        return false;
      }
      if (!p2) { regPwStatus.textContent = ""; return false; }
      if (p1 !== p2) {
        regPwStatus.className = "field-status bad";
        regPwStatus.textContent = "✘ 两次输入的密码不一致";
        return false;
      }
      regPwStatus.className = "field-status ok";
      regPwStatus.textContent = "✔ 两次密码输入一致";
      return true;
    };

    regCard.onblur = checkRegCard;
    regPw.oninput = checkRegPasswords;
    regConfirm.oninput = checkRegPasswords;

    // 一键随机生成未注册的 12 位银行卡号
    document.getElementById("reg-gen-card").onclick = async () => {
      const randSuffix = String(Math.floor(100000 + Math.random() * 899999));
      regCard.value = "622202" + randSuffix;
      await checkRegCard();
    };

    // 提交注册
    regForm.onsubmit = async (e) => {
      e.preventDefault();
      regError.textContent = "";
      const isOkCard = await checkRegCard();
      if (!isOkCard) {
        regError.textContent = "该卡号已注册或格式不正确，请更换卡号后重试。";
        return;
      }
      if (!checkRegPasswords()) {
        regError.textContent = "两次输入的密码不一致或少于 6 位，请检查后重试。";
        return;
      }
      try {
        const r = await apiRequest("/api/auth/register", { method: "POST", body: {
          card_number: regCard.value.trim(),
          username: document.getElementById("reg-name").value.trim(),
          phone: document.getElementById("reg-phone").value.trim(),
          initial_balance: Number(document.getElementById("reg-balance").value || 0),
          password: regPw.value,
          confirm_password: regConfirm.value,
        } });
        showToast(r.message, "success");
        const newCard = r.card_number;
        regForm.reset();
        regCardStatus.textContent = "";
        regPwStatus.textContent = "";
        // 注册成功后自动切回储户登录并填入新卡号
        switchMode("customer", false);
        cardInput.value = newCard;
        pwInput.focus();
      } catch (err) {
        regError.textContent = err.message;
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
