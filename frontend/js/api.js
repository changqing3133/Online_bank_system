/**
 * 文件: api.js
 * 功能: 前端公共工具——封装带 JWT 的 HTTP 请求、金额格式化、提示框与通用弹窗。
 */

/** 本地存储中保存登录令牌的键名 */
const TOKEN_KEY = "starbank_token";
/** 本地存储中保存登录用户信息的键名 */
const USER_KEY = "starbank_user";

/**
 * 发送 API 请求（自动附加 Authorization 头并解析 JSON）。
 * @param {string} url 接口路径
 * @param {object} options fetch 选项（method、body 等），body 传对象会自动 JSON 序列化
 * @returns {Promise<any>} 接口返回的 JSON 数据；失败时抛出包含 detail 的 Error
 */
async function apiRequest(url, options = {}) {
  // 组装请求头
  const headers = { "Content-Type": "application/json" };
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) headers["Authorization"] = "Bearer " + token;
  const init = { method: options.method || "GET", headers };
  if (options.body !== undefined) init.body = JSON.stringify(options.body);

  const resp = await fetch(url, init);
  let data = null;
  try { data = await resp.json(); } catch (e) { data = null; }

  if (!resp.ok) {
    // 解析 FastAPI 错误详情（字符串或校验错误数组）
    let detail = (data && data.detail) || "请求失败（" + resp.status + "）";
    if (Array.isArray(detail)) detail = detail.map((d) => d.msg).join("；");
    // 令牌失效时回到登录页
    if (resp.status === 401 && token && !url.includes("/login") && !url.includes("/transfer")) {
      localStorage.removeItem(TOKEN_KEY);
      setTimeout(() => location.reload(), 1200);
    }
    throw new Error(detail);
  }
  return data;
}

/**
 * 金额格式化为带千分位的人民币字符串。
 * @param {number} value 金额
 * @returns {string} 例如 "¥58,600.00"
 */
function formatMoney(value) {
  const num = Number(value || 0);
  return "¥" + num.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

/**
 * 百分比格式化。
 * @param {number} rate 小数形式的比率，如 0.0195
 * @returns {string} 例如 "1.95%"
 */
function formatRate(rate) {
  return (Number(rate) * 100).toFixed(2) + "%";
}

/**
 * HTML 转义，防止 XSS。
 * @param {any} text 原始文本
 * @returns {string} 转义后的文本
 */
function escapeHtml(text) {
  return String(text ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/** 提示框自动隐藏定时器句柄 */
let toastTimer = null;

/**
 * 显示顶部提示消息。
 * @param {string} message 提示内容
 * @param {"success"|"error"|"info"} type 提示类型
 */
function showToast(message, type = "info") {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.className = "toast " + type;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 3200);
}

/**
 * 打开通用弹窗。
 * @param {string} title 弹窗标题
 * @param {string} bodyHtml 弹窗主体 HTML
 * @param {function(HTMLElement): Promise<boolean|void>} onOk 点击确定的回调，返回 false 则不关闭
 * @param {string} okText 确定按钮文字
 */
function openModal(title, bodyHtml, onOk, okText = "确定") {
  const mask = document.getElementById("modal-mask");
  const body = document.getElementById("modal-body");
  const okBtn = document.getElementById("modal-ok");
  document.getElementById("modal-title").textContent = title;
  body.innerHTML = bodyHtml;
  okBtn.textContent = okText;
  mask.classList.remove("hidden");

  // 关闭弹窗函数
  const close = () => mask.classList.add("hidden");
  document.getElementById("modal-cancel").onclick = close;
  okBtn.onclick = async () => {
    okBtn.disabled = true;
    try {
      const result = await onOk(body);
      if (result !== false) close();
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      okBtn.disabled = false;
    }
  };
  const firstInput = body.querySelector("input");
  if (firstInput) firstInput.focus();
}

/**
 * 读取弹窗或表单中指定 id 输入框的值。
 * @param {HTMLElement} root 查找范围
 * @param {string} id 输入框 id
 * @returns {string} 去除首尾空白后的值
 */
function fieldValue(root, id) {
  const el = root.querySelector("#" + id);
  return el ? el.value.trim() : "";
}
