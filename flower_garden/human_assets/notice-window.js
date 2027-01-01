const routes=new Set(['/notifications','/announcements','/visitors']);
const internal=value=>{
  const url=new URL(value,location.origin);
  return url.origin===location.origin&&routes.has(url.pathname)?url.pathname+url.search:null;
};

export async function openNotices(g,onRead){
  const trail=[];
  const summaries=new WeakSet();
  const returnLabel=g.state.visit?'返回邻居阳台':
    ({balcony:'返回阳台',shop:'返回商店',bag:'返回背包',neighbors:'返回邻居',collections:'返回收藏'}[g.state.tab]||'返回阳台');
  let busy=false,current=null;
  function paint(view){
    g.show(view.title,'<div class="notice-tools"></div><div class="notice-content"></div>',sheet=>{
      const toolbar=sheet.querySelector('.notice-tools');
      const body=sheet.querySelector('.notice-content');
      const scroller=sheet.querySelector('.dialog-body');
      const previous=document.createElement('button');
      previous.type='button';
      previous.textContent='← '+(trail.length?'返回上一层':returnLabel);
      previous.addEventListener('click',()=>{
        if(busy)return;
        if(!trail.length){g.close();return;}
        current=trail.pop();
        paint(current);
      });
      toolbar.append(previous);
      if(view.shortcut&&(!trail.length||internal(view.shortcut.href)!==trail[trail.length-1].url)){
        toolbar.append(document.importNode(view.shortcut,true));
      }
      body.append(view.content);
      requestAnimationFrame(()=>{scroller.scrollTop=view.scroll||0;});
      const entryCount=body.querySelector('[data-friend-count]');
      if(entryCount)onRead(Number(entryCount.dataset.friendCount)||0);
      sheet.querySelectorAll('summary[data-read-url]').forEach(summary=>{
        if(summaries.has(summary))return;
        summaries.add(summary);
        summary.parentElement.addEventListener('toggle',async()=>{
          const url=internal(summary.dataset.readUrl||'/');
          if(!summary.parentElement.open||!url)return;
          try{
            const response=await fetch(url,{cache:'no-store'});
            if(response.ok){summary.querySelector('.unread-mark')?.remove();delete summary.dataset.readUrl;}
          }catch{}
        });
      });
      const navigate=async(url,replace,fields)=>{
        if(busy)return;
        busy=true;
        const origin=body;
        try{
          const next=await load(url,fields);
          if(!origin.isConnected||!sheet.open)return;
          current.scroll=scroller.scrollTop;
          if(!replace)trail.push(current);
          current=next;
          paint(current);
        }catch(error){g.toast(error.message);}
        finally{busy=false;}
      };
      const follow=event=>{
        const link=event.target.closest('a[href]');
        const url=link&&internal(link.href);
        if(!url||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
        event.preventDefault();
        if(trail.length&&trail[trail.length-1].url===url){
          previous.click();
        }else{
          navigate(url,false);
        }
      };
      toolbar.addEventListener('click',follow);
      body.addEventListener('click',follow);
      body.addEventListener('submit',event=>{
        const url=internal(event.target.getAttribute('action')||view.url);
        if(!url)return;
        event.preventDefault();
        const fields=new URLSearchParams(new FormData(event.target,event.submitter));
        navigate(url,true,fields);
      });
    },'neighbors');
  }

  async function load(url,fields){
    const response=await fetch(url,{cache:'no-store',...(fields?{method:'POST',body:fields}:{})});
    const documentFragment=new DOMParser().parseFromString(await response.text(),'text/html');
    const source=documentFragment.querySelector('.entry-page main');
    if(!response.ok||!source)throw Error(documentFragment.querySelector('h1')?.textContent||'暂时打不开通知。');
    const title=source.querySelector('.entry-hero h1').textContent;
    const shortcut=source.querySelector('.entry-hero .hero-link');
    const content=document.createElement('div');
    for(const element of source.children){
      if(!element.matches('header,script,style'))content.append(document.importNode(element,true));
    }
    return {title,shortcut,content,url:internal(response.url)||url,scroll:0};
  }

  current=await load('/notifications');
  paint(current);
}
