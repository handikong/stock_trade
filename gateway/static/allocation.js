export function connectAllocation(root, template, palette, percent) {
  root.replaceChildren(template.content.cloneNode(true));
  const empty = root.querySelector('[data-allocation-empty]');
  const chart = root.querySelector('[data-allocation-chart]');
  const canvas = root.querySelector('canvas');
  const legend = root.querySelector('[data-allocation-legend]');
  const detail = root.querySelector('[data-allocation-detail]');
  const note = root.querySelector('[data-allocation-source]');
  const ctx = canvas.getContext('2d');
  const turn = Math.PI * 2;
  const center = canvas.width / 2;
  const radius = center - 6;
  let slices = [], selected = null;
  let legendCodes = '';

  function paint() {
    if (ctx) {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      for (const slice of slices) {
        ctx.beginPath();
        ctx.moveTo(center, center);
        ctx.arc(center, center, radius, slice.start - Math.PI / 2, slice.end - Math.PI / 2);
        ctx.closePath();
        ctx.fillStyle = slice.color;
        ctx.globalAlpha = selected && selected !== slice.symbol ? 0.45 : 1;
        ctx.fill();
        if (slices.length > 1) {
          ctx.globalAlpha = 1;
          ctx.strokeStyle = '#fff';
          ctx.lineWidth = 2;
          ctx.stroke();
        }
      }
      ctx.globalAlpha = 1;
    }
    const active = slices.find(slice => slice.symbol === selected);
    const text = active ? `${active.symbol} · ${percent(active.weight)}` : '点击扇区或股票代码查看占比';
    if (detail.textContent !== text) detail.textContent = text;
    [...legend.children].forEach((button, index) => {
      const slice = slices[index];
      button.setAttribute('aria-pressed', String(slice.symbol === selected));
      button.setAttribute('aria-label', `${slice.symbol}，持仓占比 ${percent(slice.weight)}`);
    });
  }

  canvas.addEventListener('click', event => {
    const bounds = canvas.getBoundingClientRect();
    const x = (event.clientX - bounds.left) / bounds.width * canvas.width - center;
    const y = (event.clientY - bounds.top) / bounds.height * canvas.height - center;
    if (Math.hypot(x, y) > radius) return;
    const angle = (Math.atan2(y, x) + Math.PI / 2 + turn) % turn;
    const slice = slices.find(item => angle >= item.start && angle < item.end);
    if (slice) { selected = slice.symbol; paint(); }
  });
  legend.addEventListener('click', event => {
    const button = event.target.closest('button[data-symbol]');
    if (button) { selected = button.dataset.symbol; paint(); }
  });

  return function update(items, {ready, source, liveWeights}) {
    const weights = items.map(row => Number(liveWeights ? liveWeights[row.symbol]?.weight : row.weight));
    const sum = weights.reduce((total, weight) => total + weight, 0);
    const visible = Boolean(ready && weights.length && weights.every(weight => Number.isFinite(weight) && weight > 0));
    chart.hidden = !visible;
    empty.hidden = visible;
    if (!visible) {
      empty.textContent = items.length ? `等待完整${source}报价后显示持仓占比。` : '添加持仓后显示持仓占比。';
      return;
    }
    let angle = 0;
    slices = items.map(({symbol}, index) => {
      const weight = weights[index] / sum;
      const start = angle;
      angle = index === items.length - 1 ? turn : angle + weight * turn;
      return {symbol, weight, start, end: angle, color: palette[index % palette.length]};
    });
    const codes = slices.map(slice => slice.symbol).join('|');
    if (codes !== legendCodes) {
      legendCodes = codes;
      legend.replaceChildren(...slices.map(slice => {
        const button = document.createElement('button');
        button.type = 'button';
        button.dataset.symbol = slice.symbol;
        button.className = 'allocation-choice';
        const swatch = document.createElement('i');
        swatch.style.backgroundColor = slice.color;
        swatch.setAttribute('aria-hidden', 'true');
        button.append(swatch, slice.symbol);
        return button;
      }));
    }
    if (!slices.some(slice => slice.symbol === selected)) selected = null;
    note.textContent = `按${source}市值计算 · 现金单列`;
    paint();
  };
}
