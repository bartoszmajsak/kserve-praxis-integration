// The excerpts also appear in print and Markdown. Use their actual lines for
// the connections so a shared object name never implies a relationship.
(function showBindings(section) {
  const examples = section.querySelector('.intent-pair');
  const diagram = section.querySelector('figure');
  const alternative = Boolean(examples.querySelector('.policy'));
  const roles = {
    tenant:'Tenant admin · proposed', delegation:'AGC · proposed', publication:'Model owner', local:'Model owner',
    external:'Model owner', gateway:'Network operator', service:'Generated Service',
    forward:'AGC · generated', provider:'AGC · generated', policy:'AGC · proposed'
  };
  const source = key => {
    if (alternative && key==='local') return page.querySelector('.binding-model');
    if (alternative && key==='gateway') return page.querySelector('.binding-root');
    return examples.querySelector(key==='gateway'?'.binding-root':'.'+key);
  };
  const yaml = key => source(key).querySelector('pre code').textContent;
  const identity = key => yaml(key).split('\nspec:')[0];
  const gw = ['Gateway','gateway','- name: acme-gw','gateway','name: acme-gw'];
  const direct = ['Direct','serve','sectionName: serve','gateway','- name: serve'];
  const views = {
    tenant: {
      title:'Gateway claim', prompt:'Which Gateway does the tenant claim?',
      left:['tenant'], right:['gateway'],
      lines:[
        ['Gateway','gateway','    name: acme-gw','gateway','name: acme-gw']
      ]
    },
    publication: {
      title:'MaaSModelRef', prompt:'Which tenant publishes this model?',
      left:['publication'], right:['tenant','local'],
      lines:[
        ['Tenant','tenant','tenantRef: acme','tenant','name: acme'],
        ['Model','model','    name: llama','local','name: llama']
      ]
    },
    local: {
      title:'Model', prompt:'Where does KServe attach the direct route?',
      left:['local'], right:['gateway'], lines:[gw,direct]
    },
    forward: {
      title:'HTTPRoute', prompt:'How does the catch-all reach Praxis on the same listener?',
      left:['forward'], right:['gateway','service'],
      lines:[
        gw,
        ['Listener','trial','sectionName: serve','gateway','- name: serve'],
        ['Service','model','- name: acme-proxy','service','name: acme-proxy'],
        ['Port','port','port: 8080','service','- port: 8080']
      ]
    },
    handoff: {
      title:'Delegation', prompt:'Which listener still serves llama after KServe detaches the direct route?',
      left:['local','delegation'], right:['forward'],
      lines:[
        ['Gateway','gateway','- name: acme-gw','forward','- name: acme-gw'],
        ['Namespace','model','namespace: openshift-ingress','forward','namespace: openshift-ingress'],
        ['Listener','serve','sectionName: serve','forward','sectionName: serve']
      ]
    },
    policy: {
      title:'Routing policy', prompt:'Which direct attachments does KServe remove on acme-gw/serve?',
      left:['policy'], right:['local','gateway'],
      lines:[['Gateway','gateway','name: acme-gw','gateway','name: acme-gw'],direct]
    },
    external: {
      title:'ExternalModel', prompt:'Extension · Which Gateway serves the provider route?',
      left:['external'], right:['provider'],
      lines:[
        ['Gateway','gateway','- name: acme-gw','provider','- name: acme-gw'],
        ['Namespace','model','namespace: openshift-ingress','provider','namespace: openshift-ingress']
      ]
    },
  };
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    n.className=cls;
    if (text!==undefined) n.textContent=text;
    return n;
  };
  const menu=el('div','binding-controls');
  const destinations={tenant:'tenant-request', publication:'publication', local:'direct-route',
    forward:'forwarding-route', handoff:'delegation', policy:'scoped-policy', external:'external-route'};
  const groups=alternative ? [] : [
    ['Tenant', ['tenant']],
    ['Publication', ['publication','local']],
    ['Routing', ['forward','handoff']],
    ['Extension', ['external']]
  ];
  // The static table stays in the print and Markdown editions.
  const comparison=section.querySelector('.scope-test');
  const steps=[
    ['By name', null, ['Model','model','name: llama','local','name: llama'],
      'Only llama is listed. Pin its UID for retirement.'],
    ['By label', '  targetSelector:\n    matchLabels:\n      team: blue\n',
      ['Label','model','team: blue','local','team: blue'],
      'The selector follows service labels. Protect changes to team before using live membership.'],
    ['Whole namespace', '  allInNamespace: true\n',
      ['Namespace','model','namespace: research','local','namespace: research'],
      'Include current and future services in research on this section. Other attachments stay intact.']
  ];
  let step=0;
  const picker=el('div','policy-steps');
  picker.setAttribute('role','group');
  picker.setAttribute('aria-label','Select services in research');
  steps.forEach(([title],i)=>{
    const button=el('button','',title);
    button.type='button';
    button.onclick=()=>{
      step=i;
      choose('policy');
    };
    picker.append(button);
  });
  const scope=el('div','scope-effect');
  scope.setAttribute('aria-live','polite');
  const effects=el('div','scope-list');
  const caption=el('div','scope-caption');
  caption.append(picker,el('strong','','Direct parent on acme-gw/serve'));
  scope.append(caption,effects);
  if (alternative) comparison.classList.add('print-source');
  function showEffect(topic){
    scope.hidden=topic!=='policy';
    if (scope.hidden) return;
    [...picker.children].forEach((btn,i)=>btn.setAttribute('aria-pressed',String(step===i)));
    effects.replaceChildren();
    for (const row of comparison.querySelectorAll('tbody tr')) {
      const [model,label]=row.querySelectorAll('code');
      const outcome=row.cells[step+1].textContent;
      const item=el('div','parent-outcome');
      item.dataset.outcome=outcome;
      item.append(el('b','',model.textContent),el('span','',label.textContent),el('strong','',outcome));
      effects.append(item);
    }
  }
  menu.setAttribute('role','group');
  menu.setAttribute('aria-label','Trace YAML references');
  const frame=el('div','field-map');
  const heading=el('h3','field-question');
  heading.setAttribute('aria-live','polite');
  const board=el('div','field-board');
  const notes=el('div','field-notes');
  const details=el('details','field-all');
  const explanation=diagram.nextElementSibling;
  const detailsTitle=el('summary','',alternative?'How the policy resolves each target':'All references, including the external model extension');
  if (alternative) {
    menu.hidden=true;
    frame.id='scoped-policy';
    frame.classList.add('policy-preview');
    frame.setAttribute('aria-label','Optional policy example');
    diagram.before(frame,details);
  } else {
    diagram.before(menu,frame,details);
  }
  frame.append(heading,scope,board,notes);
  details.append(detailsTitle,diagram);
  explanation.classList.add('print-source');
  examples.classList.add('print-source');
  const hint=el('p','field-hint','Illustrative excerpts omit required fields such as TLS settings.');
  frame.after(hint);

  function excerpt(key, side) {
    if (side==='right' && (key==='local'||key==='tenant')) return identity(key);
    if (key==='policy' && step!==0) {
      const spec=yaml(key);
      return spec.slice(0,spec.indexOf('  targetRefs:'))+steps[step][1]+spec.slice(spec.indexOf('  gatewayRef:'));
    }
    return yaml(key);
  }

  function card(key, side) {
    const panel=el('div','field-card');
    panel.dataset.resource=key;
    const pre=el('pre','');
    const code=el('code','language-yaml');
    excerpt(key,side).split('\n').forEach((raw,i)=>{
      const row=el('span','field-row');
      const [head,comment]=raw.split('#');
      const split=head.indexOf(':')+1;
      if ((key === 'delegation' && raw.includes('inference-routing')) || (key === 'tenant' && raw.includes('mode:'))) {
        row.classList.add('linked','ref-trial');
      }
      row.append(el('span','field-key',head.slice(0,split)));
      const value=head.slice(split);
      if (value.trim()) row.append(' ',el('span','field-value',value.trim()));
      else row.append(value);
      if (comment) row.append(el('span','field-comment','#'+comment));
      if (i) code.append('\n');
      code.append(row);
    });
    pre.append(code);
    panel.append(pre);
    addCopy(pre,roles[key]);
    panel.querySelector('button').setAttribute('aria-label','Copy YAML for '+key);
    return panel;
  }

  const svgNode = (tag,attrs) => {
    const n=document.createElementNS('http://www.w3.org/2000/svg',tag);
    for(const [k,v] of Object.entries(attrs)) n.setAttribute(k,v);
    return n;
  };
  const plot=svgNode('svg',{'aria-hidden':true,class:'field-lines',width:'100%',height:'100%'});
  let connectors=[];
  function draw() {
    const box=board.getBoundingClientRect();
    if (!box.width) return;
    const stacked=getComputedStyle(board).getPropertyValue('--stacked').trim()==='1';
    plot.replaceChildren();
    connectors.forEach(({a,b,color,label},i)=>{
      const src=a.getBoundingClientRect(), dst=b.getBoundingClientRect();
      const x=src.right-box.left, y=src.top+src.height/2-box.top;
      const end=(stacked?dst.right:dst.left)-box.left, z=dst.top+dst.height/2-box.top;
      const mid=stacked?x+14+9*(connectors.length-i-1):(x+end)/2;
      const group=svgNode('g',{class:'ref-'+color,fill:'currentColor'});
      const path=stacked
        ? 'M '+x+' '+y+' H '+(mid-5)+' q 5 0 5 5 V '+(z-5)+' q 0 5 -5 5 H '+(end+5)
        : 'M '+x+' '+y+' C '+mid+' '+y+' '+mid+' '+z+' '+(end-5)+' '+z;
      if (stacked) group.append(svgNode('path',{d:path,fill:'none',stroke:'var(--bg)','stroke-width':5}));
      group.append(svgNode('path',{d:path,fill:'none',stroke:'currentColor','stroke-width':1.8}),
        svgNode('circle',{cx:x,cy:y,r:3.5}),
        svgNode('path',{d:'M '+end+' '+z+' l '+(stacked?8:-8)+' -4 v 8 Z'}));
      plot.append(group);
      label.style.left=mid+'px';
      label.style.top=(stacked?y:(y+z)/2)+'px';
    });
  }

  function render(topic) {
    const view=views[topic];
    heading.textContent=view.prompt;
    showEffect(topic);
    board.replaceChildren();
    connectors=[];
    board.dataset.topic=topic;
    for (const side of ['left','right']) {
      const col=el('div','field-column '+side);
      view[side].forEach(key=>col.append(card(key,side)));
      board.append(col);
    }
    board.append(plot);
    // Match the full field within its resource. Indentation disambiguates
    // metadata.name from a name nested in a reference.
    const find=(container,line)=>[...container.querySelectorAll('.field-row')].find(row=>
      (line.startsWith(' ')?row.textContent:row.textContent.trim())===line);
    const links=topic==='policy'?[steps[step][2],...view.lines]:view.lines;
    for(const [name,color,from,key,to] of links){
      const a=find(board.querySelector('.left'),from);
      const b=find(board.querySelector('.right [data-resource="'+key+'"].field-card'),to);
      if (!a || !b) throw new Error('Unresolved YAML reference in '+topic+': '+name);
      const label=el('span','field-label ref-'+color,name);
      label.setAttribute('aria-hidden','true');
      board.append(label);
      for (const row of [a,b]) {
        row.classList.add('linked','ref-'+color);
        row.dataset.link=name;
      }
      connectors.push({a,b,color,label});
    }
    const description = source(topic === 'handoff' ? 'delegation' : topic).querySelector('p');
    notes.replaceChildren(description.cloneNode(true));
    if (topic==='policy') {
      const link=el('a','','Example conditions');
      link.href='#policy-status-example';
      notes.firstChild.replaceChildren(steps[step][3]+' ',link);
    }
    for (const button of menu.querySelectorAll('button')) button.setAttribute('aria-pressed',String(button.dataset.topic===topic));
    diagram.querySelectorAll('[data-ref]').forEach(n=>n.classList.toggle('chosen',n.dataset.ref===topic));
    draw();
  }
  const policyAnchors=['scoped-policy','by-label','whole-namespace'];
  if (alternative) {
    // Browser fragment navigation can run after the preview has rendered.
    for (const id of policyAnchors.slice(1)) {
      const anchor=el('span','selection-anchor');
      anchor.id=id;
      anchor.setAttribute('aria-hidden','true');
      frame.prepend(anchor);
    }
  }
  function choose(key){
    render(key);
    const hash='#'+(key==='policy'?policyAnchors[step]:destinations[key]);
    if (location.hash!==hash) history.replaceState(null,'',hash);
  }
  for (const [label,keys] of groups) {
    const group=el('div','binding-group');
    group.append(el('span','',label));
    for (const key of keys) {
      const button=el('button','',views[key].title);
      button.type='button';
      button.id=destinations[key];
      button.dataset.topic=key;
      button.onclick=()=>choose(key);
      group.append(button);
    }
    menu.append(group);
  }
  const targets={gateway:'tenant',serve:'local'};
  diagram.querySelectorAll('[data-ref]').forEach(node=>{
    const key=targets[node.dataset.ref]||node.dataset.ref;
    node.setAttribute('role','button');
    node.setAttribute('tabindex','0');
    node.setAttribute('aria-label','Show YAML for '+node.querySelector('.d-kind').textContent);
    function follow(){
      choose(key);
      menu.querySelector('[data-topic="'+key+'"]').focus({preventScroll:true});
      menu.scrollIntoView({block:'start'});
    }
    node.addEventListener('click',follow);
    node.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();follow();}});
  });
  function followLink() {
    const hash=location.hash.slice(1);
    const index=policyAnchors.indexOf(hash);
    if (!alternative && index!==-1) {
      location.replace('api.html#'+hash);
      return true;
    }
    const key=alternative
      ? (index!==-1 ? 'policy' : null)
      : Object.keys(destinations).find(name=>name!=='policy' && destinations[name]===hash);
    if (!key) return false;
    if (alternative) step=index;
    render(key);
    (alternative?frame:menu).scrollIntoView({block:'start'});
    return true;
  }
  if (!followLink()) render(alternative?'policy':'tenant');
  addEventListener('hashchange',followLink);
  new ResizeObserver(draw).observe(board);
  document.fonts.ready.then(draw);
})(page.querySelector('.binding'));
