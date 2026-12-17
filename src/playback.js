// Both paths share a timeline. A forwarding leg exists only on the Praxis path.
// The times set the reading pace and do not represent measured latency.
function createFlowPlayback(figure, closeDetails) {
  const steps = [
    {ms: 2300, legs: ['ingress'],
      text: 'The client requests llama at the tenant URL. Both paths start at the Gateway’s Envoy.'},
    {ms: 3200, legs: ['forward'],
      text: 'In 3.6, Kuadrant checks access at the Gateway and quota on the model route. The proposed catch-all sends both decisions to Praxis.'},
    {ms: 3300, legs: ['select', 'address'],
      text: 'Envoy calls the endpoint picker (EPP) in 3.6. Praxis calls the same picker in the proposal. It returns a worker address over gRPC.'},
    {ms: 2400, legs: ['dispatch'],
      text: 'The proxy that called the picker connects directly to the selected KServe worker.'},
    {ms: 3600, legs: ['reply', 'relay', 'client'],
      text: 'The worker streams back to Envoy, directly in 3.6 and through Praxis in the proposal. Envoy relays the stream to the client.'}
  ];
  const caption = figure.querySelector('figcaption');
  const original = document.createElement('span');
  original.className = 'flow-summary';
  original.textContent = caption.textContent;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const paths = [...figure.querySelectorAll('[data-path]')].map(group => {
    const dot = document.createElementNS(group.namespaceURI, 'circle');
    dot.setAttribute('class', 'flow-dot');
    dot.setAttribute('r', '5');
    group.append(dot);
    const arrows = new Map([...group.querySelectorAll('[data-leg]')].map(line => [line.dataset.leg, line]));
    return {group, arrows, dot, legs: []};
  });

  const controls = document.createElement('div');
  controls.className = 'flow-player';
  controls.setAttribute('role', 'group');
  controls.setAttribute('aria-label', 'Inference flow playback');
  const message = document.createElement('span');
  message.setAttribute('role', 'status');
  caption.replaceChildren(controls, message, original);
  function button(label, text, action) {
    const element = document.createElement('button');
    element.type = 'button';
    element.textContent = text;
    if (label) {
      element.setAttribute('aria-label', label);
      element.title = label;
    }
    element.addEventListener('click', action);
    controls.append(element);
    return element;
  }

  let step = -1;
  let elapsed = 0;
  let frame = null;
  let previousTime;
  const play = button('', 'Play flow', toggle);
  const back = button('Previous step', '‹', () => jump(step - 1));
  const next = button('Next step', '›', () => jump(step + 1));
  const reset = button('Reset flow', '↺', () => jump(-1));
  function updateControls() {
    const done = step === steps.length - 1 && elapsed >= steps[step].ms;
    play.textContent = frame !== null ? 'Pause' : done ? 'Replay' : step < 0 ? 'Play flow' : 'Resume';
    play.classList.toggle('playing', frame !== null);
    back.disabled = step <= 0;
    next.disabled = step === steps.length - 1;
    reset.disabled = step < 0;
  }

  function enter(index) {
    step = index;
    elapsed = 0;
    const current = steps[step];
    message.textContent = current ? (step + 1) + ' / ' + steps.length + '  ·  ' + current.text : original.textContent;
    figure.classList.toggle('show-step', Boolean(current));
    for (const path of paths) {
      path.legs = current ? current.legs.map(key => path.arrows.get(key)).filter(Boolean) : [];
      path.dot.style.display = 'none';
      for (const line of path.arrows.values()) line.classList.toggle('in-step', path.legs.includes(line));
      path.group.querySelectorAll('[data-sequence]').forEach(mark => {
        mark.classList.toggle('in-step', Number(mark.dataset.sequence) === step + 1);
      });
    }
    updateControls();
  }

  function draw(fraction) {
    for (const {legs, dot, group} of paths) {
      if (!legs.length || !group.ownerSVGElement.getClientRects().length) continue;
      // Traverse the visible arrows in order, holding briefly at each node.
      const position = Math.min(fraction, 1) * legs.length;
      const line = legs[Math.floor(position)];
      const part = position % 1;
      if (!line || reduced.matches || part < .07 || part > .90) {
        dot.style.display = 'none';
        continue;
      }
      const point = line.getPointAtLength(line.getTotalLength() * (part - .07) / .83);
      dot.setAttribute('cx', point.x);
      dot.setAttribute('cy', point.y);
      dot.style.display = 'block';
    }
  }

  function tick(time) {
    elapsed += time - previousTime;
    previousTime = time;
    if (elapsed >= steps[step].ms) {
      if (step === steps.length - 1) {
        draw(1);
        pause();
        return;
      }
      enter(step + 1);
    }
    draw(elapsed / steps[step].ms);
    frame = requestAnimationFrame(tick);
  }

  function pause() {
    if (frame !== null) cancelAnimationFrame(frame);
    frame = null;
    updateControls();
  }

  function toggle() {
    if (frame !== null) return pause();
    closeDetails();
    if (step < 0 || elapsed >= steps[step].ms) {
      enter(0);
      const box = figure.getBoundingClientRect();
      if (box.height <= innerHeight && (box.top < 0 || box.bottom > innerHeight)) {
        figure.scrollIntoView({block: 'nearest'});
      }
    }
    previousTime = performance.now();
    frame = requestAnimationFrame(tick);
    updateControls();
  }

  function jump(index) {
    pause();
    if (index >= 0) closeDetails();
    enter(index);
  }

  figure.addEventListener('click', event => {
    const badge = event.target.closest('[data-sequence]');
    if (badge) jump(Number(badge.dataset.sequence) - 1);
  });
  document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });
  new MutationObserver(() => { if (figure.closest('[hidden]')) pause(); })
    .observe(figure.closest('.page'), {attributeFilter: ['hidden']});
  enter(-1);
  return () => jump(-1);
}
