/**
 * MILCHO HUB Cloudflare Worker.
 * Scheduled collector dispatch + secure, read-only Tuya sensor proxy.
 *
 * Required Worker secrets/variables:
 *   GITHUB_TOKEN          GitHub Actions dispatch token (existing)
 *   TUYA_ACCESS_ID        Tuya Cloud Access ID
 *   TUYA_ACCESS_SECRET    Tuya Cloud Client Secret (secret; never commit)
 *   TUYA_DEVICE_ID        Dzhulyunitsa sensor device ID
 *   TUYA_MALTA_DEVICE_ID  Malta sensor device ID
 */
const OWNER="BGMIK",REPO="energy-monitoring--center",WORKFLOW="refresh-data.yml",BRANCH="main";
const TUYA_BASE_URL="https://openapi.tuyaeu.com";
const ALLOWED_ORIGIN="https://bgmik.github.io";

export default {
  async scheduled(controller,env,ctx){ctx.waitUntil(dispatchCollector(env));},
  async fetch(request,env){
    const url=new URL(request.url),origin=request.headers.get("Origin")||"";
    const cors={"Access-Control-Allow-Origin":origin===ALLOWED_ORIGIN?origin:ALLOWED_ORIGIN,"Access-Control-Allow-Methods":"GET, OPTIONS","Access-Control-Allow-Headers":"Content-Type","Vary":"Origin"};
    if(request.method==="OPTIONS")return new Response(null,{status:204,headers:cors});
    if(request.method!=="GET")return jsonResponse({ok:false,message:"Method not allowed"},405,cors);
    if(url.pathname==="/api/devices"){
      try{return jsonResponse(await readTuyaDevices(env),200,cors);}
      catch(error){
        console.error("Tuya API error:",error);
        const missing=!env.TUYA_ACCESS_ID||!env.TUYA_ACCESS_SECRET||!env.TUYA_DEVICE_ID||!env.TUYA_MALTA_DEVICE_ID;
        return jsonResponse({ok:false,status:missing?"not_configured":"upstream_error",message:missing?"Missing Worker secrets: TUYA_ACCESS_ID, TUYA_ACCESS_SECRET, TUYA_DEVICE_ID, TUYA_MALTA_DEVICE_ID.":"Tuya Cloud request failed. Check Worker logs and Tuya project permissions."},missing?503:502,cors);
      }
    }
    return jsonResponse({service:"MILCHO HUB scheduler and Tuya proxy",status:env.GITHUB_TOKEN?"configured":"missing GITHUB_TOKEN",schedule:"*/5 * * * *",workflow:`.github/workflows/${WORKFLOW}`,endpoints:["/","/api/devices"],note:"Scheduler health only; data freshness is reported by data.json."},200,cors);
  }
};

function jsonResponse(data,status,headers={}){return new Response(JSON.stringify(data),{status,headers:{"Content-Type":"application/json; charset=utf-8","Cache-Control":"no-store",...headers}});}
async function sha256Hex(value){const digest=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(value));return [...new Uint8Array(digest)].map(b=>b.toString(16).padStart(2,"0")).join("");}
async function hmacHex(secret,value){
  const key=await crypto.subtle.importKey("raw",new TextEncoder().encode(secret),{name:"HMAC",hash:"SHA-256"},false,["sign"]);
  const signature=await crypto.subtle.sign("HMAC",key,new TextEncoder().encode(value));
  return [...new Uint8Array(signature)].map(b=>b.toString(16).padStart(2,"0")).join("").toUpperCase();
}
async function tuyaRequest(path,env,accessToken=""){
  const method="GET",timestamp=String(Date.now()),nonce=crypto.randomUUID().replaceAll("-","");
  const bodyHash=await sha256Hex(""),stringToSign=method+"\n"+bodyHash+"\n\n"+path;
  const sign=await hmacHex(env.TUYA_ACCESS_SECRET,env.TUYA_ACCESS_ID+(accessToken||"")+timestamp+nonce+stringToSign);
  const headers={client_id:env.TUYA_ACCESS_ID,t:timestamp,nonce,sign,sign_method:"HMAC-SHA256",Accept:"application/json"};
  if(accessToken)headers.access_token=accessToken;
  const response=await fetch(TUYA_BASE_URL+path,{method,headers}),payload=await response.json();
  if(!response.ok||!payload.success)throw new Error(payload.msg||payload.code||("Tuya HTTP "+response.status));
  return payload.result;
}
async function readTuyaDevices(env){
  const required=["TUYA_ACCESS_ID","TUYA_ACCESS_SECRET","TUYA_DEVICE_ID","TUYA_MALTA_DEVICE_ID"],missing=required.filter(k=>!env[k]);
  if(missing.length)throw new Error("Missing Worker configuration: "+missing.join(", "));
  const tokenResult=await tuyaRequest("/v1.0/token?grant_type=1",env),token=tokenResult?.access_token;
  if(!token)throw new Error("Tuya did not return an access token.");
  const [dzhulyunitsa,malta]=await Promise.all([
    tuyaRequest("/v1.0/iot-03/devices/"+encodeURIComponent(env.TUYA_DEVICE_ID)+"/status",env,token),
    tuyaRequest("/v1.0/iot-03/devices/"+encodeURIComponent(env.TUYA_MALTA_DEVICE_ID)+"/status",env,token)
  ]);
  return {ok:true,updated_at:new Date().toISOString(),devices:{dzhulyunitsa:Array.isArray(dzhulyunitsa)?dzhulyunitsa:[],malta:Array.isArray(malta)?malta:[]}};
}
async function dispatchCollector(env){
  if(!env.GITHUB_TOKEN){console.error("Missing GITHUB_TOKEN secret; collector was not dispatched.");return;}
  const url=`https://api.github.com/repos/${OWNER}/${REPO}/actions/workflows/${WORKFLOW}/dispatches`;
  const response=await fetch(url,{method:"POST",headers:{"Authorization":`Bearer ${env.GITHUB_TOKEN}`,"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","User-Agent":"MILCHO-HUB-Cloudflare-Scheduler","Content-Type":"application/json"},body:JSON.stringify({ref:BRANCH})});
  if(!response.ok){const detail=(await response.text()).slice(0,500);console.error(`GitHub workflow dispatch failed: HTTP ${response.status}: ${detail}`);throw new Error(`GitHub workflow dispatch failed with HTTP ${response.status}`);}
  console.log(`Collector workflow dispatched at ${new Date().toISOString()}`);
}
