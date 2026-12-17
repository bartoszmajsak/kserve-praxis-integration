// The diagram is complete without scripting. Enhance the native disclosures
// with a shared set of buttons for both paths and their compact layout.
(() => {
  const panel = document.querySelector('.comparison');
  const figure = panel.querySelector('figure');
  const details = [...panel.querySelectorAll('.request-details details')];
  const labels = ['Model routing', 'Access and limits', 'Endpoint picker', 'Response stream', 'Full request flow'];
  const controls = document.createElement('div');
  controls.className = 'trace-controls';
  controls.setAttribute('role', 'group');
  controls.setAttribute('aria-label', 'Compare request paths');
  const buttons = details.map((detail, i) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = labels[i];
    button.setAttribute('aria-controls', detail.id);
    button.addEventListener('click', () => select(detail.open ? null : detail));
    controls.append(button);
    return button;
  });
  figure.after(controls);
  const resetFlow = createFlowPlayback(figure, () => {
    if (details.some(detail => detail.open)) select(null);
  });

  function select(active, updateHash = true) {
    if (active) resetFlow();
    details.forEach((detail, i) => {
      detail.hidden = detail !== active;
      detail.open = detail === active;
      buttons[i].setAttribute('aria-expanded', String(detail.open));
    });
    figure.dataset.topic = active ? active.id.slice('request-'.length) : '';
    if (!updateHash) return;
    const address = location.pathname + location.search + (active ? '#' + active.id : '');
    try { history.replaceState(null, '', address); } catch { /* Some file URLs restrict history changes. */ }
    if (active && active.getBoundingClientRect().bottom > innerHeight) {
      active.scrollIntoView({block: active.offsetHeight > innerHeight ? 'start' : 'nearest'});
    }
  }

  function close(detail) {
    select(null);
    buttons[details.indexOf(detail)].focus();
  }

  details.forEach((detail, i) => {
    detail.querySelector('summary').addEventListener('click', event => {
      event.preventDefault();
      close(detail);
    });
    if (i === details.length - 1) return;
    const next = document.createElement('button');
    next.type = 'button';
    next.textContent = 'Next · ' + labels[i + 1] + ' →';
    next.setAttribute('aria-controls', details[i + 1].id);
    next.addEventListener('click', () => {
      select(details[i + 1]);
      details[i + 1].querySelector('summary').focus({preventScroll:true});
    });
    detail.querySelector('.flow-result').append(next);
  });

  // A diagram label and the equivalent keyboard control open the same panel.
  figure.addEventListener('click', event => {
    const node = event.target.closest('[data-focus]');
    if (!node || event.target.closest('[data-sequence]')) return;
    const id = 'request-' + node.dataset.focus;
    buttons.find(button => button.getAttribute('aria-controls') === id).click();
  });
  panel.addEventListener('keydown', event => {
    const active = details.find(detail => detail.open);
    if (event.key !== 'Escape') return;
    if (active) close(active);
    else resetFlow();
  });
  function fromHash() {
    select(details.find(detail => '#' + detail.id === location.hash), false);
  }
  fromHash();
  addEventListener('hashchange', fromHash);
})();
