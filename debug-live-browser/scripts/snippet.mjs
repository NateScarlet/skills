// 页面侧连接片段。用户粘贴进目标标签页控制台后，页面与 relay 建立 WebSocket，
// Agent 发来的命令就在该页面自己的上下文里求值。
//
// eval 能力探测放在 onopen：控制台输入本身不受 CSP 约束，只有之后由页面
// 回调发起的 eval 才反映真实能力。探测通过则自动执行命令；被 CSP 拦截则
// 进入手动模式——命令只排队，由用户在控制台调用 __relayRun() 触发执行，
// 因为只有控制台发起的求值才享有 CSP 豁免。
const SNIPPET_TEMPLATE = `(()=>{const u="__RELAY_URL__",w=new WebSocket(u),send=o=>{try{w.send(JSON.stringify(o))}catch{}};globalThis.__relaySocket=w;let mode="auto",pending=null;const brief=v=>{try{const s=typeof v==="string"?v:JSON.stringify(v);return s===undefined?"undefined":s.slice(0,200)}catch{return String(v).slice(0,200)}};globalThis.__relayRun=async()=>{const m=pending;if(!m)return "no pending command";pending=null;const r={type:"result",id:m.id};try{const v=await (0,eval)(m.js);if(v===undefined){r.ok=true;r.undefined=true}else{r.ok=true;try{r.data=JSON.parse(JSON.stringify(v))}catch{r.data=String(v)}}send(r);return "ran: ok "+brief(r.data)}catch(e){r.ok=false;r.error=String(e&&e.stack||e);send(r);return "ran: error "+brief(e&&e.message||e)}};w.onopen=()=>{let p="ok";try{new Function("return 1")()}catch(e){p="blocked: "+e}mode=p==="ok"?"auto":"manual";send({type:"hello",href:location.href,title:document.title,mode,probe:{eval:p}})};w.onmessage=async ev=>{let m;try{m=JSON.parse(ev.data)}catch{return}if(m.type==="cancel"){if(pending&&pending.id===m.id)pending=null;return}if(m.type!=="cmd")return;pending=m;if(mode==="manual")return;await globalThis.__relayRun()}})()`;

export function buildSnippet(wsUrl) {
    return SNIPPET_TEMPLATE.replace("__RELAY_URL__", wsUrl);
}
