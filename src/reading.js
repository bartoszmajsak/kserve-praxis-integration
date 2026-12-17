(function () {
    const page = document.querySelector(".page");
    const sections = [...page.querySelectorAll('section:not(.pages)')].filter(el=>el.querySelector('h2'));
    if (!sections.length) return;
    const meta=page.querySelector('.meta');
    if (meta) {
      const box=document.createElement('details');
      box.className='meta-detail';
      box.innerHTML='<summary>Decision details and related material</summary>';
      meta.replaceWith(box);
      box.append(meta);
    }
    const nav=document.createElement('nav');
    nav.className='onpage';
    nav.setAttribute('aria-label','On this page');
    nav.innerHTML='<strong>Contents</strong>';
    const jump=document.createElement('label');
    jump.className='jumpbox';
    jump.innerHTML='<span>Jump to</span><select></select>';
    const select=jump.querySelector('select');
    const all=[page.querySelector('header'),...sections];
    const slug = text => text.toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/-$/,'');
    const links=all.map((s,i)=>{
      const text=i?s.querySelector('h2').textContent:'Summary';
      s.id=slug(text);
      const a=document.createElement('a');
      a.href='#'+s.id; a.textContent=text;
      select.add(new Option(text,s.id));
      nav.appendChild(a);
      return a;
    });
    for (const h of page.querySelectorAll('h3')) {
      const id=slug(h.textContent);
      if (!h.id && !document.getElementById(id)) h.id=id;
    }
    page.before(nav);
    (page.querySelector('.answers') || page.querySelector('header')).after(jump);
    select.onchange=()=>{location.hash=select.value;};
    const progress=document.createElement('div');
    progress.className='progress';
    document.body.append(progress);
    function update(){
      const maxScroll=document.documentElement.scrollHeight-innerHeight;
      const atEnd=maxScroll>0 && scrollY>=maxScroll-1;
      const index=atEnd ? all.length-1 : Math.max(0,all.findLastIndex(x=>x.getBoundingClientRect().top<=80));
      links.forEach((a,j)=>{ if(index===j) a.setAttribute('aria-current','location'); else a.removeAttribute('aria-current'); });
      select.value=all[index].id;
      progress.style.transform='scaleX('+scrollY/Math.max(1,maxScroll)+')';
    }
    addEventListener('scroll',update,{passive:true});
    addEventListener('resize',update);
    function addCopy(pre, label='YAML'){
      const bar=document.createElement('div');
      bar.className='code-tools';
      bar.innerHTML='<span>YAML</span><button type="button" class="code-copy">Copy YAML</button>';
      bar.firstElementChild.textContent=label;
      pre.before(bar);
      const button=bar.querySelector('button');
      button.onclick=async()=>{
        try { await navigator.clipboard.writeText(pre.textContent); button.textContent='Copied'; }
        catch { const range=document.createRange();range.selectNodeContents(pre);getSelection().removeAllRanges();getSelection().addRange(range);button.textContent='Selected for copying'; }
        setTimeout(()=>button.textContent='Copy YAML',2000);
      };
    }
    page.querySelectorAll('pre').forEach(pre=>addCopy(pre));
    page.querySelectorAll('.scroll,.tbl').forEach(box=>{box.tabIndex=0;});
    const traffic=page.querySelector('.traffic-example');
    if (traffic) {
      const editor=traffic.querySelector('.edge-yaml');
      const code=editor.querySelector('pre code');
      const yaml=code.textContent;
      const stages=Array.from(traffic.querySelectorAll('.tenant-stages tbody tr'));
      const buttons=document.createElement('div');
      buttons.className='binding-controls';
      buttons.setAttribute('role','group');
      buttons.setAttribute('aria-label','Preview the tenant HTTPRoute by stage');
      const status=document.createElement('div');
      status.className='tenant-target';
      status.setAttribute('role','status');
      editor.before(buttons,status);
      function selectStage(index) {
        const stage=stages[index];
        const target=stage.cells[1].textContent;
        const port=target.split(' · ')[1];
        code.textContent=yaml.replace('acme-gw-istio, port: 9443','acme-gw-istio, port: '+port);
        status.textContent=target+' · '+stage.cells[2].textContent;
        Array.from(buttons.children).forEach((button,i)=>{
          button.setAttribute('aria-pressed',String(i===index));
          stages[i].classList.toggle('selected-gate',i===index);
        });
      }
      stages.forEach((row,i)=>{
        const button=document.createElement('button');
        button.type='button';
        button.textContent=row.cells[0].textContent;
        button.onclick=()=>selectStage(i);
        buttons.appendChild(button);
      });
      selectStage(1);
    }
    const drain = page.querySelector('.drain-states');
    if (drain) {
      const rows=[...drain.querySelectorAll('tbody tr')];
      const controls=document.createElement('div');
      controls.className='binding-controls';
      controls.setAttribute('role','group');
      controls.setAttribute('aria-label','Choose an observation during the switch');
      const result=document.createElement('div');
      result.className='drain-result';
      result.setAttribute('role','status');
      drain.before(controls,result);
      drain.classList.add('drain-print');
      function showDrain(i) {
        const row=rows[i];
        const fields=[1,2].map(j=>[drain.querySelectorAll('th')[j].textContent,row.cells[j].textContent]);
        result.replaceChildren();
        const label=document.createElement('strong');
        label.textContent=row.cells[3].textContent;
        result.append(label);
        const list=document.createElement('div');
        result.append(list);
        fields.forEach(([k,v])=>{
          const item=document.createElement('div');
          const name=document.createElement('code');
          name.textContent=k;
          const value=document.createElement('b');
          value.className='value-'+v;
          value.textContent=v;
          item.append(name,value);
          list.append(item);
        });
        [...controls.children].forEach((b,n)=>b.setAttribute('aria-pressed',String(n===i)));
      }
      rows.forEach((row,i)=>{
        const button=document.createElement('button');
        button.type='button';
        button.textContent=row.cells[0].textContent;
        button.addEventListener('click',()=>showDrain(i));
        controls.append(button);
      });
      showDrain(0);
    }
    /* YAML connections */
    const overview = page.querySelector('.handoff figure');
    if (overview) {
      const cases = Array.from(page.querySelectorAll('.gates tbody tr'));
      const controls = document.createElement('div');
      controls.className='stage-controls';
      controls.setAttribute('role','group');
      controls.setAttribute('aria-label','Highlight the public request path by stage');
      const output = document.createElement('div');
      output.className='stage-output';
      output.setAttribute('role','status');
      const states = [
        ['Direct route', 'Kuadrant', 'Public', 'Model route', 'direct-route'],
        ['Praxis', 'Verify one charge', 'Retained', 'Final fallback', 'forwarding-route'],
        ['Praxis', 'PPE', 'Removed', 'Delegation', 'delegation']
      ];
      function report(stage){
        output.classList.toggle('stage-readout', stage>=0);
        output.replaceChildren();
        if (stage<0) {
          output.textContent='Select a stage to see the public path, enforcement and direct routes.';
          return;
        }
        const state=states[stage];
        ['New requests','Target enforcement','Direct routes','Related YAML'].forEach((label,i)=>{
          const field=document.createElement('span');
          field.textContent=label;
          const value=document.createElement(i===3?'a':'strong');
          if (i===3) value.href='#'+state[4];
          value.textContent=state[i];
          field.append(value);
          output.append(field);
        });
      }
      const options = ['All stages',...cases.map(row=>row.cells[0].textContent)];
      function selectStage(choice) {
        const stage = choice-1;
        const route = stage<0 ? -1 : stage===0 ? 0 : 1;
        [...controls.children].forEach((button,n)=>button.setAttribute('aria-pressed',String(n===choice)));
        overview.querySelectorAll('[data-step]').forEach(box=>{
          box.classList.toggle('focused-step',+box.dataset.step===stage);
          box.classList.toggle('other-step',stage>=0 && +box.dataset.step!==stage);
        });
        overview.querySelectorAll('[data-branch],[data-path]').forEach(box=>{
          const current = Number(box.dataset.branch ?? box.dataset.path);
          box.classList.toggle('offline-path',route>=0 && current!==route);
          box.classList.toggle('public-path',route>=0 && current===route);
        });
        overview.querySelectorAll('[data-path="0"]').forEach(path=>{
          path.style.visibility=stage===2?'hidden':'';
        });
        overview.querySelectorAll('[data-branch="0"]').forEach(box=>{
          const labels=box.querySelectorAll('.d-kind,.d-own,.d-s');
          const removed=['Retired','','Routes removed','Isolate to restore'];
          labels.forEach((label,i)=>{
            if(!label.dataset.original) label.dataset.original=label.textContent;
            label.textContent=stage===2?removed[i]:label.dataset.original;
          });
        });
        cases.forEach((row,i)=>row.classList.toggle('selected-gate',i===stage));
        report(stage);
      }
      options.forEach((title,i)=>{
        const button=document.createElement('button');
        button.type='button';
        button.textContent=title;
        button.addEventListener('click',()=>selectStage(i));
        controls.appendChild(button);
      });
      overview.querySelectorAll('[data-step]').forEach(tile=>{
        tile.setAttribute('role','button');
        tile.setAttribute('tabindex','0');
        const i=Number(tile.dataset.step)+1;
        tile.setAttribute('aria-label','Inspect '+options[i]+' routing');
        function inspect(){
          selectStage(i);
          controls.children[i].focus({preventScroll:true});
          controls.scrollIntoView({block:'start'});
        }
        tile.addEventListener('click',inspect);
        tile.addEventListener('keydown',e=>{if(['Enter',' '].includes(e.key)){ e.preventDefault(); inspect(); }});
      });
      overview.prepend(controls,output);
      selectStage(0);
    }
    const target = document.getElementById(location.hash.slice(1));
    if (target && target.closest('.page')) target.scrollIntoView();
    update();
  })();
