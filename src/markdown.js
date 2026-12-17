// Take a static snapshot before the page scripts change the SVG viewBox or
// highlight a selection. Each image has its own SVG IDs and uses the page theme.
function markdownFigures(page, view) {
  const links = [...view.querySelectorAll('.md-ref')];
  if (!links.length) return;
  const source = document.getElementById('diagram-styles').textContent;
  const images = links.map(link => {
    const svg = page.querySelector('svg[data-figure="' + link.dataset.image + '"]').cloneNode(true);
    const img = document.createElement('img');
    img.alt = svg.getAttribute('aria-label');
    const style = document.createElementNS(svg.namespaceURI, 'style');
    svg.prepend(style);
    const frame = document.createElement('span');
    frame.className = 'md-figure';
    frame.tabIndex = 0;
    frame.append(img);
    link.after(frame);
    return {svg, style, img};
  });
  const toggle = view.querySelector('.md-images input');
  function draw() {
    if (view.hidden || !toggle.checked) return;
    const tokens = getComputedStyle(document.documentElement);
    const rules = source.replace(/var\((--[\w-]+)\)/g, (_, key) => tokens.getPropertyValue(key));
    for (const {svg, style, img} of images) {
      if (style.textContent === rules) continue;
      style.textContent = rules;
      img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(new XMLSerializer().serializeToString(svg));
    }
  }
  toggle.addEventListener('change', draw);
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', draw);
  new MutationObserver(draw).observe(document.documentElement, {attributeFilter: ['data-theme']});
  return draw;
}

// PNG data URLs let reviewers paste the Markdown before the figures are published.
function withEmbeddedFigures(source) {
  const canvas = document.createElement('canvas');
  const context = canvas.getContext('2d');
  return Array.from(source.childNodes, node => {
    if (!node.classList?.contains('md-ref')) return node.textContent;
    const img = node.nextElementSibling.querySelector('img');
    if (!img.naturalWidth) throw new Error('Figure has not finished loading');
    canvas.width = 1560;
    canvas.height = Math.round(canvas.width * img.naturalHeight / img.naturalWidth);
    context.fillStyle = getComputedStyle(document.documentElement).getPropertyValue('--panel');
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(img, 0, 0, canvas.width, canvas.height);
    return node.textContent.replace(/https:.*\.png/, canvas.toDataURL('image/png'));
  }).join('');
}
