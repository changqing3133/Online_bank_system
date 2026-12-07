/**
 * 文件: chart.js
 * 功能: 纯 SVG 实现的轻量图表组件（无需联网加载第三方库）：
 *       1. 余额预测折线图：历史余额实线 + 预测虚线 + 置信区间阴影带；
 *       2. 环形图：资产分布 / 理财风险分布。
 */

/**
 * 绘制余额历史与预测折线图。
 * @param {HTMLElement} container 图表容器
 * @param {Array<{date:string,balance:number}>} history 历史日终余额序列
 * @param {Array<{date:string,predicted_balance:number,lower_bound:number,upper_bound:number}>} forecast 预测序列
 */
function renderForecastChart(container, history, forecast) {
  // 画布尺寸与内边距
  const width = container.clientWidth || 800;
  const height = 340;
  const pad = { top: 20, right: 24, bottom: 40, left: 80 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  // 合并全部数据点，计算 X 轴总点数与 Y 轴范围
  const total = history.length + forecast.length;
  const allValues = history.map((h) => h.balance)
    .concat(forecast.map((f) => f.upper_bound), forecast.map((f) => f.lower_bound));
  let minY = Math.min(...allValues);
  let maxY = Math.max(...allValues);
  const spanY = (maxY - minY) || maxY || 1;
  minY = Math.max(0, minY - spanY * 0.1);
  maxY = maxY + spanY * 0.1;

  /** 将数据下标映射为 X 像素坐标 */
  const xOf = (i) => pad.left + (total <= 1 ? plotW / 2 : (i / (total - 1)) * plotW);
  /** 将余额映射为 Y 像素坐标 */
  const yOf = (v) => pad.top + plotH - ((v - minY) / (maxY - minY)) * plotH;

  let svg = `<svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">`;

  // Y 轴网格线与刻度（5 等分）
  for (let k = 0; k <= 5; k++) {
    const val = minY + ((maxY - minY) * k) / 5;
    const y = yOf(val);
    svg += `<line x1="${pad.left}" y1="${y}" x2="${width - pad.right}" y2="${y}" stroke="#eef1f7"/>`;
    svg += `<text x="${pad.left - 8}" y="${y + 4}" text-anchor="end" font-size="11" fill="#7a8499">${Math.round(val).toLocaleString()}</text>`;
  }

  // X 轴日期标签（最多显示 8 个）
  const labels = history.map((h) => h.date).concat(forecast.map((f) => f.date));
  const step = Math.max(1, Math.ceil(total / 8));
  labels.forEach((d, i) => {
    if (i % step === 0 || i === total - 1) {
      svg += `<text x="${xOf(i)}" y="${height - 14}" text-anchor="middle" font-size="11" fill="#7a8499">${d.slice(5)}</text>`;
    }
  });

  // 置信区间阴影带（从最后一个历史点开始）
  if (forecast.length) {
    const lastIdx = history.length - 1;
    const lastVal = history[lastIdx].balance;
    let upper = `${xOf(lastIdx)},${yOf(lastVal)} `;
    let lower = "";
    forecast.forEach((f, j) => {
      upper += `${xOf(history.length + j)},${yOf(f.upper_bound)} `;
    });
    for (let j = forecast.length - 1; j >= 0; j--) {
      lower += `${xOf(history.length + j)},${yOf(forecast[j].lower_bound)} `;
    }
    lower += `${xOf(lastIdx)},${yOf(lastVal)}`;
    svg += `<polygon points="${upper + lower}" fill="rgba(245,165,36,0.15)"/>`;
  }

  // 历史余额实线与面积
  const histPts = history.map((h, i) => `${xOf(i)},${yOf(h.balance)}`).join(" ");
  if (history.length > 1) {
    const area = `${xOf(0)},${pad.top + plotH} ${histPts} ${xOf(history.length - 1)},${pad.top + plotH}`;
    svg += `<polygon points="${area}" fill="rgba(31,79,209,0.08)"/>`;
  }
  svg += `<polyline points="${histPts}" fill="none" stroke="#1f4fd1" stroke-width="2.5"/>`;
  history.forEach((h, i) => {
    svg += `<circle cx="${xOf(i)}" cy="${yOf(h.balance)}" r="3" fill="#1f4fd1"><title>${h.date}  ${formatMoney(h.balance)}</title></circle>`;
  });

  // 预测虚线
  if (forecast.length) {
    const lastIdx = history.length - 1;
    const predPts = `${xOf(lastIdx)},${yOf(history[lastIdx].balance)} ` +
      forecast.map((f, j) => `${xOf(history.length + j)},${yOf(f.predicted_balance)}`).join(" ");
    svg += `<polyline points="${predPts}" fill="none" stroke="#f5a524" stroke-width="2.5" stroke-dasharray="6 5"/>`;
    forecast.forEach((f, j) => {
      svg += `<circle cx="${xOf(history.length + j)}" cy="${yOf(f.predicted_balance)}" r="3" fill="#f5a524"><title>${f.date} 预测 ${formatMoney(f.predicted_balance)}</title></circle>`;
    });
    // “今天”分隔线
    const sepX = xOf(lastIdx);
    svg += `<line x1="${sepX}" y1="${pad.top}" x2="${sepX}" y2="${pad.top + plotH}" stroke="#c3cad9" stroke-dasharray="3 3"/>`;
    svg += `<text x="${sepX + 6}" y="${pad.top + 12}" font-size="11" fill="#7a8499">今天</text>`;
  }

  svg += "</svg>";
  container.innerHTML = svg;
}

/**
 * 绘制环形分布图。
 * @param {HTMLElement} container 图表容器
 * @param {Array<{label:string,value:number,color:string}>} items 数据项
 * @param {string} centerText 圆心显示文字
 */
function renderDonutChart(container, items, centerText) {
  const size = 180;
  const radius = 70;
  const strokeW = 26;
  const circumference = 2 * Math.PI * radius;
  const total = items.reduce((s, it) => s + it.value, 0) || 1;

  let offset = 0;
  let svg = `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">`;
  svg += `<circle cx="90" cy="90" r="${radius}" fill="none" stroke="#eef1f7" stroke-width="${strokeW}"/>`;
  items.forEach((it) => {
    // 每段弧长按占比计算
    const len = (it.value / total) * circumference;
    svg += `<circle cx="90" cy="90" r="${radius}" fill="none" stroke="${it.color}" stroke-width="${strokeW}"
      stroke-dasharray="${len} ${circumference - len}" stroke-dashoffset="${-offset}" transform="rotate(-90 90 90)"><title>${it.label} ${formatMoney(it.value)}</title></circle>`;
    offset += len;
  });
  svg += `<text x="90" y="95" text-anchor="middle" font-size="13" font-weight="700" fill="#1c2333">${centerText}</text></svg>`;

  // 图例
  const legend = items.map((it) =>
    `<div style="margin:6px 0"><span class="legend-dot" style="background:${it.color}"></span>${it.label}
     <b style="float:right">${formatMoney(it.value)}（${((it.value / total) * 100).toFixed(1)}%）</b></div>`).join("");
  container.innerHTML = `<div style="display:flex;gap:24px;align-items:center">${svg}<div style="flex:1">${legend}</div></div>`;
}
